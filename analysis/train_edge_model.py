"""Edge probability for candidate pairs, written to pairs.p_derived (decisions D9/D10 in docs/DECISIONS.md).

p_edge = P(same story | features) x P(text reuse | containment features)
  - P(same story): logistic regression on all pair features, target `label != unrelated`, trained on the agent
    judges (llm_labels, majority vote per pair).
  - P(text reuse): logistic regression on cont_dst_in_src and log(shared_sents), target `derived`, trained on the
    194 human:legacy labels (they saw overlap5 while labelling, so this calibration is optimistic).
The first draft (target = derived OR common_source) is still reported for comparison (`reuse_v1`).

    python analysis/train_edge_model.py --db data/news_v2.db                 # CV report + write p_derived
    python analysis/train_edge_model.py --db data/news_v2.db --no-write      # report only
"""
import argparse
import json
import os
import sys

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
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


def agent_targets(con, models_like="agent:%"):
    L = pd.read_sql("SELECT pair_id, model, label, direction_hint FROM llm_labels WHERE model LIKE ?",
                    con, params=(models_like,))
    if L.empty:
        return pd.DataFrame(columns=["pair_id", "reuse", "derived", "n_votes"])
    L["reuse"] = L.label.isin(DERIVED) | ((L.label == "same_event") & (L.direction_hint == "common_source"))
    L["derived"] = L.label.isin(DERIVED)
    g = L.groupby("pair_id").agg(reuse=("reuse", "mean"), derived=("derived", "mean"), n_votes=("label", "size"))
    g["reuse"] = (g.reuse >= 0.5).astype(int)
    g["derived"] = (g.derived >= 0.5).astype(int)
    g["same_story"] = (L.assign(ss=L.label != "unrelated").groupby("pair_id").ss.mean() >= 0.5).astype(int)
    return g.reset_index()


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
    T = agent_targets(con).set_index("pair_id")
    T = T[T.index.isin(p.index)]
    X, y = X_all.loc[T.index], T.reuse
    print(f"training pairs: {len(y)} (reuse={int(y.sum())}, not={int((1 - y).sum())})")

    models = {
        "logreg": make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced")),
        "gbdt": HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                               class_weight="balanced", random_state=a.seed),
    }
    report = {"target": "reuse (D9)", "n_train": int(len(y)), "n_pos": int(y.sum()), "cv": {}, "baselines": {}}
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=a.seed)
    best, best_auc = None, -1
    for name, m in models.items():
        s = cross_val_predict(m, X, y, cv=cv, method="predict_proba")[:, 1]
        report["cv"][name] = metrics(y, s)
        print(f"CV {name:7s} {report['cv'][name]}")
        if report["cv"][name]["auc"] > best_auc:
            best, best_auc = name, report["cv"][name]["auc"]
    for f in ["cosine", "cont_dst_in_src", "jaccard"]:
        report["baselines"][f] = metrics(y, X[f], thr=0.5)
        print(f"baseline {f:16s} auc={report['baselines'][f]['auc']} pr_auc={report['baselines'][f]['pr_auc']}")

    report["reuse_v1_cv"] = report.pop("cv")

    # --- (1) P(same story) from agent labels
    ys = T.same_story
    m_story = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced"))
    s_cv = cross_val_predict(m_story, X, ys, cv=cv, method="predict_proba")[:, 1]
    report["same_story_cv"] = metrics(ys, s_cv)
    print("CV P(same story):", report["same_story_cv"], "| cosine alone auc:", metrics(ys, X.cosine)["auc"])
    m_story.fit(X, ys)
    p_story = m_story.predict_proba(X_all)[:, 1]

    # --- (2) P(text reuse) from human legacy labels
    H = pd.read_sql("SELECT pair_id, label FROM labels WHERE annotator='human:legacy'", con)
    H = H[H.pair_id.isin(p.index)].drop_duplicates("pair_id")
    RF = ["cont_dst_in_src", "shared_sents_log"]
    yh = H.label.isin(DERIVED).astype(int).values
    Xh = X_all.loc[H.pair_id, RF]
    m_reuse = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))
    cvh = StratifiedKFold(n_splits=5, shuffle=True, random_state=a.seed)
    r_cv = cross_val_predict(m_reuse, Xh, yh, cv=cvh, method="predict_proba")[:, 1]
    report["text_reuse_cv_on_human_legacy"] = metrics(pd.Series(yh), r_cv)
    print("CV P(text reuse) on human:legacy:", report["text_reuse_cv_on_human_legacy"])
    m_reuse.fit(Xh, yh)
    p_reuse = m_reuse.predict_proba(X_all[RF])[:, 1]
    s_all = p_story * p_reuse
    report["chosen"] = "p_same_story x p_text_reuse"
    report["story_coef"] = {f: round(float(c), 3) for f, c in zip(FEATURES, m_story[-1].coef_[0])}
    report["reuse_coef"] = {f: round(float(c), 3) for f, c in zip(RF, m_reuse[-1].coef_[0])}
    # agreement of the product with the agents' notion of text-sharing pairs (derived or common source)
    report["product_vs_agent_reuse_v1"] = metrics(y, pd.Series(s_all, index=p.index).loc[T.index])
    print("product vs agent reuse_v1 (in-sample for P(same story)):", report["product_vs_agent_reuse_v1"])

    report["legacy_human_derived_cont_alone"] = metrics(pd.Series(yh), Xh["cont_dst_in_src"].values)

    dist = pd.Series(s_all).describe(percentiles=[.25, .5, .75, .9]).round(3).to_dict()
    report["p_distribution_all_pairs"] = dist
    report["pairs_p_ge_0.5"] = int((s_all >= 0.5).sum())
    print(f"all pairs: {len(s_all)}, P(reuse)>=0.5: {report['pairs_p_ge_0.5']}")
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    json.dump(report, open(a.out, "w"), indent=1, ensure_ascii=False)
    if not a.no_write:
        con.executemany("UPDATE pairs SET p_derived=? WHERE pair_id=?",
                        [(float(v), int(i)) for i, v in zip(p.index, s_all)])
        con.commit()
        print(f"wrote pairs.p_derived (p_same_story x p_text_reuse); report -> {a.out}")
    con.close()


if __name__ == "__main__":
    main()
