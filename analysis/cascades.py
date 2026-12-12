"""Stage 8b: cascade (propagation tree) statistics from the `edges` table.

For each story the tree is read from `edges` (parent of every node). The story origin is chosen with
the same rule as build_trees.py (params JSON, default "subtree": the ROOT child with most articles
below it; ties -> earliest). The CASCADE is the origin's subtree (EXT origin node included, ROOT
excluded). Other ROOT children are independent reports (`n_independent` = articles outside the cascade).

Per story (cascades.csv)
  n_articles, n_outlets, n_ext          story size (all articles), distinct outlets, EXT nodes
  cascade_size                          articles in the origin's subtree
  depth                                 longest origin -> leaf path (edges); 0 for a single node
  max_breadth                           max number of cascade nodes at the same depth
  structural_virality                   Goel et al. (2016): mean shortest-path distance over all node pairs of
                                        the undirected cascade tree (Wiener index / C(n,2)); NaN if n < 2.
                                        A star of n nodes -> 2(n-1)/n, a chain -> (n+1)/3.
  t2_h, t3_h, t5_h                      hours from the first article to the first article of the k-th distinct outlet
  span_h                                first -> last article (hours)
  depth_articles                        depth counted between articles only (an EXT origin adds one level to `depth`)
  art_edges, art_edges_credited         article -> article tree edges, and how many of them are credited
  share_credited                        share of derived/external tree edges whose child credits the parent
                                        (EXT edges are credited by construction: compare groups with art_edges)
  section                               section of the origin article (else most common section)
  origin_type                           article / external
Aggregates (cascades_summary.csv) by section and by origin_type.

Outlet "accelerator" (outlet_accelerator.csv)
  Outlets of a story are ordered by their first article. For an outlet at position r (0-based) with at
  least two later outlets, D2 = time from its article to the article of the outlet at position r+2.
  For outlet o: joined = D2 values of o; baseline(r) = median D2 of ALL outlets at the same position r in
  stories o did not join. accel(o) = exp(median(log baseline(r) - log D2_o)). accel > 1: after o publishes,
  the next two outlets arrive faster than usual at that position. Also: mean tree children per article of o.
  This is descriptive (it does not separate causation from o simply covering fast-moving stories).

Usage: python analysis/cascades.py --db data/news_v2.db --out data/results [--params data/results/tree_params.json]
"""
import argparse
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
from build_trees import load_params, to_hours  # noqa: E402

PALETTE = ["#257de0", "#f47230", "#00b894"]


def structural_virality(children, root):
    """Mean pairwise distance in the undirected tree below `root` (Wiener index / C(n,2))."""
    order, stack = [], [root]
    while stack:
        v = stack.pop()
        order.append(v)
        stack.extend(children.get(v, []))
    n = len(order)
    if n < 2:
        return float("nan"), n
    size = {}
    wiener = 0
    for v in reversed(order):
        s = 1 + sum(size[c] for c in children.get(v, []))
        size[v] = s
        if v != root:
            wiener += s * (n - s)
    return wiener / (n * (n - 1) / 2), n


def story_tree_stats(sid, e, art_t, art_outlet, art_section, rule):
    parent = dict(zip(e.dst_node, e.src_node))
    children = {}
    for d, s in parent.items():
        children.setdefault(s, []).append(d)
    arts = [n for n in parent if not n.startswith("EXT:")]
    tt = {n: art_t[n] for n in arts if n in art_t}
    if not tt:
        return None

    def n_art_below(v):
        c, stack = 0, [v]
        while stack:
            x = stack.pop()
            c += 0 if x.startswith("EXT:") else 1
            stack.extend(children.get(x, []))
        return c

    def node_t(v):
        if v in tt:
            return tt[v]
        ch = [tt[c] for c in children.get(v, []) if c in tt]
        return (min(ch) - 1e-3) if ch else np.inf

    rc = [(v, n_art_below(v), node_t(v)) for v in children.get("ROOT", [])]
    rc = [x for x in rc if x[1] > 0]
    if rule == "earliest":
        origin = min(rc, key=lambda x: x[2])
    else:
        origin = min(rc, key=lambda x: (-x[1], x[2]))
    o = origin[0]
    # depth / breadth
    level, depth_count = [o], []
    while level:
        depth_count.append(len(level))
        level = [c for v in level for c in children.get(v, [])]
    sv, n_nodes = structural_virality(children, o)
    times = pd.Series(tt)
    outs = pd.Series({n: art_outlet.get(n) for n in tt})
    first_by_outlet = times.groupby(outs).min().sort_values()
    t0 = times.min()
    tk = {k: (first_by_outlet.iloc[k - 1] - t0) if len(first_by_outlet) >= k else np.nan for k in (2, 3, 5)}
    der = e[e.edge_type.isin(["derived", "external"])]
    art_e = e[e.edge_type == "derived"]
    secs = [art_section.get(n) for n in tt if art_section.get(n)]
    section = art_section.get(o) if not o.startswith("EXT:") else (pd.Series(secs).mode().iat[0] if secs else None)
    return dict(story_id=sid, origin=o, origin_type="external" if o.startswith("EXT:") else "article",
                origin_outlet=o if o.startswith("EXT:") else art_outlet.get(o), section=section,
                n_articles=len(tt), n_outlets=len(first_by_outlet),
                n_ext=sum(1 for v in parent if v.startswith("EXT:")),
                cascade_size=origin[1], cascade_nodes=n_nodes, n_independent=len(tt) - origin[1],
                depth=len(depth_count) - 1, depth_articles=len(depth_count) - 1 - o.startswith("EXT:"),
                art_edges=len(art_e), art_edges_credited=int(art_e.credited.sum()), max_breadth=max(depth_count), structural_virality=sv,
                t2_h=tk[2], t3_h=tk[3], t5_h=tk[5], span_h=times.max() - t0,
                share_credited=der.credited.mean() if len(der) else np.nan)


def accelerator(art, edges):
    rows = []
    for sid, g in art.groupby("story_id"):
        first = g.groupby("outlet").t.min().sort_values()
        ts, os_ = first.to_numpy(), list(first.index)
        for r in range(len(os_) - 2):
            rows.append((sid, os_[r], r, ts[r + 2] - ts[r]))
    d = pd.DataFrame(rows, columns=["story_id", "outlet", "pos", "d2"])
    d["d2"] = d.d2.clip(lower=1 / 60)          # 1 minute floor before taking logs
    joined_stories = art.groupby("outlet").story_id.apply(set)
    der = edges[edges.edge_type.isin(["derived", "external"])]
    kids = der.groupby("src_node").size()
    art_kids = art.assign(kids=art.url.map(kids).fillna(0))
    out = []
    for o, sset in joined_stories.items():
        mine = d[d.outlet == o]
        other = d[~d.story_id.isin(sset)]
        base = other.groupby("pos").d2.median()
        m = mine[mine.pos.isin(base.index)]
        if len(m) == 0:
            out.append(dict(outlet=o, n=0))
            continue
        lr = np.log(base.loc[m.pos].to_numpy()) - np.log(m.d2.to_numpy())
        out.append(dict(outlet=o, n=len(m), median_d2_h=m.d2.median(),
                        baseline_median_d2_h=float(np.median(base.loc[m.pos].to_numpy())),
                        accel=float(np.exp(np.median(lr))),
                        mean_children=art_kids[art_kids.outlet == o].kids.mean(),
                        n_stories=len(sset)))
    return pd.DataFrame(out).sort_values("accel", ascending=False)


def summarise(c):
    def agg(g):
        return pd.Series(dict(n_stories=len(g), mean_size=g.n_articles.mean(), mean_cascade=g.cascade_size.mean(),
                              mean_depth=g.depth.mean(), mean_depth_articles=g.depth_articles.mean(),
                              mean_depth_articles_2plus=g[g.cascade_size >= 2].depth_articles.mean(),
                              share_art_edges_credited=g.art_edges_credited.sum() / max(g.art_edges.sum(), 1),
                              mean_breadth=g.max_breadth.mean(),
                              mean_virality=g.structural_virality.mean(), median_t2_h=g.t2_h.median(),
                              median_t3_h=g.t3_h.median(), median_t5_h=g.t5_h.median(),
                              median_span_h=g.span_h.median(), share_credited=g.share_credited.mean(),
                              share_external_origin=(g.origin_type == "external").mean()))
    parts = [agg(c).to_frame().T.assign(group_by="all", group="all")]
    for col in ("section", "origin_type"):
        key = c[col].fillna("unknown")
        for val in sorted(key.unique()):
            parts.append(agg(c[key == val]).to_frame().T.assign(group_by=col, group=val))
    out = pd.concat(parts, ignore_index=True)
    out["n_stories"] = out.n_stories.astype(int)
    return out[["group_by", "group"] + [x for x in out.columns if x not in ("group_by", "group")]]


def plots(c, out_dir):
    fig, ax = plt.subplots(figsize=(6, 4.2))
    for k, (col, lab) in enumerate([("n_articles", "story size (articles)"),
                                    ("cascade_size", "cascade size (origin subtree)")]):
        x = np.sort(c[col].to_numpy())
        ccdf = 1 - np.arange(len(x)) / len(x)
        ax.step(x, ccdf, where="post", lw=2, color=PALETTE[k], label=lab)
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("size")
    ax.set_ylabel("P(size >= x)")
    ax.set_title("CCDF of cascade size")
    ax.grid(alpha=0.25)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "cascade_size_ccdf.png"), dpi=150)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4.2))
    data, labels, colors = [], [], []
    for k, col in enumerate(["t2_h", "t3_h", "t5_h"]):
        for j, ot in enumerate(["article", "external"]):
            v = c.loc[c.origin_type == ot, col].dropna() * 60
            data.append(v.clip(lower=1).to_numpy() if len(v) else np.array([np.nan]))
            labels.append(f"k={col[1]}\n{ot}")
            colors.append(PALETTE[j])
    bp = ax.boxplot(data, patch_artist=True, showfliers=False, widths=0.6,
                    medianprops=dict(color="#191919", lw=1.5))
    for patch, col in zip(bp["boxes"], colors):
        patch.set_facecolor(col)
        patch.set_alpha(0.75)
    ax.set_xticks(range(1, len(labels) + 1), labels, fontsize=8)
    ax.set_yscale("log")
    ax.set_ylabel("minutes from first article (log)")
    ax.set_title("Time until the k-th outlet publishes, by origin type")
    ax.grid(alpha=0.25, axis="y")
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "time_to_k.png"), dpi=150)
    plt.close(fig)


def analyse(db, out_dir, rule="subtree", verbose=True):
    t0 = time.time()
    os.makedirs(out_dir, exist_ok=True)
    edges = pd.read_sql("SELECT * FROM edges", db)
    if edges.empty:
        raise SystemExit("edges table is empty: run build_trees.py run first")
    art = pd.read_sql("""SELECT s.story_id, a.url, a.outlet, a.section, a.published_at FROM stories s
                         JOIN articles a ON a.url = s.url""", db)
    art["t"] = to_hours(art.published_at)
    art = art.dropna(subset=["t"])
    art_t, art_outlet, art_section = dict(zip(art.url, art.t)), dict(zip(art.url, art.outlet)), \
        dict(zip(art.url, art.section))
    rows = []
    for sid, e in edges.groupby("story_id"):
        r = story_tree_stats(sid, e, art_t, art_outlet, art_section, rule)
        if r:
            rows.append(r)
    c = pd.DataFrame(rows)
    c.to_csv(os.path.join(out_dir, "cascades.csv"), index=False)
    s = summarise(c)
    s.to_csv(os.path.join(out_dir, "cascades_summary.csv"), index=False)
    acc = accelerator(art, edges)
    acc.to_csv(os.path.join(out_dir, "outlet_accelerator.csv"), index=False)
    plots(c, out_dir)
    if verbose:
        pd.set_option("display.width", 220)
        print(s.round(2).to_string(index=False))
        print(acc.round(3).to_string(index=False))
        print(f"{len(c)} stories; wrote cascades.csv, cascades_summary.csv, outlet_accelerator.csv, "
              f"cascade_size_ccdf.png, time_to_k.png to {out_dir} ({time.time() - t0:.1f}s)")
    return c, s, acc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/news_v2.db")
    ap.add_argument("--out", default="data/results")
    ap.add_argument("--params", default="data/results/tree_params.json", help="for origin_rule")
    a = ap.parse_args()
    db = connect(a.db)
    analyse(db, a.out, load_params(a.params)["origin_rule"])
    db.close()


if __name__ == "__main__":
    main()
