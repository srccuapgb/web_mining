"""Robustness of origin identification to publish-time noise.

Gaussian noise N(0, sigma) minutes is added to every article's published_at, sigma in {0, 5, 15, 30, 60},
R repetitions each. All time-dependent quantities are re-derived from the noisy times: the direction of
every candidate pair (src = earlier), the delay term, EXT node times, publication order. Content
asymmetry, p_derived and credits do NOT depend on time, which is why graph methods should degrade
more slowly than "first published".

Methods (each returns a full ranking of the story's nodes; Acc@1 = label ranked first, MRR = mean 1/rank)
  first         earliest article (EXT nodes ranked after all articles)
  first_credit  earliest article, but if it credits an external source, that EXT node instead
  borda         outlet prior: global Borda score of each outlet (mean normalised position in the
                publication order of the stories it joins, from the noisy times); the story's article from
                the outlet with the best score; ties -> earliest
  pagerank      PageRank (d = 0.85) on the story's citation graph: every candidate edge oriented by the noisy
                times, reversed (copier -> source), weight p_derived (or the containment proxy), plus
                article -> EXT:x (weight 1) when the article credits x; argmax
  hits          HITS authority on the same citation graph; argmax
  arborescence  build_trees.py with the fitted parameters (tree_params.json), its origin rule and ranking
Stories evaluated: those with a story_origin label from the given annotators, minus the stories used to
fit tree_params.json (unless --include-train). 95% CI: bootstrap over stories (B = 1000) of the per-story
accuracy averaged over the R repetitions.

Usage:
  python analysis/noise_experiment.py --db data/news_v2.db --annotators "human:*" \
      --params data/results/tree_params.json --out data/results
"""
import argparse
import json
import os
import sys
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import connect  # noqa: E402
import build_trees as bt  # noqa: E402

METHODS = ["first", "first_credit", "top_credit", "borda", "pagerank", "hits", "arborescence", "arborescence_tol"]
PALETTE = {"first": "#257de0", "first_credit": "#f47230", "top_credit": "#7a8793", "borda": "#00b894", "pagerank": "#f2a600",
           "hits": "#ee7fac", "arborescence": "#6a4ce2",
           "arborescence_tol": "#ec4647"}


# ------------------------------------------------------------------------------- small dense solvers
def pagerank_dense(W, alpha=0.85):
    """PageRank of a weighted adjacency matrix W (row = from). Dangling rows -> uniform (as networkx)."""
    n = W.shape[0]
    out = W.sum(1)
    P = np.where(out[:, None] > 0, W / np.where(out > 0, out, 1)[:, None], 1.0 / n)
    pi = np.linalg.solve(np.eye(n) - alpha * P.T, np.full(n, (1 - alpha) / n))
    return pi / pi.sum()


def hits_dense(W, iters=500, tol=1e-10):
    """HITS (hubs, authorities) by power iteration from a uniform start, sum-normalised (as networkx)."""
    n = W.shape[0]
    a = np.full(n, 1.0 / n)
    h = np.zeros(n)
    for _ in range(iters):
        h = W @ a
        if h.sum() <= 0:
            return np.zeros(n), np.zeros(n)
        h /= h.sum()
        a_new = W.T @ h
        a_new /= a_new.sum()
        if np.abs(a_new - a).sum() < tol:
            a = a_new
            break
        a = a_new
    return h, a


# ------------------------------------------------------------------------------------------ helpers
class Index:
    """Local index of every node within its story."""

    def __init__(self, D):
        self.D = D
        sa = D.story_all
        self.local = np.empty(len(sa), int)
        order = np.lexsort((np.arange(len(sa)), sa))
        s_sorted = sa[order]
        starts = np.r_[True, s_sorted[1:] != s_sorted[:-1]]
        grp = np.maximum.accumulate(np.where(starts, np.arange(len(sa)), 0))
        self.local[order] = np.arange(len(sa)) - grp
        u, c = np.unique(sa, return_counts=True)
        self.size = dict(zip(u, c))


def graph_scores(D, IX, t, eval_set):
    """PageRank and HITS-authority scores (negated, so smaller = better) for nodes of eval stories."""
    C = bt.candidates(D, t)
    m = (C.typ == bt.T_DERIVED) | (C.typ == bt.T_EXT)
    src, dst = C.src[m], C.dst[m]
    w = np.where(C.typ[m] == bt.T_DERIVED, C.p[m], 1.0)
    sid = D.story_all[dst]
    keep = np.isin(sid, list(eval_set))
    src, dst, w, sid = src[keep], dst[keep], w[keep], sid[keep]
    o = np.argsort(sid, kind="stable")
    src, dst, w, sid = src[o], dst[o], w[o], sid[o]
    pr = np.zeros(len(D.story_all))
    au = np.zeros(len(D.story_all))
    bounds = {}
    if len(sid):
        cut = np.flatnonzero(np.r_[True, sid[1:] != sid[:-1], True])
        for a, b in zip(cut[:-1], cut[1:]):
            bounds[sid[a]] = (a, b)
    nodes_of = {}
    for i in np.flatnonzero(np.isin(D.story_all, list(eval_set))):
        nodes_of.setdefault(D.story_all[i], []).append(i)
    for s, nodes in nodes_of.items():
        n = len(nodes)
        W = np.zeros((n, n))
        if s in bounds:
            a, b = bounds[s]
            # citation orientation: copier (dst) -> source (src)
            np.add.at(W, (IX.local[dst[a:b]], IX.local[src[a:b]]), w[a:b])
        loc = IX.local[nodes]
        p = pagerank_dense(W)
        _, auth = hits_dense(W)
        pr[nodes] = p[loc]
        au[nodes] = auth[loc]
    return -pr, -au


def borda_prior(D, t):
    df = pd.DataFrame({"story": D.story, "outlet": D.outlet_code, "t": t})
    first = df.groupby(["story", "outlet"]).t.min().reset_index()
    first["rank"] = first.groupby("story").t.rank(method="first") - 1
    first["k"] = first.groupby("story").t.transform("size")
    first = first[first.k > 1]
    first["borda"] = (first.k - 1 - first["rank"]) / (first.k - 1)
    return first.groupby("outlet").borda.mean()


def method_keys(D, IX, t, P, eval_set, P_tol=None):
    t_all = D.node_times(t)
    is_ext = (~D.is_art).astype(int)
    keys = {"first": [is_ext, t_all]}
    # first_credit: EXT credited by the earliest article goes first
    fc = np.full(len(t_all), 2)
    fc[:D.N] = 1
    order = np.lexsort((t, D.story))
    first_art = order[np.r_[True, D.story[order][1:] != D.story[order][:-1]]]
    is_first = np.zeros(D.N, bool)
    is_first[first_art] = True
    ext_first = np.isin(D.ext_edge_dst, first_art)
    fc[D.ext_edge_src[ext_first]] = 0
    keys["first_credit"] = [fc, t_all]
    # top_credit: the external source credited by most articles of the story, else the earliest article (no tree)
    n_cred = np.zeros(len(t_all))
    np.add.at(n_cred, D.ext_edge_src, 1)
    keys["top_credit"] = [-n_cred, t_all]
    bp = borda_prior(D, t)
    bscore = np.r_[-pd.Series(D.outlet_code).map(bp).fillna(0).to_numpy(), np.zeros(D.K)]
    keys["borda"] = [is_ext, bscore, t_all]
    pr, au = graph_scores(D, IX, t, eval_set)
    keys["pagerank"] = [pr, t_all]
    keys["hits"] = [au, t_all]
    for name, PP in (("arborescence", P), ("arborescence_tol", P_tol)):
        if PP is None:
            continue
        C = bt.candidates(D, t, PP.get("tau", 0.0))
        parent, _ = bt.solve(D, C, bt.edge_scores(C, PP), only=eval_set)
        k, size, root_child = bt.rank_keys(D, parent, t_all, PP["origin_rule"])
        keys[name] = [np.where(root_child, 0, 1)] + k
    return keys


def bootstrap_ci(x, B=1000, seed=0):
    rng = np.random.default_rng(seed)
    if len(x) == 0:
        return np.nan, np.nan
    idx = rng.integers(0, len(x), size=(B, len(x)))
    means = x[idx].mean(1)
    return np.percentile(means, 2.5), np.percentile(means, 97.5)


def run(D, labels, eval_stories, P, sigmas, reps, seed=0, verbose=True, P_tol=None):
    methods = [m for m in METHODS if P_tol is not None or m != "arborescence_tol"]
    IX = Index(D)
    eval_set = set(eval_stories)
    label_ext = np.array([labels[s].startswith("EXT:") for s in eval_stories])
    rng = np.random.default_rng(seed)
    rows = []
    for sigma in sigmas:
        t_start = time.time()
        rr = {m: np.zeros((reps, len(eval_stories))) for m in methods}
        for r in range(reps):
            t = D.t + rng.normal(0, sigma / 60.0, D.N) if sigma > 0 else D.t.copy()
            keys = method_keys(D, IX, t, P, eval_set, P_tol)
            for m in methods:
                _, pos = bt.ranked(D, keys[m])
                rr[m][r] = bt.eval_origin_ranks(D, pos, labels, eval_stories)
        for m in methods:
            acc = (rr[m] == 1.0).astype(float)
            per_story_acc, per_story_rr = acc.mean(0), rr[m].mean(0)
            lo, hi = bootstrap_ci(per_story_acc)
            mlo, mhi = bootstrap_ci(per_story_rr)
            rows.append(dict(sigma_min=sigma, method=m, acc1=per_story_acc.mean(), acc1_lo=lo, acc1_hi=hi,
                             acc1_rep_sd=acc.mean(1).std(), mrr=per_story_rr.mean(), mrr_lo=mlo, mrr_hi=mhi,
                             acc1_article_origin=per_story_acc[~label_ext].mean() if (~label_ext).any() else np.nan,
                             acc1_external_origin=per_story_acc[label_ext].mean() if label_ext.any() else np.nan,
                             n_stories=len(eval_stories), reps=reps))
        if verbose:
            print(f"sigma={sigma:>3} min: " + ", ".join(f"{m} {rows[-len(methods) + k]['acc1']:.3f}"
                                                         for k, m in enumerate(methods))
                  + f"  ({time.time() - t_start:.1f}s)")
    return pd.DataFrame(rows)


def plot(res, path, ceiling=None):
    fig, ax = plt.subplots(figsize=(7.5, 4.6))
    for m in [x for x in METHODS if x in set(res.method)]:
        g = res[res.method == m].sort_values("sigma_min")
        ax.plot(g.sigma_min, g.acc1, marker="o", ms=5, lw=2, color=PALETTE[m], label=m)
        ax.fill_between(g.sigma_min, g.acc1_lo, g.acc1_hi, color=PALETTE[m], alpha=0.15, lw=0)
    if ceiling is not None and ceiling < 1:
        ax.axhline(ceiling, color="#555555", lw=1.2, ls="--")
        ax.text(res.sigma_min.max(), ceiling + 0.012, f"origin is in the graph: {ceiling:.2f}", ha="right", fontsize=9)
    ax.set_xlabel("noise on published_at, sigma (minutes)")
    ax.set_ylabel("origin Acc@1")
    ax.set_ylim(0, 1)
    ax.set_xticks(sorted(res.sigma_min.unique()))
    ax.grid(alpha=0.25)
    ax.legend(frameon=False, ncol=3, loc="upper left", fontsize=9)
    n = int(res.n_stories.iat[0])
    ax.set_title(f"Origin identification under time noise ({n} stories, R={int(res.reps.iat[0])}, 95% CI)")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/news_v2.db")
    ap.add_argument("--annotators", default="human:*,synth", help="comma list; 'x*' = prefix")
    ap.add_argument("--params", default="data/results/tree_params.json")
    ap.add_argument("--sigmas", default="0,5,15,30,60")
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--include-train", action="store_true", help="also evaluate stories used by fit")
    ap.add_argument("--max-stories", type=int, default=0, help="random subset of evaluated stories (0 = all)")
    ap.add_argument("--tol-tau", type=float, default=None,
                    help="override tau (hours) of arborescence_tol (default: params_tol from the JSON)")
    ap.add_argument("--tol-g", type=float, default=1.0, help="penalty g of arborescence_tol with --tol-tau")
    ap.add_argument("--out", default="data/results")
    a = ap.parse_args()
    t0 = time.time()
    db = connect(a.db)
    P = bt.load_params(a.params)
    P_tol = bt.load_params(a.params, key="params_tol") if a.tol_tau is None else dict(P, tau=a.tol_tau, g=a.tol_g)
    if P_tol.get("tau", 0) <= 0:
        P_tol = None
    D = bt.StoryData(db, p_fallback_k=P["p_fallback_k"], p_fallback_x0=P["p_fallback_x0"])
    labels = bt.load_labels(db, [x.strip() for x in a.annotators.split(",") if x.strip()])
    train = set()
    if os.path.exists(a.params) and not a.include_train:
        with open(a.params) as f:
            train = set(json.load(f).get("train_story_ids", []))
    eval_stories = sorted(s for s in labels if s in set(D.stories) and s not in train)
    if a.max_stories and len(eval_stories) > a.max_stories:
        eval_stories = sorted(np.random.default_rng(a.seed).choice(eval_stories, a.max_stories, replace=False))
    if not eval_stories:
        raise SystemExit("no labelled stories to evaluate")
    print(f"params {P}\nparams_tol {P_tol}\nevaluating {len(eval_stories)} stories (excluded {len(train)} training stories)")
    res = run(D, labels, eval_stories, P, [float(x) for x in a.sigmas.split(",")], a.reps, a.seed, P_tol=P_tol)
    os.makedirs(a.out, exist_ok=True)
    res.to_csv(os.path.join(a.out, "noise_experiment.csv"), index=False)
    ceiling = float(np.mean(bt.label_nodes(D, labels, eval_stories) >= 0))
    plot(res, os.path.join(a.out, "noise_experiment.png"), ceiling)
    print(res.pivot(index="sigma_min", columns="method", values="acc1")[[m for m in METHODS if m in set(res.method)]].round(3).to_string())
    print(f"wrote noise_experiment.csv/.png to {a.out} ({time.time() - t0:.1f}s)")
    db.close()


if __name__ == "__main__":
    main()
