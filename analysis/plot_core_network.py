"""Readable figure of the core outlet network for the docs.

Draws the 9 crawled outlets plus the external sources with the most derived edges, keeping only flows
with at least --min-count tree edges. Node size = PageRank originality, colour = Louvain community
(grey = external source), edge width = number of tree edges, dashed = credited flow.

Input : outlet_edges.csv and outlet_ranking.csv written by link_analysis.py.
Usage : python analysis/plot_core_network.py --results data/results --out docs/figures/outlet_network_core.png
"""
import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
import pandas as pd  # noqa: E402

PALETTE = ["#2a78d6", "#eb6834", "#2fa86a", "#a35ad6", "#c9a227", "#d64f7c"]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="data/results")
    ap.add_argument("--out", default="docs/figures/outlet_network_core.png")
    ap.add_argument("--min-count", type=int, default=40)
    ap.add_argument("--top-ext", type=int, default=4)
    a = ap.parse_args(argv)

    edges = pd.read_csv(os.path.join(a.results, "outlet_edges.csv"))
    rank = pd.read_csv(os.path.join(a.results, "outlet_ranking.csv")).set_index("node")
    edges = edges[edges.src_outlet != edges.dst_outlet]

    outlets = [n for n in rank.index if not str(n).startswith("EXT:")]
    ext_out = edges[edges.src_outlet.str.startswith("EXT:")].groupby("src_outlet")["count"].sum()
    top_ext = list(ext_out.sort_values(ascending=False).head(a.top_ext).index)
    keep = set(outlets) | set(top_ext)
    e = edges[edges.src_outlet.isin(keep) & edges.dst_outlet.isin(keep) & (edges["count"] >= a.min_count)]

    G = nx.DiGraph()
    G.add_nodes_from(keep)
    for r in e.itertuples():
        G.add_edge(r.src_outlet, r.dst_outlet, count=r.count, credited=r.credited >= r.uncredited)

    # outlets on a circle, external sources in the centre
    pos = nx.circular_layout(outlets, scale=1.0)
    for i, x in enumerate(top_ext):
        pos[x] = ((i - (len(top_ext) - 1) / 2) * 0.38, 0.0)

    pr = rank["pagerank"].reindex(list(G.nodes)).fillna(0)
    sizes = [400 + 30000 * pr[n] for n in G.nodes]
    colors = []
    for n in G.nodes:
        if str(n).startswith("EXT:"):
            colors.append("#9a9a9a")
        else:
            c = rank.loc[n, "louvain"] if "louvain" in rank.columns else 0
            colors.append(PALETTE[int(c) % len(PALETTE)] if pd.notna(c) else "#9a9a9a")

    mx = max([d["count"] for _, _, d in G.edges(data=True)] or [1])
    fig, ax = plt.subplots(figsize=(10, 9))
    for style, cred in (("solid", False), ("dashed", True)):
        es = [(u, v) for u, v, d in G.edges(data=True) if d["credited"] == cred]
        nx.draw_networkx_edges(G, pos, edgelist=es, ax=ax, style=style, arrowsize=14, alpha=0.55,
                               width=[0.6 + 7 * G[u][v]["count"] / mx for u, v in es],
                               connectionstyle="arc3,rad=0.12", node_size=sizes, edge_color="#555555")
    nx.draw_networkx_nodes(G, pos, ax=ax, node_size=sizes, node_color=colors, edgecolors="white", linewidths=2)
    nx.draw_networkx_labels(G, pos, ax=ax, font_size=10)
    labels = {(u, v): d["count"] for u, v, d in G.edges(data=True) if d["count"] >= 2 * a.min_count}
    nx.draw_networkx_edge_labels(G, pos, edge_labels=labels, ax=ax, font_size=8, label_pos=0.35,
                                 connectionstyle="arc3,rad=0.12")
    ax.set_title(f"Core outlet network (A → B: B's text propagated from A; flows ≥ {a.min_count} tree edges)\n"
                 "node size = PageRank originality · colour = Louvain community (grey = external) · "
                 "dashed = credited", fontsize=10)
    ax.axis("off")
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    fig.tight_layout()
    fig.savefig(a.out, dpi=130)
    print(f"wrote {a.out}: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges")


if __name__ == "__main__":
    main()
