"""Stage 7a: one propagation tree per story (maximum spanning arborescence).

Graph of a story
----------------
Nodes: the story's articles, a virtual `ROOT`, and one `EXT:<id>` node for every external source
(TTXVN, Reuters, ... and any credited source that is not one of our crawled outlets) credited by
at least one article of the story.

Candidate edges and scores (i, j articles, t = published_at in hours):
  i -> j       only if t_i < t_j and the pair (i, j) exists in `pairs`
               s = a*logit(p) + b*(C(j in i) - C(i in j)) + c*credit(j credits outlet(i)) - d*log1p(dt_h)
               C(j in i) = share of j's shingles found in i (= pairs.cont_dst_in_src when i is the pair's src).
               p = pairs.p_derived; if NULL, p = logistic(k*(max containment - x0)) (k=12, x0=0.2).
  EXT:x -> j   only if j credits x;        s = c_ext
  ROOT -> j    for every article;          s = theta   (= "j has no parent in the story")
  ROOT -> EXT:x                            s = 0
credit(j credits outlet(i)) comes from the `credits` table (and pairs.credit_match as a fallback),
so it stays valid when the time order of a pair is flipped (noise experiment).

Solver
------
We need the maximum spanning arborescence rooted at ROOT (Edmonds / Chu-Liu). Because every
article edge goes forward in time, EXT nodes only receive an edge from ROOT and ROOT receives no edge,
the candidate graph is a DAG; for a DAG the maximum arborescence is simply "every node takes its
best incoming edge" (no cycle can form). We use that closed form (vectorised over all stories) and
check it against networkx.maximum_spanning_arborescence (`--solver nx`, and in tests/test_graph.py).
Every edge set is a spanning arborescence of n-1 edges, so adding a constant to all weights (needed
by some Edmonds implementations) does not change the result.

Origin of a story
-----------------
Root children = nodes whose parent is ROOT (EXT nodes count only if at least one article hangs below them).
  rule "subtree" (default): the root child with the most articles in its subtree; ties -> earliest
  (an EXT node's time = just before its earliest crediting article).
  rule "earliest": the earliest root child.
Other root children are independent reports of the same event.
For ranking metrics (MRR) all nodes are ranked by (subtree size desc, time asc) for "subtree",
and by (root child first, time asc) for "earliest".

Scale: multiplying (a, b, c, d, theta, c_ext) by a constant gives the same trees, so `fit` fixes a=1.

Usage:
  python analysis/build_trees.py fit --db data/news_v2.db --annotators "human:*" --out data/results/tree_params.json
  python analysis/build_trees.py run --db data/news_v2.db --params data/results/tree_params.json [--tol]

Time tolerance (optional, `params_tol` in the JSON, `run --tol`): with tau > 0 an edge against the time
order is also a candidate when |dt| < tau hours, with penalty g (score - g). The candidate graph can then
contain cycles; stories whose greedy solution has a cycle are solved with networkx's Edmonds algorithm.
`fit` stage 1 grid-searches (b, c, d, theta, c_ext, origin_rule) on clean times (objective: origin Acc@1 +
parent accuracy if synth_truth exists); stage 2 chooses (tau, g) by origin Acc@1 averaged over simulated
noise sigma in {0, 15, 30, 60} minutes on the same training stories.
"""
import argparse
import itertools
import json
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import connect  # noqa: E402

DEFAULT_PARAMS = dict(a=1.0, b=4.0, c=2.0, d=0.5, theta=0.0, c_ext=5.0, origin_rule="subtree",
                      p_fallback_k=12.0, p_fallback_x0=0.2, tau=0.0, g=0.0)
T_DERIVED, T_EXT, T_ROOT, T_ROOT_EXT = 0, 1, 2, 3
EDGE_TYPE_NAME = {T_DERIVED: "derived", T_EXT: "external", T_ROOT: "root", T_ROOT_EXT: "root"}


# ----------------------------------------------------------------------------------------- loading
def to_hours(s):
    t = pd.to_datetime(s, utc=True, format="ISO8601", errors="coerce")
    return (t - pd.Timestamp("2020-01-01", tz="UTC")) / pd.Timedelta(hours=1)


def table_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


class StoryData:
    """All stories of a database as flat numpy arrays.

    Article nodes are 0..N-1 (sorted by story, time); EXT nodes are N..N+K-1.
    """

    def __init__(self, db, story_ids=None, p_fallback_k=12.0, p_fallback_x0=0.2):
        st = pd.read_sql("""SELECT s.story_id, s.url, a.outlet, a.section, a.published_at
                            FROM stories s JOIN articles a ON a.url = s.url""", db)
        st["t"] = to_hours(st.published_at)
        self.n_dropped_no_time = int(st.t.isna().sum())
        st = st.dropna(subset=["t"]).drop_duplicates(["story_id", "url"])
        if story_ids is not None:
            st = st[st.story_id.isin(set(story_ids))]
        st = st.sort_values(["story_id", "t", "url"]).reset_index(drop=True)
        self.art = st
        self.N = len(st)
        self.story = st.story_id.to_numpy()
        self.t = st.t.to_numpy(dtype=float)
        self.urls = st.url.to_numpy(dtype=object)
        self.outlets = sorted(st.outlet.dropna().unique())
        ocode = {o: k for k, o in enumerate(self.outlets)}
        self.outlet_code = st.outlet.map(ocode).fillna(-1).astype(int).to_numpy()
        self.n_codes = len(self.outlets) + 1
        node_of = {(s, u): i for i, (s, u) in enumerate(zip(self.story, self.urls))}

        # ---- pairs, mapped to (story, src node, dst node)
        pr = pd.read_sql("""SELECT src_url, dst_url, cont_dst_in_src, cont_src_in_dst, p_derived,
                                   credit_match FROM pairs""", db)
        s_of = st[["story_id", "url"]].copy()
        s_of["idx"] = np.arange(self.N)
        m = pr.merge(s_of.rename(columns={"url": "src_url", "idx": "ps"}), on="src_url")
        m = m.merge(s_of.rename(columns={"url": "dst_url", "idx": "pd", "story_id": "sid2"}), on="dst_url")
        m = m[m.story_id == m.sid2]
        self.ps = m.ps.to_numpy(dtype=int)
        self.pd_ = m.pd.to_numpy(dtype=int)
        self.cds = m.cont_dst_in_src.fillna(0).to_numpy(dtype=float)
        self.csd = m.cont_src_in_dst.fillna(0).to_numpy(dtype=float)
        p_raw = m.p_derived.to_numpy(dtype=float)
        self.p_raw = p_raw
        proxy = 1 / (1 + np.exp(-p_fallback_k * (np.maximum(self.cds, self.csd) - p_fallback_x0)))
        self.n_p_null = int(np.isnan(p_raw).sum())
        self.p = np.where(np.isnan(p_raw), proxy, p_raw)

        # ---- credits
        art_outlets = set(self.outlets)
        kinds = {}
        if table_exists(db, "outlets"):
            kinds = dict(db.execute("SELECT outlet_id, kind FROM outlets").fetchall())
        cr = pd.read_sql("SELECT url, target_id, target_kind FROM credits WHERE target_id IS NOT NULL", db)
        url_nodes = s_of.groupby("url").idx.apply(list).to_dict()
        keys, ext_pairs = [], []
        for u, tid, tk in cr.itertuples(index=False):
            for i in url_nodes.get(u, []):
                if tid in art_outlets:                 # one of the outlets in the article data
                    keys.append(i * self.n_codes + ocode[tid])
                elif tk in ("external", "outlet") or tid in kinds:
                    # external source, or an outlet we do not crawl (e.g. nld): an EXT node
                    ext_pairs.append((self.story[i], tid, i))
        # pairs.credit_match (dst credits src outlet) as a fallback source of credit information
        cmm = m.credit_match.fillna(0).to_numpy() > 0
        keys += list(self.pd_[cmm] * self.n_codes + self.outlet_code[self.ps[cmm]])
        self.credit_keys = np.unique(np.array(keys, dtype=np.int64))

        ext = pd.DataFrame(ext_pairs, columns=["story_id", "ext", "art"]).drop_duplicates()
        en = ext[["story_id", "ext"]].drop_duplicates().sort_values(["story_id", "ext"]).reset_index(drop=True)
        self.K = len(en)
        en["node"] = self.N + np.arange(self.K)
        ext = ext.merge(en, on=["story_id", "ext"])
        self.ext_story = en.story_id.to_numpy()
        self.ext_names = ("EXT:" + en.ext).to_numpy(dtype=object)
        self.ext_edge_src = ext.node.to_numpy(dtype=int)
        self.ext_edge_dst = ext.art.to_numpy(dtype=int)

        self.story_all = np.concatenate([self.story, self.ext_story])
        self.names = np.concatenate([self.urls, self.ext_names])
        self.is_art = np.r_[np.ones(self.N, bool), np.zeros(self.K, bool)]
        self.stories = np.unique(self.story)
        self.node_index = {(s, n): i for i, (s, n) in enumerate(zip(self.story_all, self.names))}
        self.ext_credits_of = ext.groupby("art").ext.apply(list).to_dict()
        del node_of

    # time of every node (articles + EXT) for a given article time vector
    def node_times(self, t):
        te = np.full(self.K, np.inf)
        np.minimum.at(te, self.ext_edge_src - self.N, t[self.ext_edge_dst])
        return np.r_[t, te - 1e-3]


def load_labels(db, annotators):
    """story_id -> origin chosen by more than half of the matching annotators.

    Stories whose majority is `unclear`, or without a majority, have no usable origin and are left out
    (scoring them would count every method as wrong)."""
    if not table_exists(db, "story_origin"):
        return {}
    so = pd.read_sql("SELECT story_id, annotator, origin FROM story_origin WHERE origin IS NOT NULL", db)
    if so.empty:                     # empty table broke the boolean mask below
        return {}
    so = so[so.annotator.map(lambda a: annotator_match(a, annotators)).astype(bool)]
    out = {}
    for sid, g in so.groupby("story_id", sort=False):
        votes = g.origin.value_counts()
        if votes.iloc[0] * 2 > len(g) and votes.index[0] != "unclear":
            out[int(sid)] = votes.index[0]
    return out


def annotator_match(a, patterns):
    for p in patterns:
        if p.endswith("*") and a.startswith(p[:-1]):
            return True
        if a == p:
            return True
    return False


def load_truth(db):
    if not table_exists(db, "synth_truth"):
        return None
    return dict(db.execute("SELECT url, parent_node FROM synth_truth").fetchall())


# --------------------------------------------------------------------------------------- candidates
class Cand:
    pass


def candidates(D, t, tau=0.0):
    """Candidate edges for article times t (array of length N). Times decide edge direction.

    tau > 0 (hours): time tolerance. For a pair whose publish times differ by less than tau, the edge
    against the time order is also a candidate (feature `back` = 1, penalised by g in the score), so
    content asymmetry and credits can overrule a small or wrong time difference.
    """
    ts, td = t[D.ps], t[D.pd_]
    fwd, bwd = ts < td, ts > td
    keep = fwd | bwd
    src = np.where(fwd, D.ps, D.pd_)[keep]
    dst = np.where(fwd, D.pd_, D.ps)[keep]
    c_in = np.where(fwd, D.cds, D.csd)[keep]     # share of dst found in src
    c_out = np.where(fwd, D.csd, D.cds)[keep]    # share of src found in dst
    p = D.p[keep]
    dt = np.abs(td - ts)[keep]
    back = np.zeros(len(src))
    if tau > 0:
        nb = np.abs(td - ts) < tau
        nb = nb[keep]
        src, dst = np.r_[src, dst[nb]], np.r_[dst, src[nb]]
        c_in, c_out = np.r_[c_in, c_out[nb]], np.r_[c_out, c_in[nb]]
        p, dt, back = np.r_[p, p[nb]], np.r_[dt, dt[nb]], np.r_[back, np.ones(nb.sum())]
    cm = np.isin(dst.astype(np.int64) * D.n_codes + D.outlet_code[src], D.credit_keys)
    nd, ne = len(src), len(D.ext_edge_src)
    C = Cand()
    C.src = np.r_[src, D.ext_edge_src, np.full(D.N, -1), np.full(D.K, -1)].astype(int)
    C.dst = np.r_[dst, D.ext_edge_dst, np.arange(D.N), D.N + np.arange(D.K)].astype(int)
    C.typ = np.r_[np.full(nd, T_DERIVED), np.full(ne, T_EXT), np.full(D.N, T_ROOT), np.full(D.K, T_ROOT_EXT)]
    pc = np.clip(p, 0.01, 0.99)
    z = np.zeros(ne + D.N + D.K)
    C.lp = np.r_[np.log(pc / (1 - pc)), z]
    C.asym = np.r_[c_in - c_out, z]
    C.cm = np.r_[cm.astype(float), z]
    C.ldt = np.r_[np.log1p(dt), z]
    C.back = np.r_[back, z]
    C.p = np.r_[p, np.full(ne + D.N + D.K, np.nan)]
    C.credited = np.r_[cm.astype(int), np.ones(ne, int), np.zeros(D.N + D.K, int)]
    order = np.argsort(C.dst, kind="stable")
    for f in ("src", "dst", "typ", "lp", "asym", "cm", "ldt", "back", "p", "credited"):
        setattr(C, f, getattr(C, f)[order])
    C.first = np.r_[True, C.dst[1:] != C.dst[:-1]]
    C.starts = np.flatnonzero(C.first)
    C.n_nodes = D.N + D.K
    C.story = D.story_all[C.dst]
    return C


def edge_scores(C, P):
    der = P["a"] * C.lp + P["b"] * C.asym + P["c"] * C.cm - P["d"] * C.ldt - P.get("g", 0.0) * C.back
    return np.select([C.typ == T_DERIVED, C.typ == T_EXT, C.typ == T_ROOT], [der, P["c_ext"], P["theta"]], 0.0)


def best_parents(C, score):
    """Index (into C) of the best incoming edge of every node. C is sorted by dst."""
    segmax = np.maximum.reduceat(score, C.starts)
    seg = np.cumsum(C.first) - 1
    is_max = score >= segmax[seg] - 1e-12
    idx = np.flatnonzero(is_max)
    _, first = np.unique(seg[idx], return_index=True)
    chosen = idx[first]
    parent = np.full(C.n_nodes, -1)
    parent[C.dst[chosen]] = C.src[chosen]
    return parent, chosen


def cycle_nodes(parent):
    """Boolean mask of nodes that lie on (or below) a cycle of the parent pointers."""
    n = len(parent)
    jump = np.r_[np.where(parent < 0, n, parent), n]
    for _ in range(int(np.ceil(np.log2(max(n, 2)))) + 1):
        jump = jump[jump]
    return jump[:n] != n


def edmonds(edges, root):
    """Chu-Liu/Edmonds maximum spanning arborescence for a small graph.

    edges: list of (u, v, w); every node must be reachable from root. Returns {v: index of the chosen
    edge entering v}. Recursive contraction, O(E*V); fast for story-sized graphs.
    """
    best = {}
    for k, (u, v, w) in enumerate(edges):
        if v == root or u == v:
            continue
        if v not in best or w > edges[best[v]][2]:
            best[v] = k
    color, cycle = {}, None
    for s in best:
        path, x = [], s
        while x in best and x not in color:
            color[x] = s
            path.append(x)
            x = edges[best[x]][0]
        if x in color and color[x] == s and x in path:
            cycle = path[path.index(x):]
            break
    if cycle is None:
        return best
    cset = set(cycle)
    c = ("__cycle__", len(edges), cycle[0])
    new_edges, origin = [], []
    for k, (u, v, w) in enumerate(edges):
        if u in cset and v in cset:
            continue
        if v in cset:
            new_edges.append((u, c, w - edges[best[v]][2]))
        elif u in cset:
            new_edges.append((c, v, w))
        else:
            new_edges.append((u, v, w))
        origin.append(k)
    sub = edmonds(new_edges, root)
    out = {}
    for v2, j in sub.items():
        k = origin[j]
        out[edges[k][1]] = k
        if v2 == c:
            entry = edges[k][1]
            for x in cycle:
                if x != entry:
                    out[x] = best[x]
    return out


def solve(D, C, score, only=None):
    """Maximum spanning arborescence of every story: best incoming edge per node, which is optimal
    whenever it contains no cycle (always true for tau = 0); stories with a cycle are re-solved with
    Chu-Liu/Edmonds (`edmonds`). With `only` (set of story ids), only those stories are repaired and
    the other cyclic stories are cut (cycle nodes attached to ROOT) - use it only when the other stories
    are not evaluated."""
    parent, chosen = best_parents(C, score)
    bad = cycle_nodes(parent)
    if only is not None and bad.any():
        skip = bad & ~np.isin(D.story_all, list(only))
        parent[skip] = -1
        bad &= ~skip
    if bad.any():
        sub = np.flatnonzero(np.isin(C.story, np.unique(D.story_all[bad])))
        sub = sub[np.argsort(C.story[sub], kind="stable")]
        cuts = np.flatnonzero(np.r_[True, C.story[sub][1:] != C.story[sub][:-1], True])
        src, dst, sc = C.src.tolist(), C.dst.tolist(), score.tolist()
        for a, b in zip(cuts[:-1], cuts[1:]):
            rows = sub[a:b].tolist()
            res = edmonds([(src[k], dst[k], sc[k]) for k in rows], -1)
            for v, j in res.items():
                k = rows[j]
                parent[v] = src[k]
                chosen[v] = k          # chosen is indexed by node (every node has one incoming edge)
    return parent, chosen


def best_parents_nx(D, C, score, rows=None):
    """Same result with networkx's Edmonds algorithm, one story at a time (slow; for checking)."""
    import networkx as nx
    parent = np.full(C.n_nodes, -1)
    shift = -score.min() + 1.0
    sid_of = D.story_all
    by_story = {}
    for k in (range(len(C.dst)) if rows is None else rows):
        by_story.setdefault(sid_of[C.dst[k]], []).append(k)
    for sid, ks in by_story.items():
        G = nx.DiGraph()
        for k in ks:
            u = "ROOT" if C.src[k] < 0 else int(C.src[k])
            v = int(C.dst[k])
            w = score[k] + shift
            if not G.has_edge(u, v) or G[u][v]["weight"] < w:
                G.add_edge(u, v, weight=w)
        T = nx.maximum_spanning_arborescence(G, attr="weight")
        for u, v in T.edges():
            parent[v] = -1 if u == "ROOT" else u
    return parent


# ------------------------------------------------------------------------------------------ origins
def subtree_sizes(D, parent):
    size = D.is_art.astype(int).copy()
    nodes = np.arange(len(parent))
    anc = parent.copy()
    while True:
        ok = anc >= 0
        if not ok.any():
            break
        np.add.at(size, anc[ok], D.is_art[nodes[ok]].astype(int))
        anc[ok] = parent[anc[ok]]
    return size


def rank_keys(D, parent, t_all, rule):
    """Per-node sort keys (smaller = more likely origin), used for Acc@1 and MRR."""
    size = subtree_sizes(D, parent)
    root_child = (parent == -1) & (size > 0)
    if rule == "subtree":
        return [-size, t_all], size, root_child
    return [np.where(root_child, 0, 1), t_all], size, root_child


def ranked(D, keys):
    """Order of nodes: by story, then keys. Returns (order, position within story)."""
    order = np.lexsort(tuple(reversed([D.story_all] + list(keys))))
    s = D.story_all[order]
    starts = np.r_[True, s[1:] != s[:-1]]
    grp_start = np.maximum.accumulate(np.where(starts, np.arange(len(s)), 0))
    pos = np.empty(len(order), int)
    pos[order] = np.arange(len(s)) - grp_start
    return order, pos


def tree_origins(D, parent, t_all, rule):
    """story_id -> origin node index."""
    keys, size, root_child = rank_keys(D, parent, t_all, rule)
    # origin must be a root child (with the subtree rule the largest subtree always is one)
    big = np.where(root_child, 0, 1)
    order, pos = ranked(D, [big] + keys)
    first = order[pos[order] == 0]
    return dict(zip(D.story_all[first], first))


def label_nodes(D, labels, stories):
    """Node index of the labelled origin of each story (-1 if the label is not a node of the story)."""
    return np.array([D.node_index.get((s, labels[s]), -1) for s in stories], dtype=int)


def eval_origin_ranks(D, pos, labels, stories, _cache={}):
    """Reciprocal ranks of the labelled origin; 0 if the label is not a node of the story."""
    key = (id(D), id(labels), tuple(stories))
    if key not in _cache:
        _cache.clear()
        _cache[key] = label_nodes(D, labels, stories)
    idx = _cache[key]
    return np.where(idx >= 0, 1.0 / (pos[np.maximum(idx, 0)] + 1), 0.0)


def parent_names(D, parent):
    return np.where(parent >= 0, D.names[np.maximum(parent, 0)], "ROOT")


def parent_accuracy(D, parent, truth, stories, _cache={}):
    """Share of articles (of the given stories) whose tree parent equals the true parent."""
    if not truth:
        return float("nan")
    key = (id(D), id(truth), tuple(stories))
    if key not in _cache:
        _cache.clear()
        m = np.isin(D.story, list(stories))
        # true parent as node index: -1 = ROOT, -2 = not a node of the story (e.g. uncredited EXT)
        tp = []
        for i in np.flatnonzero(m):
            t = truth.get(D.urls[i], "?")
            tp.append(-1 if t == "ROOT" else D.node_index.get((D.story[i], t), -2))
        _cache[key] = (np.flatnonzero(m), np.array(tp, dtype=int))
    nodes, tp = _cache[key]
    if len(nodes) == 0:
        return float("nan")
    return float(np.mean(parent[nodes] == tp))


def evaluate(D, C, P, labels, stories, truth=None, t=None):
    t = D.t if t is None else t
    score = edge_scores(C, P)
    parent, _ = solve(D, C, score, only=set(stories))
    t_all = D.node_times(t)
    keys, size, root_child = rank_keys(D, parent, t_all, P["origin_rule"])
    _, pos = ranked(D, [np.where(root_child, 0, 1)] + keys)
    stories = [s for s in stories if s in labels]
    rr = eval_origin_ranks(D, pos, labels, stories)
    return dict(acc1=float(np.mean(rr == 1.0)) if len(rr) else float("nan"),
                mrr=float(np.mean(rr)) if len(rr) else float("nan"),
                parent_acc=parent_accuracy(D, parent, truth, stories), n=len(stories))


def first_published_acc(D, labels, stories):
    first = {}
    for i in range(D.N):          # articles are sorted by story, time
        first.setdefault(D.story[i], D.urls[i])
    st = [s for s in stories if s in labels]
    return float(np.mean([first.get(s) == labels[s] for s in st])) if st else float("nan")


# ---------------------------------------------------------------------------------------------- fit
GRID = dict(b=[0, 2, 5, 10], c=[0, 1, 2, 4], d=[0, 0.25, 0.5, 1.0], theta=[-2, -1, 0, 1, 2],
            c_ext=[2, 4, 6, 10], origin_rule=["subtree", "earliest"])


def fit(D, labels, truth, test_frac=0.5, seed=0, grid=None, parent_weight=1.0):
    grid = grid or GRID
    sids = np.array(sorted(s for s in labels if s in set(D.stories)))
    rng = np.random.default_rng(seed)
    rng.shuffle(sids)
    n_test = int(round(len(sids) * test_frac))
    test, train = sorted(sids[:n_test].tolist()), sorted(sids[n_test:].tolist())
    C = candidates(D, D.t)
    best, results = None, []
    keys = list(grid)
    for combo in itertools.product(*[grid[k] for k in keys]):
        P = dict(DEFAULT_PARAMS, a=1.0, **dict(zip(keys, combo)))
        r = evaluate(D, C, P, labels, train, truth)
        obj = r["acc1"] + (parent_weight * r["parent_acc"] if truth else 0.0)
        results.append((obj, r, P))
        if best is None or obj > best[0] + 1e-12:
            best = (obj, r, P)
    obj, r_train, P = best
    r_test = evaluate(D, C, P, labels, test, truth)
    r_def = evaluate(D, C, DEFAULT_PARAMS, labels, test, truth)
    P_tol, tol_train, tol_test = fit_tolerance(D, P, labels, truth, train, test, seed=seed)
    return dict(params=P, train=r_train, test=r_test, test_default_params=r_def,
                params_tol=P_tol, train_tol=tol_train, test_tol=tol_test,
                test_first_published_acc1=first_published_acc(D, labels, test),
                n_train=len(train), n_test=len(test), train_story_ids=train, test_story_ids=test,
                n_combos=len(results))


TOL_GRID = dict(tau=[0.5, 1.0, 2.0, 3.0], g=[0.0, 0.5, 1.0, 2.0, 4.0])


def noisy_eval(D, P, labels, stories, truth, sigmas, reps, seed):
    """Mean metrics over publish-time noise N(0, sigma minutes); sigma = 0 is evaluated once."""
    rng = np.random.default_rng(seed)
    out = []
    for sg in sigmas:
        for _ in range(1 if sg == 0 else reps):
            t = D.t + rng.normal(0, sg / 60.0, D.N) if sg > 0 else D.t
            C = candidates(D, t, P.get("tau", 0.0))
            out.append(evaluate(D, C, P, labels, stories, truth if sg == 0 else None, t=t))
    acc = np.mean([r["acc1"] for r in out])
    pa = [r["parent_acc"] for r in out if not np.isnan(r["parent_acc"])]
    return dict(acc1=float(acc), mrr=float(np.mean([r["mrr"] for r in out])),
                parent_acc_sigma0=float(pa[0]) if pa else float("nan"), n=out[0]["n"])


def fit_tolerance(D, P, labels, truth, train, test, sigmas=(0, 15, 30, 60), reps=3, seed=0):
    """Stage 2: with the stage-1 weights fixed, choose the time tolerance (tau, g) that maximises
    mean origin Acc@1 on the training stories over simulated publish-time noise (sigma in minutes).
    Clean data alone cannot identify tau (any tau works when times are right), hence the noise."""
    best = None
    for tau, g in itertools.product(TOL_GRID["tau"], TOL_GRID["g"]):
        PP = dict(P, tau=tau, g=g)
        r = noisy_eval(D, PP, labels, train, truth, sigmas, reps, seed)
        if best is None or r["acc1"] > best[1]["acc1"] + 1e-12:
            best = (PP, r)
    PP, r_train = best
    return PP, r_train, noisy_eval(D, PP, labels, test, truth, sigmas, reps, seed + 1)


# ---------------------------------------------------------------------------------------------- run
def build(D, P, solver="fast"):
    C = candidates(D, D.t, P.get("tau", 0.0))
    score = edge_scores(C, P)
    parent, chosen = solve(D, C, score)
    if solver == "nx":
        parent_nx = best_parents_nx(D, C, score)
        if not np.array_equal(parent, parent_nx):
            # equal-score ties may be resolved differently; compare total score instead
            print("note: networkx solution differs on", int((parent != parent_nx).sum()), "nodes (ties)")
        parent = parent_nx
        # re-select the chosen candidate edges for the nx parents
        lookup = {}
        for k in range(len(C.dst)):
            key = (C.src[k], C.dst[k])
            if key not in lookup or score[k] > score[lookup[key]]:
                lookup[key] = k
        chosen = np.array([lookup[(parent[v], v)] for v in range(C.n_nodes)])
    rows = pd.DataFrame(dict(
        story_id=D.story_all[C.dst[chosen]],
        src_node=np.where(C.src[chosen] >= 0, D.names[np.maximum(C.src[chosen], 0)], "ROOT"),
        dst_node=D.names[C.dst[chosen]],
        score=score[chosen],
        edge_type=[EDGE_TYPE_NAME[x] for x in C.typ[chosen]],
        credited=C.credited[chosen],
        p_derived=C.p[chosen]))
    t_all = D.node_times(D.t)
    org = tree_origins(D, parent, t_all, P["origin_rule"])
    return rows, parent, org


def write_edges(db, rows):
    db.execute("DELETE FROM edges")
    db.executemany("""INSERT INTO edges(story_id, src_node, dst_node, score, edge_type, credited, p_derived)
                      VALUES(?,?,?,?,?,?,?)""",
                   [(int(r.story_id), r.src_node, r.dst_node, float(r.score), r.edge_type, int(r.credited),
                     None if pd.isna(r.p_derived) else float(r.p_derived)) for r in rows.itertuples()])
    db.commit()


def load_params(path, key="params"):
    """Parameters from a fit JSON (`params` or `params_tol`); defaults if the file/key is missing."""
    P = dict(DEFAULT_PARAMS)
    if path and os.path.exists(path):
        with open(path) as f:
            js = json.load(f)
        if key in js:
            P.update(js[key])
        elif key == "params" and "a" in js:
            P.update(js)
        elif key != "params":
            P["tau"] = 0.0
    return P


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fit", help="grid search on labelled story origins")
    f.add_argument("--db", default="data/news_v2.db")
    f.add_argument("--annotators", default="human:*,synth", help="comma list; 'x*' = prefix")
    f.add_argument("--test-frac", type=float, default=0.5)
    f.add_argument("--seed", type=int, default=0)
    f.add_argument("--parent-weight", type=float, default=1.0,
                   help="weight of parent accuracy in the objective (only if synth_truth exists)")
    f.add_argument("--out", default="data/results/tree_params.json")
    r = sub.add_parser("run", help="build trees and write the edges table")
    r.add_argument("--db", default="data/news_v2.db")
    r.add_argument("--params", default="data/results/tree_params.json", help="JSON from fit (optional)")
    r.add_argument("--set", nargs="*", default=[], help="override params, e.g. theta=-1 c_ext=6")
    r.add_argument("--solver", choices=["fast", "nx"], default="fast")
    r.add_argument("--tol", action="store_true", help="use params_tol (time tolerance) from the JSON")
    r.add_argument("--out-dir", default="data/results")
    a = ap.parse_args()

    t0 = time.time()
    db = connect(a.db)
    if a.cmd == "fit":
        D = StoryData(db)
        labels = load_labels(db, [x.strip() for x in a.annotators.split(",") if x.strip()])
        truth = load_truth(db)
        print(f"stories {len(D.stories)}, articles {D.N}, EXT nodes {D.K}, pairs {len(D.ps)}, "
              f"p_derived NULL {D.n_p_null}, labelled stories {len(labels)}, synth_truth {truth is not None}")
        if not labels:
            raise SystemExit("no story_origin labels for these annotators")
        res = fit(D, labels, truth, a.test_frac, a.seed, parent_weight=a.parent_weight)
        os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
        res["annotators"] = a.annotators
        res["db"] = a.db
        with open(a.out, "w") as fh:
            json.dump(res, fh, indent=1)
        print("best params:", res["params"])
        for k in ("train", "test", "test_default_params"):
            print(f"{k:20s}", {x: round(y, 3) for x, y in res[k].items()})
        print("best tolerance params:", {k: res["params_tol"][k] for k in ("tau", "g")},
              "(mean over sigma = 0, 15, 30, 60 min)")
        for k in ("train_tol", "test_tol"):
            print(f"{k:20s}", {x: round(y, 3) for x, y in res[k].items()})
        print(f"test first-published Acc@1 {res['test_first_published_acc1']:.3f}")
        print(f"wrote {a.out} ({res['n_combos']} combos, {time.time() - t0:.1f}s)")
    else:
        P = load_params(a.params, "params_tol" if a.tol else "params")
        for kv in a.set:
            k, v = kv.split("=")
            P[k] = v if k == "origin_rule" else float(v)
        D = StoryData(db, p_fallback_k=P["p_fallback_k"], p_fallback_x0=P["p_fallback_x0"])
        rows, parent, org = build(D, P, a.solver)
        write_edges(db, rows)
        os.makedirs(a.out_dir, exist_ok=True)
        size = subtree_sizes(D, parent)
        n_art = pd.Series(D.story).value_counts()
        rc = pd.Series(D.story_all[(parent == -1) & (size > 0)]).value_counts()
        out = pd.DataFrame([dict(story_id=s, origin=D.names[i], origin_type="external" if i >= D.N else "article",
                                 origin_outlet=D.names[i] if i >= D.N else D.art.outlet.iat[i],
                                 origin_subtree=int(size[i]), n_articles=int(n_art[s]),
                                 n_root_children=int(rc.get(s, 0))) for s, i in org.items()])
        out.to_csv(os.path.join(a.out_dir, "story_origins_pred.csv"), index=False)
        print(f"params: {P}")
        print(f"stories {len(D.stories)}, articles {D.N} (dropped without time: {D.n_dropped_no_time}), "
              f"EXT nodes {D.K}, edges written {len(rows)}: {rows.edge_type.value_counts().to_dict()}")
        print(f"origins: {out.origin_type.value_counts().to_dict()}; wrote story_origins_pred.csv "
              f"({time.time() - t0:.1f}s)")
        labels = load_labels(db, ["human:*", "synth"])
        truth = load_truth(db)
        if labels:
            C = candidates(D, D.t, P.get("tau", 0.0))
            print("eval vs labels (all labelled stories, incl. any training stories):",
                  evaluate(D, C, P, labels, list(labels), truth))
    db.close()


if __name__ == "__main__":
    main()
