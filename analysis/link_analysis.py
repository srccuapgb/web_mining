"""Stage 8: link analysis of the copy network built by build_trees.py (`edges` table).

Graphs
------
* Article-level DAG: all `derived` and `external` tree edges (ROOT edges dropped). It is a forest
  (one tree per story and origin), so community detection on it is not meaningful (it would just
  return the stories); we report its size and the most-copied articles instead.
* Outlet-level FLOW graph F: edge A -> B aggregates the tree edges "article of A -> article of B"
  (B derives from A). External sources are nodes too ("EXT:ttxvn"). Edge attributes:
  count, score_sum, credited, uncredited. Self-loops (same outlet) are counted but left out.
* CITATION graph R = reverse(F): edge B -> A means "B copies from A", like a hyperlink/citation.
  This is the orientation used for PageRank and HITS, exactly as for web pages.

Per-node measures (outlet_ranking.csv)
--------------------------------------
pagerank       PageRank on R, weight = count, d = 0.85 -> "originality" (copied by many/important copiers)
authority/hub  HITS on R (weight = count): authority = copied FROM a lot (by good hubs);
               hub = copies from many good authorities (aggregator-like behaviour)
in_deg/out_deg, in_w/out_w   degree and weighted degree on F (out = number of outlets/edges copying it,
               in = how much it copies)
deg_prestige   degree prestige (Liu, Web Data Mining 7.1): in-degree in R / (n-1) = distinct copiers / (n-1)
prox_prestige  proximity prestige (Liu): I_i = nodes that can reach i in R (direct or indirect copiers);
               P = (|I_i|/(n-1)) / (mean distance from I_i to i); unweighted hops
prox_prestige_w  same with distance 1/normalised weight (the unweighted graph is often almost complete)
betweenness    on F, distance = 1 / (count / max count), normalised
closeness      on the undirected graph, distance = 1 / normalised weight (Liu's definition (n-1)/sum d)
first_share    baseline: share of the outlet's multi-outlet stories in which it published first
borda          baseline: mean Borda score of the outlet's position in each story's publication order
               (first = 1, last = 0; outlet order by its first article in the story)
cdi            Credit Deficit Index (as a SOURCE): share of derived tree edges whose parent is an article of
               o and whose child does not credit o. 1 = o is never credited when copied.
credit_rate    as a COPIER: share of o's derived/external tree edges (o is the child) that credit the parent
               (for EXT parents the edge exists only because of a credit, so these are excluded from
               credit_rate_outlets).

Communities (communities.csv, community_eval.csv, gn_levels.csv): on the undirected outlet graph
(outlets only, weight = count A->B + count B->A):
Girvan-Newman (edge removed = highest weighted edge betweenness / weight, Newman 2004; level with the best
weighted modularity), Louvain (seed 42), Kernighan-Lin bisection (seed 42). NMI/ARI against outlets.owner_group.

Rank correlations (rank_correlations.csv): Kendall tau and Spearman rho between all outlet rankings
(outlets only; EXT nodes have no publication-order baseline). If the database is synthetic
(table synth_truth), the ranking of the TRUE copy graph (PageRank on its citation graph) is added as `truth`.

Usage: python analysis/link_analysis.py --db data/news_v2.db --out data/results
"""
import argparse
import os
import sys
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import kendalltau, spearmanr  # noqa: E402
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import connect  # noqa: E402
from build_trees import table_exists, to_hours  # noqa: E402

PALETTE = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEED = 42


# ------------------------------------------------------------------------------------------- graphs
def node_outlet(names, art_outlet):
    return [n if n.startswith("EXT:") else art_outlet.get(n) for n in names]


def outlet_edges(edges, art_outlet):
    e = edges[edges.edge_type.isin(["derived", "external"])].copy()
    e["so"] = node_outlet(e.src_node, art_outlet)
    e["do"] = node_outlet(e.dst_node, art_outlet)
    e = e.dropna(subset=["so", "do"])
    agg = e.groupby(["so", "do"]).agg(count=("score", "size"), score_sum=("score", "sum"),
                                      credited=("credited", "sum")).reset_index()
    agg["uncredited"] = agg["count"] - agg["credited"]
    return e, agg


def flow_graph(agg, nodes):
    F = nx.DiGraph()
    F.add_nodes_from(nodes)
    mx = agg.loc[agg.so != agg["do"], "count"].max() if len(agg) else 1
    for r in agg.itertuples(index=False):
        if r.so == r[1]:
            continue
        F.add_edge(r.so, r[1], weight=float(r.count), count=int(r.count), score_sum=float(r.score_sum),
                   credited=int(r.credited), uncredited=int(r.uncredited), dist=float(mx) / r.count)
    return F


def proximity_prestige(R, weight=None):
    """Liu's proximity prestige on R (edges point to the prestigious node)."""
    n = R.number_of_nodes()
    out = {}
    Rr = R.reverse(copy=False)   # distances FROM i in Rr = distances TO i in R
    for i in R.nodes:
        if weight:
            d = nx.single_source_dijkstra_path_length(Rr, i, weight=weight)
        else:
            d = nx.single_source_shortest_path_length(Rr, i)
        d.pop(i, None)
        if not d or n <= 1:
            out[i] = 0.0
            continue
        frac = len(d) / (n - 1)
        out[i] = frac / (sum(d.values()) / len(d))
    return out


def node_measures(F):
    R = F.reverse(copy=True)
    n = F.number_of_nodes()
    m = pd.DataFrame(index=list(F.nodes))
    if F.number_of_edges() == 0:
        return m.assign(pagerank=1.0 / max(n, 1))
    m["pagerank"] = pd.Series(nx.pagerank(R, alpha=0.85, weight="weight"))
    try:
        hubs, auth = nx.hits(R, max_iter=1000, normalized=True)   # unweighted fallback check below
    except nx.PowerIterationFailedConvergence:
        hubs, auth = {}, {}
    hw, aw = weighted_hits(R)
    m["authority"] = pd.Series(aw)
    m["hub"] = pd.Series(hw)
    m["authority_unw"] = pd.Series(auth)
    m["hub_unw"] = pd.Series(hubs)
    m["out_deg"] = pd.Series(dict(F.out_degree()))
    m["in_deg"] = pd.Series(dict(F.in_degree()))
    m["out_w"] = pd.Series(dict(F.out_degree(weight="weight")))
    m["in_w"] = pd.Series(dict(F.in_degree(weight="weight")))
    m["deg_prestige"] = m.out_deg / max(n - 1, 1)
    m["deg_prestige_w"] = m.out_w / m.out_w.sum()
    m["prox_prestige"] = pd.Series(proximity_prestige(R))
    m["prox_prestige_w"] = pd.Series(proximity_prestige(R, weight="dist"))
    m["betweenness"] = pd.Series(nx.betweenness_centrality(F, weight="dist", normalized=True))
    U = undirected(F)
    m["closeness"] = pd.Series(nx.closeness_centrality(U, distance="dist"))
    return m


def weighted_hits(R, iters=1000, tol=1e-12):
    nodes = list(R.nodes)
    A = nx.to_numpy_array(R, nodelist=nodes, weight="weight")
    a = np.ones(len(nodes))
    for _ in range(iters):
        h = A @ a
        h /= max(h.sum(), 1e-300)
        a_new = A.T @ h
        a_new /= max(a_new.sum(), 1e-300)
        if np.abs(a_new - a).sum() < tol:
            a = a_new
            break
        a = a_new
    h = A @ a
    h /= max(h.sum(), 1e-300)
    return dict(zip(nodes, h)), dict(zip(nodes, a))


def undirected(F, weight="weight"):
    U = nx.Graph()
    U.add_nodes_from(F.nodes)
    for u, v, d in F.edges(data=True):
        w = d[weight] + (U[u][v]["weight"] if U.has_edge(u, v) else 0.0)
        U.add_edge(u, v, weight=w)
    mx = max((d["weight"] for *_, d in U.edges(data=True)), default=1.0)
    for u, v, d in U.edges(data=True):
        d["dist"] = mx / d["weight"]
    return U


# ---------------------------------------------------------------------------------------- baselines
def order_baselines(art):
    """first_share and borda per outlet from publication order of multi-outlet stories."""
    rows = []
    for sid, g in art.groupby("story_id"):
        first = g.groupby("outlet").t.min().sort_values()
        k = len(first)
        if k < 2:
            continue
        for rank, o in enumerate(first.index):
            rows.append((sid, o, rank == 0, (k - 1 - rank) / (k - 1)))
    df = pd.DataFrame(rows, columns=["story_id", "outlet", "first", "borda"])
    g = df.groupby("outlet")
    return pd.DataFrame({"n_stories": g.size(), "n_first": g["first"].sum(), "first_share": g["first"].mean(),
                         "borda": g.borda.mean()})


def credit_measures(e):
    der = e[(e.edge_type == "derived") & (e.so != e["do"])]
    src = der.groupby("so").credited.agg(["size", "mean"])
    out = pd.DataFrame({"n_copied_from": src["size"], "cdi": 1 - src["mean"]})
    dst = e[e.so != e["do"]].groupby("do").credited.agg(["size", "mean"])
    out["n_copies"] = dst["size"]
    out["credit_rate"] = dst["mean"]
    dst2 = der.groupby("do").credited.mean()
    out["credit_rate_outlets"] = dst2
    return out


# -------------------------------------------------------------------------------------- communities
def girvan_newman_levels(U):
    def most_valuable_edge(G):
        eb = nx.edge_betweenness_centrality(G, weight="dist")
        return max(eb, key=lambda e: eb[e] / G.edges[e]["weight"])

    levels = []
    H = U.copy()
    for comms in nx.community.girvan_newman(H, most_valuable_edge=most_valuable_edge):
        comms = [sorted(c) for c in comms]
        q = nx.community.modularity(U, comms, weight="weight")
        levels.append((len(comms), q, comms))
    return levels


def partition_labels(comms, nodes):
    lab = {}
    for k, c in enumerate(sorted(comms, key=lambda c: (-len(c), sorted(c)[0]))):
        for n in c:
            lab[n] = k
    return [lab.get(n, -1) for n in nodes]


def communities(F, owner):
    outlets = sorted(n for n in F.nodes if not n.startswith("EXT:"))
    U = undirected(F.subgraph(outlets))
    U.remove_nodes_from([n for n in list(U.nodes) if U.degree(n) == 0])
    nodes = sorted(U.nodes)
    res, evals, gn_rows = pd.DataFrame(index=nodes), [], []
    res["owner_group"] = [owner.get(n) for n in nodes]
    if U.number_of_edges() == 0:
        return res, pd.DataFrame(), pd.DataFrame()
    levels = girvan_newman_levels(U) if len(nodes) > 2 else []
    for k, q, comms in levels:
        gn_rows.append(dict(n_communities=k, modularity=q, partition=" | ".join(",".join(c) for c in comms)))
    parts = {}
    if levels:
        k, q, comms = max(levels, key=lambda x: x[1])
        parts["girvan_newman"] = comms
    parts["louvain"] = nx.community.louvain_communities(U, weight="weight", seed=SEED)
    if len(nodes) >= 2:
        parts["kernighan_lin"] = list(nx.community.kernighan_lin_bisection(U, weight="weight", seed=SEED))
    truth = [owner.get(n) or "?" for n in nodes]
    for name, comms in parts.items():
        res[name] = partition_labels(comms, nodes)
        evals.append(dict(method=name, n_communities=len(comms),
                          modularity=nx.community.modularity(U, comms, weight="weight"),
                          nmi_owner_group=normalized_mutual_info_score(truth, res[name]),
                          ari_owner_group=adjusted_rand_score(truth, res[name])))
    og = {}
    for n, g in zip(nodes, truth):
        og.setdefault(g, set()).add(n)
    evals.append(dict(method="owner_group (reference)", n_communities=len(og),
                      modularity=nx.community.modularity(U, list(og.values()), weight="weight"),
                      nmi_owner_group=1.0, ari_owner_group=1.0))
    return res, pd.DataFrame(evals), pd.DataFrame(gn_rows)


# ---------------------------------------------------------------------------------- rank comparison
def rank_correlations(tab, cols):
    rows = []
    for i, a in enumerate(cols):
        for b in cols[i + 1:]:
            x = tab[[a, b]].dropna()
            if len(x) < 3:
                continue
            tau, ptau = kendalltau(x[a], x[b])
            rho, prho = spearmanr(x[a], x[b])
            rows.append(dict(a=a, b=b, n=len(x), kendall_tau=tau, kendall_p=ptau, spearman_rho=rho,
                             spearman_p=prho))
    return pd.DataFrame(rows)


def truth_pagerank(db, art_outlet):
    t = pd.read_sql("SELECT url, parent_node FROM synth_truth WHERE parent_node != 'ROOT'", db)
    t["so"] = node_outlet(t.parent_node, art_outlet)
    t["do"] = [art_outlet.get(u) for u in t.url]
    t = t.dropna()
    t = t[t.so != t["do"]]
    agg = t.groupby(["so", "do"]).size()
    R = nx.DiGraph()
    for (s, d), c in agg.items():
        R.add_edge(d, s, weight=float(c))
    return pd.Series(nx.pagerank(R, alpha=0.85, weight="weight"))


# ----------------------------------------------------------------------------------------- plotting
def plot_network(F, tab, comm_col, path):
    fig, ax = plt.subplots(figsize=(9, 7))
    pos = nx.circular_layout(sorted(F.nodes))
    pr = tab.pagerank.reindex(list(F.nodes)).fillna(0)
    sizes = 300 + 6000 * pr / max(pr.max(), 1e-9)
    colors = []
    for n in F.nodes:
        if n.startswith("EXT:") or pd.isna(comm_col.get(n, np.nan)):
            colors.append("#9c9c9c")
        else:
            colors.append(PALETTE[int(comm_col[n]) % len(PALETTE)])
    ws = np.array([d["weight"] for *_, d in F.edges(data=True)])
    widths = 0.5 + 6 * ws / ws.max() if len(ws) else []
    nx.draw_networkx_edges(F, pos, ax=ax, width=widths, edge_color="#666666", alpha=0.45, arrows=True,
                           arrowsize=12, node_size=sizes.tolist(), connectionstyle="arc3,rad=0.08")
    nx.draw_networkx_nodes(F, pos, ax=ax, node_size=sizes.tolist(), node_color=colors,
                           edgecolors="white", linewidths=2)
    nx.draw_networkx_labels(F, pos, ax=ax, font_size=9, font_color="#191919")
    ax.set_title("Outlet copy network (A -> B: B derives from A)\n"
                 "node size = PageRank originality, edge width = number of derived edges, "
                 "color = Louvain community (grey = external)", fontsize=10, color="#191919")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


# --------------------------------------------------------------------------------------------- main
def analyse(db, out_dir, verbose=True):
    t0 = time.time()
    os.makedirs(out_dir, exist_ok=True)
    edges = pd.read_sql("SELECT * FROM edges", db)
    if edges.empty:
        raise SystemExit("edges table is empty: run build_trees.py run first")
    art = pd.read_sql("""SELECT s.story_id, a.url, a.outlet, a.published_at FROM stories s
                         JOIN articles a ON a.url = s.url""", db)
    art["t"] = to_hours(art.published_at)
    art = art.dropna(subset=["t"])
    art_outlet = dict(zip(art.url, art.outlet))
    outlets = pd.read_sql("SELECT outlet_id, owner_group, kind FROM outlets", db) \
        if table_exists(db, "outlets") else pd.DataFrame(columns=["outlet_id", "owner_group", "kind"])
    owner = dict(zip(outlets.outlet_id, outlets.owner_group))

    # (1) article-level DAG
    A = nx.DiGraph()
    ad = edges[edges.edge_type.isin(["derived", "external"])]
    A.add_edges_from(zip(ad.src_node, ad.dst_node))
    top_art = pd.DataFrame({"node": list(A.nodes), "out_degree": [A.out_degree(n) for n in A.nodes],
                            "descendants": [len(nx.descendants(A, n)) for n in A.nodes]})
    top_art["outlet"] = node_outlet(top_art.node, art_outlet)
    top_art.sort_values(["descendants", "out_degree"], ascending=False).head(50).to_csv(
        os.path.join(out_dir, "top_articles.csv"), index=False)
    art_stats = dict(nodes=A.number_of_nodes(), edges=A.number_of_edges(), is_dag=nx.is_directed_acyclic_graph(A),
                     weak_components=nx.number_weakly_connected_components(A) if len(A) else 0)

    # (2) outlet-level graph
    e, agg = outlet_edges(edges, art_outlet)
    nodes = sorted(set(art.outlet.dropna()) | set(agg.so) | set(agg["do"]))
    F = flow_graph(agg, nodes)
    agg.rename(columns={"so": "src_outlet", "do": "dst_outlet"}).to_csv(
        os.path.join(out_dir, "outlet_edges.csv"), index=False)
    tab = node_measures(F)
    tab = tab.join(order_baselines(art), how="left").join(credit_measures(e), how="left")
    tab["owner_group"] = [owner.get(n) for n in tab.index]
    tab["is_external"] = [n.startswith("EXT:") for n in tab.index]
    if table_exists(db, "synth_truth"):
        tab["truth"] = truth_pagerank(db, art_outlet)
    tab = tab.sort_values("pagerank", ascending=False)
    tab.index.name = "node"

    comm, comm_eval, gn = communities(F, owner)
    for c in ("girvan_newman", "louvain", "kernighan_lin"):
        if c in comm:
            tab[c] = comm[c]
    tab.to_csv(os.path.join(out_dir, "outlet_ranking.csv"))
    comm.index.name = "outlet"
    comm.to_csv(os.path.join(out_dir, "communities.csv"))
    comm_eval.to_csv(os.path.join(out_dir, "community_eval.csv"), index=False)
    gn.to_csv(os.path.join(out_dir, "gn_levels.csv"), index=False)

    rank_cols = [c for c in ["pagerank", "authority", "hub", "deg_prestige", "deg_prestige_w", "prox_prestige",
                             "prox_prestige_w", "out_w", "betweenness", "closeness", "first_share", "borda",
                             "truth"] if c in tab]
    rc = rank_correlations(tab[~tab.is_external], rank_cols)
    rc.to_csv(os.path.join(out_dir, "rank_correlations.csv"), index=False)
    plot_network(F, tab, comm["louvain"].to_dict() if "louvain" in comm else {},
                 os.path.join(out_dir, "outlet_network.png"))
    if verbose:
        pd.set_option("display.width", 200)
        print("article DAG:", art_stats)
        print(f"outlet graph: {F.number_of_nodes()} nodes, {F.number_of_edges()} edges")
        show = ["pagerank", "authority", "hub", "deg_prestige", "prox_prestige_w", "betweenness", "first_share",
                "borda", "cdi", "credit_rate"] + (["truth"] if "truth" in tab else [])
        print(tab[show].round(3).to_string())
        print(comm_eval.round(3).to_string(index=False))
        if len(rc):
            print(rc[rc.a.isin(["pagerank", "truth"]) | rc.b.isin(["truth"])][
                ["a", "b", "kendall_tau", "spearman_rho"]].round(3).to_string(index=False))
        print(f"wrote results to {out_dir} ({time.time() - t0:.1f}s)")
    return tab, comm_eval, rc


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/news_v2.db")
    ap.add_argument("--out", default="data/results")
    a = ap.parse_args()
    db = connect(a.db)
    analyse(db, a.out)
    db.close()


if __name__ == "__main__":
    main()
