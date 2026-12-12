"""Edge probability for candidate pairs, written to pairs.p_derived (decisions D9, D10 and D14 in docs/DECISIONS.md).

p_edge = P(same story | features) x P(text reuse | containment features)
  - P(same story): logistic regression on all pair features, target `label != unrelated`, trained on the team's gold
    pairs (majority of the votes per pair).
  - P(text reuse): logistic regression on cont_dst_in_src and log(shared_sents), target `derived`, trained on the
    earlier pairs labelled by the team (annotator human:legacy; they saw overlap5, so this calibration is optimistic).
Gold pairs that share an article are kept in the same cross-validation fold. The out-of-fold probabilities of the gold
pairs go to edge_oof.csv; analysis/gold_eval.py scores those, never the in-sample ones.

    python analysis/train_edge_model.py --db data/news_v2.db                 # CV report + write p_derived
    python analysis/train_edge_model.py --db data/news_v2.db --no-write      # report only
"""
import argparse
import json
import os
import sys

import networkx as nx
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, os.path.dirname(__file__))
import db as dbm  # noqa: E402

FEATURES = ["cosine", "jaccard", "cont_dst_in_src", "cont_src_in_dst", "shared_sents_log", "title_sim",
            "num_overlap", "quote_overlap", "credit_match", "common_credit", "delay_log"]
DERIVED = set(dbm.DERIVED)


def feature_frame(p):
    X = pd.DataFrame(index=p.index)
    for c in ["cosine", "jaccard", "cont_dst_in_src", "cont_src_in_dst", "title_sim", "num_overlap",
              "quote_overlap", "credit_match", "common_credit"]:
        X[c] = pd.to_numeric(p[c], errors="coerce")
    X["shared_sents_log"] = np.log1p(pd.to_numeric(p["shared_sents"], errors="coerce").clip(lower=0))
    X["delay_log"] = np.log1p(pd.to_numeric(p["delay_hours"], errors="coerce").abs())
    return X[FEATURES].fillna(0.0)


def gold_targets(con):
    """One row per pair labelled in the gold set: same_story = majority of the votes is not `unrelated`."""
    L = pd.read_sql("SELECT pair_id, annotator, label FROM labels WHERE annotator LIKE 'human:%' "
                    "AND annotator != 'human:legacy'", con).drop_duplicates(["pair_id", "annotator"], keep="last")
    g = (L.assign(ss=L.label != "unrelated").groupby("pair_id").ss.mean() > 0.5).astype(int)
    return g.rename("same_story").reset_index()


def article_groups(p):
    """Connected components of the pair graph (pairs sharing an article get the same group)."""
    G = nx.Graph()
    G.add_edges_from(zip(p.src_url, p.dst_url))
    comp = {u: k for k, c in enumerate(nx.connected_components(G)) for u in c}
    return p.src_url.map(comp).to_numpy()


def metrics(y, s, thr=0.5):
    yhat = (s >= thr).astype(int)
    return dict(n=int(len(y)), pos=int(y.sum()), auc=round(roc_auc_score(y, s), 3) if y.nunique() > 1 else None,
                pr_auc=round(average_precision_score(y, s), 3) if y.nunique() > 1 else None,
                precision=round(precision_score(y, yhat, zero_division=0), 3),
                recall=round(recall_score(y, yhat, zero_division=0), 3),
                f1=round(f1_score(y, yhat, zero_division=0), 3))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=dbm.DB_PATH)
    ap.add_argument("--out", default="data/results/edge_model.json")
    ap.add_argument("--no-write", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()

    con = dbm.connect(a.db)
    p = pd.read_sql("SELECT * FROM pairs", con).set_index("pair_id")
    X_all = feature_frame(p)
    T = gold_targets(con).set_index("pair_id")
    T = T[T.index.isin(p.index)]
    if T.empty:
        raise SystemExit("no gold pair labels (human:*); import them with analysis/label_package.py")
    X, ys = X_all.loc[T.index], T.same_story
    groups = article_groups(p.loc[T.index])
    print(f"gold pairs: {len(ys)} (same story {int(ys.sum())}), {len(set(groups))} article groups")
    report = {"n_gold": int(len(ys)), "n_same_story": int(ys.sum()), "n_groups": int(len(set(groups)))}

    # --- (1) P(same story)
    def story_model():
        return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced"))
    cv = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=a.seed)
    s_cv = cross_val_predict(story_model(), X, ys, cv=cv, groups=groups, method="predict_proba")[:, 1]
    report["same_story_cv"] = metrics(ys, s_cv)
    report["baselines"] = {f: metrics(ys, X[f])["auc"] for f in ["cosine", "cont_dst_in_src", "jaccard"]}
    print("CV P(same story):", report["same_story_cv"], "| single features, AUC:", report["baselines"])
    m_story = story_model().fit(X, ys)
    p_story = m_story.predict_proba(X_all)[:, 1]

    # --- (2) P(text reuse) from the earlier team labels
    H = pd.read_sql("SELECT pair_id, label FROM labels WHERE annotator='human:legacy'", con)
    H = H[H.pair_id.isin(p.index)].drop_duplicates("pair_id")
    RF = ["cont_dst_in_src", "shared_sents_log"]
    yh = H.label.isin(DERIVED).astype(int).values
    Xh = X_all.loc[H.pair_id, RF]
    m_reuse = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))
    gh = article_groups(p.loc[H.pair_id])
    r_cv = cross_val_predict(m_reuse, Xh, yh, cv=cv, groups=gh, method="predict_proba")[:, 1]
    report["text_reuse_cv_on_human_legacy"] = metrics(pd.Series(yh), r_cv)
    print("CV P(text reuse) on human:legacy:", report["text_reuse_cv_on_human_legacy"])
    m_reuse.fit(Xh, yh)
    p_reuse = m_reuse.predict_proba(X_all[RF])[:, 1]
    s_all = p_story * p_reuse
    report["chosen"] = "p_same_story x p_text_reuse"
    report["story_coef"] = {f: round(float(c), 3) for f, c in zip(FEATURES, m_story[-1].coef_[0])}
    report["reuse_coef"] = {f: round(float(c), 3) for f, c in zip(RF, m_reuse[-1].coef_[0])}
    oof = pd.DataFrame({"pair_id": T.index, "p_same_story_oof": s_cv,
                        "p_text_reuse": pd.Series(p_reuse, index=p.index).loc[T.index].to_numpy()})
    oof["p_derived_oof"] = oof.p_same_story_oof * oof.p_text_reuse

    report["legacy_human_derived_cont_alone"] = metrics(pd.Series(yh), Xh["cont_dst_in_src"].values)

    dist = pd.Series(s_all).describe(percentiles=[.25, .5, .75, .9]).round(3).to_dict()
    report["p_distribution_all_pairs"] = dist
    report["pairs_p_ge_0.5"] = int((s_all >= 0.5).sum())
    print(f"all pairs: {len(s_all)}, P(reuse)>=0.5: {report['pairs_p_ge_0.5']}")
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    oof.to_csv(os.path.join(os.path.dirname(a.out), "edge_oof.csv"), index=False)
    json.dump(report, open(a.out, "w"), indent=1, ensure_ascii=False)
    if not a.no_write:
        con.executemany("UPDATE pairs SET p_derived=? WHERE pair_id=?",
                        [(float(v), int(i)) for i, v in zip(p.index, s_all)])
        con.commit()
        print(f"wrote pairs.p_derived (p_same_story x p_text_reuse); report -> {a.out}")
    con.close()


if __name__ == "__main__":
    main()
