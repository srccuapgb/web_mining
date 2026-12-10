"""Tests for the graph stage: build_trees, link_analysis, cascades, noise_experiment, synth_data."""
import os
import sys

import networkx as nx
import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "analysis"))
import build_trees as bt  # noqa: E402
import cascades  # noqa: E402
import link_analysis as la  # noqa: E402
import noise_experiment as ne  # noqa: E402
import synth_data  # noqa: E402
from db import connect  # noqa: E402

T0 = pd.Timestamp("2026-11-20T00:00:00+00:00")


def ts(hours):
    return (T0 + pd.Timedelta(hours=hours)).isoformat()


def make_db(path, articles, pairs, credits=(), story_id=1):
    """articles: [(url, outlet, hours)]; pairs: [(src, dst, cont_dst_in_src, cont_src_in_dst, p)];
    credits: [(url, target_id, target_kind)]."""
    db = connect(str(path))
    db.executemany("INSERT OR REPLACE INTO outlets VALUES(?,?,?,?,?)",
                   [(o, o, o, "g", "outlet") for o in {a[1] for a in articles}] +
                   [("ttxvn", "TTXVN", "ttxvn.vn", "ext", "wire")])
    for url, outlet, h in articles:
        db.execute("INSERT INTO articles(url, outlet, section, published_at, fetch_status) VALUES(?,?,?,?,?)",
                   (url, outlet, "thoi-su", ts(h), "ok"))
        db.execute("INSERT INTO stories VALUES(?,?)", (story_id, url))
    t = {a[0]: a[2] for a in articles}
    o = {a[0]: a[1] for a in articles}
    for s, d, cds, csd, p in pairs:
        assert t[s] < t[d]
        db.execute("""INSERT INTO pairs(src_url, dst_url, src_outlet, dst_outlet, delay_hours, cont_dst_in_src,
                      cont_src_in_dst, p_derived, story_id, credit_match) VALUES(?,?,?,?,?,?,?,?,?,0)""",
                   (s, d, o[s], o[d], t[d] - t[s], cds, csd, p, story_id))
    db.executemany("INSERT INTO credits(url, target_id, target_kind) VALUES(?,?,?)", list(credits))
    db.commit()
    return db


def tree_of(db, params=None):
    P = dict(bt.DEFAULT_PARAMS, **(params or {}))
    D = bt.StoryData(db)
    rows, parent, org = bt.build(D, P)
    par = dict(zip(rows.dst_node, rows.src_node))
    origin = D.names[list(org.values())[0]]
    return par, origin, rows


# ----------------------------------------------------------------------------------- hand-made trees
def test_chain(tmp_path):
    db = make_db(tmp_path / "chain.db",
                 [("A", "o1", 0), ("B", "o2", 1), ("C", "o3", 2)],
                 [("A", "B", 0.9, 0.7, 0.95), ("B", "C", 0.9, 0.7, 0.95), ("A", "C", 0.6, 0.45, 0.70)])
    par, origin, rows = tree_of(db)
    assert par == {"A": "ROOT", "B": "A", "C": "B"}
    assert origin == "A"
    assert set(rows.edge_type) == {"root", "derived"}


def test_star(tmp_path):
    db = make_db(tmp_path / "star.db",
                 [("A", "o1", 0), ("B", "o2", 0.5), ("C", "o3", 1.0), ("D", "o4", 1.5)],
                 [("A", "B", 0.9, 0.7, 0.95), ("A", "C", 0.9, 0.7, 0.95), ("A", "D", 0.9, 0.7, 0.95),
                  ("B", "C", 0.6, 0.6, 0.5), ("B", "D", 0.6, 0.6, 0.5), ("C", "D", 0.6, 0.6, 0.5)])
    par, origin, _ = tree_of(db)
    assert par == {"A": "ROOT", "B": "A", "C": "A", "D": "A"}
    assert origin == "A"


def test_common_source(tmp_path):
    # A and B both credit TTXVN and are very similar to each other: the common source must win
    db = make_db(tmp_path / "common.db",
                 [("A", "o1", 0), ("B", "o2", 0.5)],
                 [("A", "B", 0.85, 0.85, 0.95)],
                 credits=[("A", "ttxvn", "external"), ("B", "ttxvn", "external")])
    par, origin, rows = tree_of(db)
    assert par == {"A": "EXT:ttxvn", "B": "EXT:ttxvn", "EXT:ttxvn": "ROOT"}
    assert origin == "EXT:ttxvn"
    assert rows[rows.edge_type == "external"].credited.tolist() == [1, 1]


def test_independent_report_goes_to_root(tmp_path):
    db = make_db(tmp_path / "indep.db",
                 [("A", "o1", 0), ("B", "o2", 0.5), ("X", "o3", 1.0)],
                 [("A", "B", 0.9, 0.7, 0.95), ("A", "X", 0.05, 0.05, 0.08), ("B", "X", 0.05, 0.05, 0.08)])
    par, origin, _ = tree_of(db)
    assert par["X"] == "ROOT" and par["B"] == "A" and origin == "A"


def test_credit_overrules_similarity(tmp_path):
    # C is equally similar to A and B but credits A's outlet
    db = make_db(tmp_path / "credit.db",
                 [("A", "o1", 0), ("B", "o2", 0.5), ("C", "o3", 1.0)],
                 [("A", "B", 0.8, 0.8, 0.9), ("A", "C", 0.8, 0.8, 0.9), ("B", "C", 0.8, 0.8, 0.9)],
                 credits=[("C", "o1", "outlet")])
    par, _, rows = tree_of(db, dict(d=0.0))
    assert par["C"] == "A"
    assert rows.set_index("dst_node").credited["C"] == 1


def test_p_derived_null_fallback(tmp_path):
    db = make_db(tmp_path / "null.db",
                 [("A", "o1", 0), ("B", "o2", 1)],
                 [("A", "B", 0.9, 0.7, None)])
    par, origin, rows = tree_of(db)
    assert par["B"] == "A"
    assert rows.set_index("dst_node").p_derived["B"] > 0.9   # containment proxy


def test_time_tolerance_fixes_wrong_order(tmp_path):
    # B's timestamp is 20 minutes too early: it looks earlier than A, but B is a trimmed copy of A
    # that credits A's outlet. Without tolerance A must hang below B; with tau = 1 h the copy direction wins.
    db = make_db(tmp_path / "tol.db",
                 [("B", "o2", 0), ("A", "o1", 0.33)],
                 [("B", "A", 0.55, 0.95, 0.95)],
                 credits=[("B", "o1", "outlet")])
    par, origin, _ = tree_of(db)
    assert origin == "B"
    par, origin, _ = tree_of(db, dict(tau=1.0, g=1.0))
    assert par == {"A": "ROOT", "B": "A"} and origin == "A"


# ---------------------------------------------------------------------------------- cascades metrics
def test_structural_virality_star_vs_chain():
    n = 6
    star = {"r": [f"x{i}" for i in range(n - 1)]}
    chain = {f"c{i}": [f"c{i + 1}"] for i in range(n - 1)}
    sv_star, _ = cascades.structural_virality(star, "r")
    sv_chain, _ = cascades.structural_virality(chain, "c0")
    assert sv_star == pytest.approx(2 * (n - 1) / n)
    assert sv_chain == pytest.approx((n + 1) / 3)
    assert sv_chain > sv_star
    # agrees with networkx on a random tree
    T = nx.random_labeled_tree(12, seed=3) if hasattr(nx, "random_labeled_tree") else nx.random_tree(12, seed=3)
    D = nx.bfs_tree(T, 0)
    ch = {u: list(D.successors(u)) for u in D}
    sv, _ = cascades.structural_virality(ch, 0)
    assert sv == pytest.approx(nx.average_shortest_path_length(T))


# ------------------------------------------------------------------------------- link-analysis sanity
def test_pagerank_orientation_originator_first():
    agg = pd.DataFrame([("orig", c, 10, 10.0, 5) for c in ("c1", "c2", "c3", "agg")] +
                       [("c1", "agg", 3, 3.0, 1), ("c2", "agg", 3, 3.0, 1), ("c1", "c2", 1, 1.0, 0)],
                       columns=["so", "do", "count", "score_sum", "credited"])
    agg["uncredited"] = agg["count"] - agg.credited
    F = la.flow_graph(agg, ["orig", "c1", "c2", "c3", "agg"])
    m = la.node_measures(F)
    assert m.pagerank.idxmax() == "orig"
    assert m.authority.idxmax() == "orig"
    assert m.hub.idxmax() == "agg"
    assert m.deg_prestige["orig"] == 1.0
    assert m.prox_prestige["orig"] == pytest.approx(1.0)
    # sanity of the proximity prestige definition on a chain x -> y -> z (z copies y copies x)
    F2 = nx.DiGraph([("x", "y"), ("y", "z")])
    pp = la.proximity_prestige(F2.reverse())
    assert pp["x"] == pytest.approx(1.0 / 1.5) and pp["z"] == 0.0


def test_dense_pagerank_hits_match_networkx():
    rng = np.random.default_rng(0)
    for _ in range(5):
        n = 6
        W = rng.random((n, n)) * (rng.random((n, n)) < 0.4)
        np.fill_diagonal(W, 0)
        G = nx.from_numpy_array(W, create_using=nx.DiGraph)
        pr = nx.pagerank(G, alpha=0.85, weight="weight", tol=1e-12, max_iter=1000)
        assert np.allclose(ne.pagerank_dense(W), [pr[i] for i in range(n)], atol=1e-6)
        if W.sum() > 0:
            h, a = nx.hits(G, max_iter=5000, tol=1e-12)
            _, a2 = ne.hits_dense(W, iters=5000, tol=1e-14)
            assert np.allclose(a2, [a[i] for i in range(n)], atol=1e-4)


# ---------------------------------------------------------------------- synthetic db: solver + pipeline
@pytest.fixture(scope="module")
def synth_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("synth") / "s.db"
    synth_data.generate(str(path), n_stories=80, seed=7)
    db = connect(str(path))
    yield db
    db.close()


def total_score(C, score, parent):
    best = {}
    for k in range(len(C.dst)):
        key = (C.src[k], C.dst[k])
        best[key] = max(best.get(key, -np.inf), score[k])
    return sum(best[(parent[v], v)] for v in range(len(parent)))


@pytest.mark.parametrize("tau", [0.0, 2.0])
def test_fast_solver_matches_edmonds(synth_db, tau):
    D = bt.StoryData(synth_db)
    P = dict(bt.DEFAULT_PARAMS, tau=tau, g=1.0)
    C = bt.candidates(D, D.t, tau)
    score = bt.edge_scores(C, P)
    p_fast, _ = bt.solve(D, C, score)
    p_nx = bt.best_parents_nx(D, C, score)
    assert not bt.cycle_nodes(p_fast).any()
    assert total_score(C, score, p_fast) == pytest.approx(total_score(C, score, p_nx))


def test_synth_truth_consistency(synth_db):
    tr = pd.read_sql("SELECT * FROM synth_truth", synth_db)
    so = pd.read_sql("SELECT * FROM story_origin", synth_db)
    assert len(so) == 80 and set(so.annotator) == {"synth"}
    urls = set(tr.url)
    assert all(p == "ROOT" or p.startswith("EXT:") or p in urls for p in tr.parent_node)
    pairs = pd.read_sql("SELECT * FROM pairs", synth_db)
    assert (pairs.delay_hours >= 0).all()
    lab = pd.read_sql("SELECT p.*, l.label FROM pairs p JOIN labels l USING(pair_id)", synth_db)
    der = lab.label.isin(["verbatim", "near"])
    assert lab[der].cont_dst_in_src.mean() > lab[lab.label == "same_event"].cont_dst_in_src.mean()


def test_pipeline_on_synthetic(synth_db, tmp_path):
    D = bt.StoryData(synth_db)
    labels = bt.load_labels(synth_db, ["synth"])
    truth = bt.load_truth(synth_db)
    small = dict(b=[0, 5], c=[0, 2], d=[0.5], theta=[-1, 0], c_ext=[4, 8], origin_rule=["subtree"])
    res = bt.fit(D, labels, truth, test_frac=0.5, seed=0, grid=small)
    assert res["test"]["acc1"] > res["test_first_published_acc1"]
    assert res["test"]["parent_acc"] > 0.7
    rows, parent, org = bt.build(D, res["params"])
    bt.write_edges(synth_db, rows)
    tab, comm_eval, rc = la.analyse(synth_db, str(tmp_path), verbose=False)
    outlets = tab[~tab.is_external]
    assert outlets.pagerank.idxmax() in {"vietnamplus", "tuoitre", "vnexpress"}
    assert outlets.hub.idxmax() == "znews"
    assert os.path.exists(tmp_path / "outlet_network.png")
    c, s, acc = cascades.analyse(synth_db, str(tmp_path), verbose=False)
    assert len(c) == 80 and (c.cascade_size <= c.n_articles).all()
    nres = ne.run(D, labels, res["test_story_ids"], res["params"], [0, 60], reps=2,
                  verbose=False, P_tol=dict(res["params"], tau=2.0, g=1.0))
    a0 = nres[nres.sigma_min == 0].set_index("method").acc1
    a60 = nres[nres.sigma_min == 60].set_index("method").acc1
    assert a0["arborescence"] > a0["first"]
    assert a60["arborescence_tol"] > a60["first"]


def test_edmonds_random_graphs_match_networkx():
    rng = np.random.default_rng(1)
    for _ in range(200):
        n = int(rng.integers(2, 9))
        edges = [(-1, v, float(rng.normal())) for v in range(n)]
        for u in range(n):
            for v in range(n):
                if u != v and rng.random() < 0.6:
                    edges.append((u, v, float(rng.normal(1, 2))))
        res = bt.edmonds(edges, -1)
        assert sorted(res) == list(range(n))
        par = {v: edges[k][0] for v, k in res.items()}
        for v in range(n):          # no cycles: every node reaches the root
            seen, x = set(), v
            while x != -1:
                assert x not in seen
                seen.add(x)
                x = par[x]
        G = nx.DiGraph()
        for u, v, w in edges:
            if not G.has_edge(u, v) or G[u][v]["weight"] < w + 100:
                G.add_edge(u, v, weight=w + 100)
        T = nx.maximum_spanning_arborescence(G)
        assert sum(edges[k][2] for k in res.values()) == pytest.approx(
            sum(G[u][v]["weight"] - 100 for u, v in T.edges()))
