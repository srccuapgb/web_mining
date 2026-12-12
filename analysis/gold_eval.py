"""Evaluation on the blind human gold set (300 pairs, 80 stories): agreement, edge model, story origins.

    python analysis/gold_eval.py --db data/news_v2.db --gold-dir data/gold --out data/results/gold_eval.json

The same-story factor of the edge model is trained on these pairs, so `p_derived` is replaced here by its out-of-fold
value (edge_oof.csv from train_edge_model.py; pairs sharing an article stay in one fold). Three targets:
  derived      verbatim / near / rewrite (B was made from A)
  propagation  derived, or same_event with a common source ticked (decision D9)
  same_story   anything but unrelated
Each target is the majority of the voters' yes/no answers to it (ties: no), so a three-way split such as
near / verbatim / same_event counts as derived (decision D13).
The sample is stratified, so every score is given unweighted and weighted by the stratum weights
(weighted = estimate for all candidate pairs). CIs: 1,000 bootstrap resamples of the items.
"""
import argparse
import json
import os
import sys
from itertools import combinations

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "analysis"))
import build_trees as bt  # noqa: E402
from analysis.agreement import adjudicate, cohen_kappa, load_labels, pairwise_agreement  # noqa: E402
from analysis.db import connect  # noqa: E402

SCORES = ["p_derived", "cont_dst_in_src", "cosine", "jaccard"]


def fleiss_kappa(table):
    """table: items x categories counts, with the same number of votes for every item."""
    m = np.asarray(table, float)
    n = m.sum(1)[0]
    p_item = ((m ** 2).sum(1) - n) / (n * (n - 1))
    pe = ((m.sum(0) / m.sum()) ** 2).sum()
    return float((p_item.mean() - pe) / (1 - pe)) if pe < 1 else 1.0


def votes_table(wide, cats):
    return np.array([[sum(v == c for v in row) for c in cats] for row in wide.to_numpy()])


TARGETS = ("derived", "propagation", "same_story")


def binary_targets(lab):
    """Per-vote yes/no columns for the three targets."""
    der = lab.label.isin(["verbatim", "near", "rewrite"])
    return lab.assign(derived=der.astype(int),
                      propagation=(der | ((lab.label == "same_event") & (lab.common_source == 1))).astype(int),
                      same_story=(lab.label != "unrelated").astype(int))


def stratified_share_ci(d, t, B=1000, seed=0):
    """Weighted share of target t with a bootstrap CI that resamples pairs within each stratum."""
    rng, groups, out = np.random.default_rng(seed), [g for _, g in d.groupby("stratum")], []
    for _ in range(B):
        num = sum(g.weight.to_numpy() @ g[t].to_numpy()[rng.integers(0, len(g), len(g))] for g in groups)
        out.append(num / d.weight.sum())
    return [float(np.average(d[t], weights=d.weight))] + [float(x) for x in np.percentile(out, [2.5, 97.5])]


def prf(y, pred, w):
    tp, fp, fn = (w * pred * y).sum(), (w * pred * (1 - y)).sum(), (w * (1 - pred) * y).sum()
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    return float(p), float(r), float(2 * p * r / (p + r)) if p + r > 0 else float("nan")


def score_row(y, s, w, thr=None, B=1000, seed=0):
    out = dict(auc=float(roc_auc_score(y, s, sample_weight=w)),
               pr_auc=float(average_precision_score(y, s, sample_weight=w)))
    rng, boots = np.random.default_rng(seed), []
    for _ in range(B):
        i = rng.integers(0, len(y), len(y))
        if 0 < y[i].sum() < len(y):
            boots.append(roc_auc_score(y[i], s[i], sample_weight=w[i]))
    out["auc_ci"] = [float(x) for x in np.percentile(boots, [2.5, 97.5])]
    if thr is not None:
        out["precision"], out["recall"], out["f1"] = prf(y, (s >= thr).astype(int), w)
    return out


def story_votes(db, story_ids):
    so = pd.read_sql("SELECT story_id, annotator, origin FROM story_origin WHERE annotator LIKE 'human:%'", db)
    return so[so.story_id.isin(set(story_ids))]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default="data/news_v2.db")
    ap.add_argument("--gold-dir", default=os.path.join("data", "gold"))
    ap.add_argument("--out", default=os.path.join("data", "results", "gold_eval.json"))
    ap.add_argument("--oof", default="edge_oof.csv", help="out-of-fold predictions, next to --out")
    ap.add_argument("--annotators", default="human:*", help="comma list ('x*' = prefix), e.g. for a sensitivity check")
    a = ap.parse_args()
    who = [x.strip() for x in a.annotators.split(",") if x.strip()]
    db = connect(a.db)
    gp = pd.read_csv(os.path.join(a.gold_dir, "pairs_gold.csv"))
    gs = pd.read_csv(os.path.join(a.gold_dir, "stories_gold.csv"))
    res = {}

    # ---- agreement on the overlap items
    lab = load_labels(db, include_agents=False, include_legacy=False, pair_ids=gp.pair_id)
    lab = lab[lab.annotator.map(lambda x: bt.annotator_match(x, who))]
    ov = lab[lab.pair_id.isin(gp[gp.overlap == 1].pair_id)]
    # an annotator counts as an overlap voter only if they labelled the overlap part
    pa = pairwise_agreement(ov, min_common=20)
    wide = ov.pivot(index="pair_id", columns="annotator", values="label").dropna()
    cats = ["verbatim", "near", "rewrite", "same_event", "unrelated"]
    bt_ = binary_targets(ov)
    bw = {t: bt_.pivot(index="pair_id", columns="annotator", values=t).loc[wide.index].astype(bool) for t in TARGETS}
    res["pair_agreement"] = dict(
        n=len(wide), annotators=list(wide.columns), pairwise=pa.to_dict("records"),
        fleiss_5=fleiss_kappa(votes_table(wide, cats)), **{f"fleiss_{t}": fleiss_kappa(votes_table(bw[t], [True, False])) for t in TARGETS})
    print(pa.round(3).to_string(index=False))

    # ---- edge model as a held-out test
    adj = adjudicate(lab)
    res["pair_status"] = adj.status.value_counts().to_dict()
    res["gold_labels"] = adj.gold_label.value_counts().to_dict()
    P = pd.read_sql("SELECT pair_id, p_derived, cont_dst_in_src, cosine, jaccard FROM pairs", db)
    oof = pd.read_csv(os.path.join(os.path.dirname(a.out), a.oof)).set_index("pair_id").p_derived_oof
    P["p_derived"] = P.pair_id.map(oof)
    d = adj.merge(P.dropna(subset=["p_derived"]), on="pair_id").merge(gp[["pair_id", "weight", "stratum"]], on="pair_id")
    maj = (binary_targets(lab).groupby("pair_id")[list(TARGETS)].mean() > 0.5).astype(int).reset_index()
    d = d.drop(columns=[c for c in TARGETS if c in d]).merge(maj, on="pair_id")
    res["population_pairs"] = float(d.weight.sum())
    res["population_share"] = {t: stratified_share_ci(d, t) for t in TARGETS}
    hi = d[d.p_derived >= 0.5]
    res["p_ge_0.5"] = dict(n=len(hi), **{t: float(np.average(hi[t], weights=hi.weight))
                                         for t in TARGETS})
    res["edge_model"] = {}
    for t in TARGETS:
        y = d[t].to_numpy()
        block = dict(n=len(y), pos=int(y.sum()))
        for c in SCORES:
            s, thr = d[c].fillna(0).to_numpy(float), (0.5 if c in ("p_derived", "cont_dst_in_src") else None)
            block[c] = dict(unweighted=score_row(y, s, np.ones(len(y)), thr),
                            weighted=score_row(y, s, d.weight.to_numpy(float), thr))
        res["edge_model"][t] = block
        print(f"\n{t}: {block['pos']}/{block['n']} positive")
        print(pd.DataFrame({(c, k): {m: v for m, v in block[c][k].items() if m != 'auc_ci'}
                            for c in SCORES for k in ("unweighted", "weighted")}).T.round(3).to_string())

    # ---- story origins
    sv = story_votes(db, gs.story_id)
    sv = sv[sv.annotator.map(lambda x: bt.annotator_match(x, who))].copy()
    sv["kind"] = np.where(sv.origin == "unclear", "unclear", np.where(sv.origin.str.startswith("http"), "article", "external"))
    ow = sv[sv.story_id.isin(gs[gs.overlap == 1].story_id)]
    wo = ow.pivot(index="story_id", columns="annotator", values="origin").dropna()
    wk = ow.pivot(index="story_id", columns="annotator", values="kind").dropna()
    res["story_agreement"] = dict(
        n=len(wo), pairwise=[dict(annotator_1=x, annotator_2=y, same_origin=float((wo[x] == wo[y]).mean()),
                                  kappa_origin=cohen_kappa(wo[x], wo[y]), kappa_identified=cohen_kappa(
                                      wk[x] != "unclear", wk[y] != "unclear"))
                             for x, y in combinations(wo.columns, 2)],
        unanimous=int((wo.nunique(axis=1) == 1).sum()))
    labels = {s: o for s, o in bt.load_labels(db, who).items() if s in set(gs.story_id)}
    D = bt.StoryData(db)
    reach = [s for s in labels if (s, labels[s]) in D.node_index]
    n_unclear = sum(1 for _, g in sv.groupby("story_id")
                    if g.origin.value_counts().iloc[0] * 2 > len(g) and g.origin.value_counts().index[0] == "unclear")
    res["story_gold"] = dict(stories=int(sv.story_id.nunique()), unclear=n_unclear, usable=len(labels),
                             no_majority=int(sv.story_id.nunique()) - n_unclear - len(labels),
                             article=sum(o.startswith("http") for o in labels.values()),
                             external=sum(o.startswith("EXT:") for o in labels.values()), reachable=len(reach),
                             reachable_origins={str(s): labels[s] for s in reach})
    print("\nstory agreement:", json.dumps(res["story_agreement"], ensure_ascii=False))
    print("story gold:", json.dumps(res["story_gold"], ensure_ascii=False))
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1, ensure_ascii=False)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
