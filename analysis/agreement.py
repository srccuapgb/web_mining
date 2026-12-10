"""Inter-annotator agreement, adjudication and score evaluation (Phase B, eval agent).

Usage:
    python analysis/agreement.py report      [--include-agents] [--gold data/gold/pairs_gold.csv]
    python analysis/agreement.py adjudicate  [--out data/gold/adjudicated.csv]
    python analysis/agreement.py scores      [--cols cosine,cont_dst_in_src,p_derived] [--llm all]
                                             [--min-tier 2] [--weighted]

Annotator tiers (used by adjudication; higher wins):
    3  human:adj*          adjudicator, final say
    2  human:<name>        blind human labels (app/label_app.py)
    1  human:legacy        old labels, not blind (annotators saw overlap5)
    0  agent:<name> / *    provisional LLM / subagent labels
Within the top tier present for a pair: majority vote; a tie is flagged and resolved
towards the less "derived" label (verbatim > near > rewrite > same_event > unrelated),
following the guideline rule "when unsure between rewrite and same_event choose same_event".

Library functions (import from other scripts):
    cohen_kappa, load_labels, pairwise_agreement, confusion, annotator_counts, adjudicate,
    evaluate_score, evaluation_frame.
"""
import argparse
import os
import re
import sys
from itertools import combinations

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from analysis.db import connect  # noqa: E402

LABELS = ["verbatim", "near", "rewrite", "same_event", "unrelated"]
DERIVED_LABELS = ("verbatim", "near", "rewrite")
SEVERITY = {"verbatim": 4, "near": 3, "rewrite": 2, "same_event": 1, "unrelated": 0}
DIRECTIONS = ["src_to_dst", "dst_to_src", "common_source", "unclear"]
CS_RE = re.compile(r"\[common_source(?::([^\]]*))?\]")
GOLD_DIR = os.path.join("data", "gold")


# ---------------------------------------------------------------- helpers
def is_derived(label):
    """1 if derived, 0 if a known non-derived label, NaN otherwise."""
    if label is None or (isinstance(label, float) and np.isnan(label)):
        return np.nan
    if label in DERIVED_LABELS:
        return 1
    if label in ("same_event", "unrelated"):
        return 0
    return np.nan


def common_source_tag(source=None):
    """Note tag written by the labelling app for the 'common source' checkbox."""
    source = (source or "").strip().replace("]", "")
    return f"[common_source:{source}]" if source else "[common_source]"


def parse_common_source(note):
    """Return (flag, source_name) from a label note."""
    if not isinstance(note, str):
        return False, None
    m = CS_RE.search(note)
    if not m:
        return False, None
    return True, (m.group(1) or None)


def annotator_tier(name):
    name = str(name)
    if name.startswith("human:adj"):
        return 3
    if name == "human:legacy":
        return 1
    if name.startswith("human:"):
        return 2
    return 0


# ---------------------------------------------------------------- kappa
def cohen_kappa(a, b, labels=None):
    """Cohen's kappa for two equal-length label sequences (NaN-free).

    Returns 1.0 when both raters use one identical category (perfect, no variance),
    and NaN for empty input.
    """
    a = list(a)
    b = list(b)
    if len(a) != len(b):
        raise ValueError("sequences differ in length")
    n = len(a)
    if n == 0:
        return float("nan")
    cats = list(labels) if labels is not None else sorted(set(a) | set(b), key=str)
    idx = {c: i for i, c in enumerate(cats)}
    m = np.zeros((len(cats), len(cats)))
    for x, y in zip(a, b):
        m[idx[x], idx[y]] += 1
    po = np.trace(m) / n
    pe = float((m.sum(1) / n) @ (m.sum(0) / n))
    if pe >= 1.0:
        return 1.0 if po >= 1.0 else 0.0
    return float((po - pe) / (1 - pe))


# ---------------------------------------------------------------- loading
def load_labels(db, include_agents=True, include_legacy=True, pair_ids=None):
    """Latest label per (pair_id, annotator) with tier and common_source columns."""
    df = pd.read_sql_query(
        "SELECT rowid AS rid, pair_id, annotator, label, created_at, note FROM labels", db)
    if not include_agents:
        df = df[df.annotator.str.startswith("human:")]
    if not include_legacy:
        df = df[df.annotator != "human:legacy"]
    if pair_ids is not None:
        df = df[df.pair_id.isin(set(pair_ids))]
    df = df[df.label.isin(LABELS)]
    df = (df.sort_values(["pair_id", "annotator", "created_at", "rid"])
            .drop_duplicates(["pair_id", "annotator"], keep="last"))
    cs = df.note.apply(parse_common_source)
    df["common_source"] = [int(f) for f, _ in cs]
    df["common_source_name"] = [s for _, s in cs]
    df["tier"] = df.annotator.map(annotator_tier)
    df["derived"] = df.label.map(is_derived)
    return df.drop(columns="rid").reset_index(drop=True)


def annotator_counts(labels_df):
    t = pd.crosstab(labels_df.annotator, labels_df.label).reindex(columns=LABELS, fill_value=0)
    t["total"] = t.sum(axis=1)
    t["derived_share"] = (t[list(DERIVED_LABELS)].sum(axis=1) / t.total).round(3)
    t["common_source"] = labels_df.groupby("annotator").common_source.sum()
    return t


def pairwise_agreement(labels_df, min_common=1):
    """One row per annotator pair: n common items, raw agreement, kappa (5-class, binary)."""
    wide = labels_df.pivot(index="pair_id", columns="annotator", values="label")
    rows = []
    for a1, a2 in combinations(sorted(wide.columns), 2):
        both = wide[[a1, a2]].dropna()
        if len(both) < min_common:
            continue
        x, y = both[a1].tolist(), both[a2].tolist()
        xb = [int(is_derived(v)) for v in x]
        yb = [int(is_derived(v)) for v in y]
        rows.append({
            "annotator_1": a1, "annotator_2": a2, "n": len(both),
            "agree_5": float(np.mean([p == q for p, q in zip(x, y)])),
            "kappa_5": cohen_kappa(x, y, LABELS),
            "agree_bin": float(np.mean([p == q for p, q in zip(xb, yb)])),
            "kappa_bin": cohen_kappa(xb, yb, [0, 1]),
        })
    return pd.DataFrame(rows, columns=["annotator_1", "annotator_2", "n", "agree_5", "kappa_5",
                                       "agree_bin", "kappa_bin"])


def confusion(labels_df, a1, a2, binary=False):
    wide = labels_df.pivot(index="pair_id", columns="annotator", values="label")[[a1, a2]].dropna()
    if binary:
        x = wide[a1].map(lambda v: "derived" if is_derived(v) == 1 else "not_derived")
        y = wide[a2].map(lambda v: "derived" if is_derived(v) == 1 else "not_derived")
        cats = ["derived", "not_derived"]
    else:
        x, y, cats = wide[a1], wide[a2], LABELS
    t = pd.crosstab(pd.Categorical(x, cats), pd.Categorical(y, cats), dropna=False)
    t.index.name, t.columns.name = a1, a2
    return t


# ---------------------------------------------------------------- adjudication
def _vote(labels):
    """Majority label; tie -> least severe of the tied labels. Returns (label, status)."""
    counts = pd.Series(labels).value_counts()
    top = counts[counts == counts.max()].index.tolist()
    if len(labels) == 1:
        return labels[0], "single"
    if len(counts) == 1:
        return labels[0], "unanimous"
    if len(top) == 1:
        return top[0], "majority"
    return min(top, key=lambda l: SEVERITY[l]), "tie"


def adjudicate(labels_df):
    """One gold row per pair_id. See module docstring for the rules.

    Columns: pair_id, gold_label, gold_derived, tier, n_votes, status, votes,
    common_source, flag, lower_tier_disagree.
    flag is True for 'tie' and 'majority' (some top-tier annotator disagreed).
    """
    out = []
    for pid, g in labels_df.groupby("pair_id"):
        tier = int(g.tier.max())
        top = g[g.tier == tier]
        if tier == 3:  # adjudicator: latest adjudicator label wins
            top = top.sort_values("created_at").tail(1)
            label, status = top.label.iloc[0], "adjudicated"
        else:
            label, status = _vote(top.label.tolist())
        gold_d = is_derived(label)
        lower = g[g.tier < tier]
        lower_dis = bool(len(lower) and (lower.derived != gold_d).any())
        out.append({
            "pair_id": int(pid), "gold_label": label, "gold_derived": int(gold_d),
            "tier": tier, "n_votes": len(top), "status": status,
            "votes": "; ".join(f"{a}={l}" for a, l in zip(g.annotator, g.label)),
            "common_source": int(top.common_source.mean() >= 0.5),
            "flag": status in ("tie", "majority"),
            "lower_tier_disagree": lower_dis,
        })
    cols = ["pair_id", "gold_label", "gold_derived", "tier", "n_votes", "status", "votes",
            "common_source", "flag", "lower_tier_disagree"]
    return pd.DataFrame(out, columns=cols)


# ---------------------------------------------------------------- score evaluation
def _prf(y, pred, w):
    tp = float(np.sum(w * (pred == 1) * (y == 1)))
    fp = float(np.sum(w * (pred == 1) * (y == 0)))
    fn = float(np.sum(w * (pred == 0) * (y == 1)))
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    f = 2 * p * r / (p + r) if (p == p and r == r and p + r) else float("nan")
    return p, r, f


def evaluate_score(df, score_col, gold_col="gold_derived", thresholds=None, weight_col=None):
    """P/R/F1 (and AUC) of one score column against the binary gold.

    - numeric column (cosine, cont_dst_in_src, p_derived, ...): AUC plus one row per threshold
      in `thresholds` and a row for the best-F1 threshold (optimistic: tuned on the same data).
    - string column (an LLM / annotator label): mapped to derived 0/1, one row (threshold=None).
    Returns a DataFrame with columns score, threshold, n, pos, precision, recall, f1, auc, kind.
    """
    from sklearn.metrics import roc_auc_score
    d = df[[gold_col, score_col] + ([weight_col] if weight_col else [])].dropna()
    y = d[gold_col].astype(int).to_numpy()
    w = d[weight_col].to_numpy(float) if weight_col else np.ones(len(d))
    base = {"score": score_col, "n": len(d), "pos": int(y.sum())}
    rows = []
    s = d[score_col]
    if not pd.api.types.is_numeric_dtype(s):
        pred = s.map(is_derived)
        keep = pred.notna().to_numpy()
        y2, p2, w2 = y[keep], pred[keep].astype(int).to_numpy(), w[keep]
        p, r, f = _prf(y2, p2, w2)
        auc = (roc_auc_score(y2, p2, sample_weight=w2)
               if len(set(y2)) == 2 else float("nan"))
        rows.append({**base, "n": int(keep.sum()), "threshold": None, "precision": p,
                     "recall": r, "f1": f, "auc": auc, "kind": "label"})
        return pd.DataFrame(rows)
    x = s.astype(float).to_numpy()
    auc = roc_auc_score(y, x, sample_weight=w) if len(set(y)) == 2 else float("nan")
    for t in (thresholds or []):
        p, r, f = _prf(y, (x >= t).astype(int), w)
        rows.append({**base, "threshold": t, "precision": p, "recall": r, "f1": f, "auc": auc,
                     "kind": "fixed"})
    best = None
    for t in np.unique(x):
        p, r, f = _prf(y, (x >= t).astype(int), w)
        if f == f and (best is None or f > best[3]):
            best = (t, p, r, f)
    if best:
        rows.append({**base, "threshold": float(best[0]), "precision": best[1], "recall": best[2],
                     "f1": best[3], "auc": auc, "kind": "best_f1"})
    return pd.DataFrame(rows)


def evaluation_frame(db, gold_df, llm_models=None):
    """gold_df (pair_id, gold_derived, ...) joined with pair features and LLM labels.

    LLM labels appear as string columns named 'llm:<model>'.
    """
    feats = pd.read_sql_query("SELECT * FROM pairs", db)
    df = gold_df.merge(feats, on="pair_id", how="left")
    llm = pd.read_sql_query("SELECT pair_id, model, label FROM llm_labels", db)
    if llm_models not in (None, "all"):
        llm = llm[llm.model.isin(llm_models)]
    if len(llm):
        llm = llm.drop_duplicates(["pair_id", "model"], keep="last")
        wide = llm.pivot(index="pair_id", columns="model", values="label")
        wide.columns = [f"llm:{c}" for c in wide.columns]
        df = df.merge(wide, left_on="pair_id", right_index=True, how="left")
    return df


# ---------------------------------------------------------------- CLI
def _gold_ids(path):
    if path and os.path.exists(path):
        return pd.read_csv(path).pair_id.astype(int).tolist()
    return None


def cmd_report(args, db):
    lab = load_labels(db, include_agents=args.include_agents, pair_ids=_gold_ids(args.gold))
    if lab.empty:
        print("No labels yet.")
        return
    print("== Labels per annotator ==")
    print(annotator_counts(lab).to_string())
    pa = pairwise_agreement(lab, min_common=args.min_common)
    print("\n== Pairwise agreement ==")
    print(pa.to_string(index=False, float_format=lambda v: f"{v:.3f}") if len(pa) else "(no overlap)")
    if len(pa):
        top = pa.sort_values("n", ascending=False).iloc[0]
        print(f"\n== Confusion: {top.annotator_1} (rows) vs {top.annotator_2} (cols), n={top.n} ==")
        print(confusion(lab, top.annotator_1, top.annotator_2).to_string())
        print(confusion(lab, top.annotator_1, top.annotator_2, binary=True).to_string())


def cmd_adjudicate(args, db):
    lab = load_labels(db, include_agents=True)
    adj = adjudicate(lab)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    adj.to_csv(args.out, index=False)
    flagged = adj[adj.flag | adj.lower_tier_disagree]
    flagged.to_csv(args.disagreements, index=False)
    print(f"{len(adj)} pairs adjudicated -> {args.out}")
    print(adj.groupby(["tier", "status"]).size().to_string())
    print(f"{len(flagged)} flagged (top-tier disagreement or lower tier disagrees) -> {args.disagreements}")


def cmd_scores(args, db):
    lab = load_labels(db, include_agents=True)
    adj = adjudicate(lab)
    adj = adj[adj.tier >= args.min_tier]
    if adj.empty:
        print(f"No gold pairs with tier >= {args.min_tier}.")
        return
    weight_col = None
    if args.weighted and os.path.exists(args.gold):
        g = pd.read_csv(args.gold)[["pair_id", "weight"]]
        adj = adj.merge(g, on="pair_id", how="left")
        adj["weight"] = adj.weight.fillna(1.0)
        weight_col = "weight"
    df = evaluation_frame(db, adj, None if args.llm == "all" else args.llm.split(","))
    cols = [c for c in args.cols.split(",") if c in df.columns]
    if args.llm:
        cols += [c for c in df.columns if c.startswith("llm:")]
    thr = [float(t) for t in args.thresholds.split(",")] if args.thresholds else []
    res = pd.concat([evaluate_score(df, c, thresholds=thr, weight_col=weight_col)
                     for c in cols if df[c].notna().any()], ignore_index=True)
    print(f"gold: {len(adj)} pairs (tier >= {args.min_tier}), "
          f"{int(adj.gold_derived.sum())} derived; weighted={bool(weight_col)}")
    print(res.to_string(index=False, float_format=lambda v: f"{v:.3f}"))
    for c in [c for c in cols if c.startswith("llm:")]:
        d = df[["gold_label", c]].dropna()
        if len(d):
            print(f"kappa_5(gold, {c}) = {cohen_kappa(d.gold_label, d[c], LABELS):.3f} (n={len(d)})")
    if args.out:
        res.to_csv(args.out, index=False)
        print("->", args.out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=None, help="SQLite path (default: $NEWS_DB or data/news_v2.db)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("report")
    r.add_argument("--include-agents", action="store_true")
    r.add_argument("--gold", default=os.path.join(GOLD_DIR, "pairs_gold.csv"),
                   help="restrict to pairs in this CSV if it exists")
    r.add_argument("--min-common", type=int, default=5)
    a = sub.add_parser("adjudicate")
    a.add_argument("--out", default=os.path.join(GOLD_DIR, "adjudicated.csv"))
    a.add_argument("--disagreements", default=os.path.join(GOLD_DIR, "disagreements.csv"))
    s = sub.add_parser("scores")
    s.add_argument("--cols", default="cosine,jaccard,cont_dst_in_src,title_sim,p_derived")
    s.add_argument("--llm", default="all", help="'all', '' (none) or comma-separated model names")
    s.add_argument("--thresholds", default="")
    s.add_argument("--min-tier", type=int, default=2, help="2 = blind humans only, 1 adds legacy, 0 adds agents")
    s.add_argument("--weighted", action="store_true", help="reweight by stratified sampling weights")
    s.add_argument("--gold", default=os.path.join(GOLD_DIR, "pairs_gold.csv"))
    s.add_argument("--out", default="")
    args = ap.parse_args(argv)
    db = connect(args.db)
    {"report": cmd_report, "adjudicate": cmd_adjudicate, "scores": cmd_scores}[args.cmd](args, db)


if __name__ == "__main__":
    main()
