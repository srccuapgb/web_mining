"""Stratified gold samples for blind human annotation (Phase B, eval agent).

    python analysis/sample_gold.py                       # 300 pairs (100 double-annotated) + 80 stories
    python analysis/sample_gold.py --n 300 --n-overlap 100 --n-stories 80 --slots 4 --seed 20261210
    python analysis/sample_gold.py --outdir data/test_gold --db data/test_eval.db

Pairs are stratified by cont_dst_in_src bins x cosine bins. The sample size is spread as evenly
as possible over the containment bins (rare high-containment pairs are over-sampled), then over
the cosine bins inside each, by water-filling (a stratum smaller than its share gives the rest to
the others). Each sampled pair gets weight = stratum population / stratum sample size, so metrics
can be re-weighted to the candidate population (agreement.py scores --weighted).

The overlap subset (n_overlap pairs, part of the n) is labelled by every annotator; the other pairs
are dealt round-robin to `slots` annotators (column `slot`, 1..slots; 0 = overlap).
Pairs already labelled by human:legacy are excluded unless --include-legacy.

Outputs (refuses to overwrite unless --force, because annotation progress refers to them):
    <outdir>/pairs_gold.csv    pair_id, src_url, dst_url, src_outlet, dst_outlet, cont_bin, cos_bin,
                               stratum, stratum_pop, weight, overlap, slot, order
    <outdir>/stories_gold.csv  story_id, n_articles, n_outlets, size_bin, first_published,
                               stratum_pop, weight, overlap, slot, order
"""
import argparse
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from analysis.db import connect  # noqa: E402

CONT_BINS = [0.0, 0.05, 0.15, 0.30, 0.60, 1.0000001]
COS_BINS = [0.0, 0.30, 0.50, 0.70, 1.0000001]
SIZE_BINS = [3, 5, 8, 15, 10 ** 9]          # n_articles: [3,5) [5,8) [8,15) [15,inf)
DEFAULT_SEED = 20261210


def bin_labels(edges):
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        hi_s = "1" if hi > 1 and hi < 2 else ("inf" if hi >= 10 ** 9 else f"{hi:g}")
        out.append(f"[{lo:g},{hi_s})")
    return out


def assign_bin(values, edges):
    labels = bin_labels(edges)
    return pd.cut(values.clip(lower=edges[0]), edges, right=False, labels=labels).astype(str)


def waterfill(capacity, n):
    """Spread n units over keys as evenly as possible without exceeding capacity.

    Deterministic: leftover units after the even split go to keys in sorted order.
    """
    alloc = {k: 0 for k in capacity}
    n = min(n, sum(capacity.values()))
    while n > 0:
        open_keys = sorted(k for k in capacity if alloc[k] < capacity[k])
        share = n // len(open_keys)
        if share == 0:
            for k in open_keys[:n]:
                alloc[k] += 1
            break
        for k in open_keys:
            add = min(share, capacity[k] - alloc[k])
            alloc[k] += add
            n -= add
    return alloc


def _rng_pick(df, k, rng, key):
    if k >= len(df):
        return df
    idx = rng.choice(len(df), size=k, replace=False)
    return df.sort_values(key).iloc[np.sort(idx)]


def _overlap_and_slots(sample, group_col, n_overlap, slots, rng, key):
    """Mark a stratified overlap subset and deal the rest to slots; shuffle into `order`."""
    sample = sample.sort_values(key).reset_index(drop=True)
    cap = sample.groupby(group_col).size().to_dict()
    alloc = waterfill(cap, n_overlap)
    ov = set()
    for g in sorted(alloc):
        part = sample[sample[group_col] == g]
        ov |= set(_rng_pick(part, alloc[g], rng, key)[key])
    sample["overlap"] = sample[key].isin(ov).astype(int)
    sample = sample.iloc[rng.permutation(len(sample))].reset_index(drop=True)
    sample["slot"] = 0
    rest = sample.index[sample.overlap == 0]
    sample.loc[rest, "slot"] = [i % slots + 1 for i in range(len(rest))]
    # overlap items first so everyone starts with the shared set
    sample = pd.concat([sample[sample.overlap == 1], sample[sample.overlap == 0]], ignore_index=True)
    sample["order"] = range(1, len(sample) + 1)
    return sample


def candidate_pairs(db, include_legacy=False, require_text=True):
    df = pd.read_sql_query(
        "SELECT pair_id, src_url, dst_url, src_outlet, dst_outlet, cosine, cont_dst_in_src FROM pairs", db)
    n0 = len(df)
    df = df.dropna(subset=["cosine", "cont_dst_in_src"])
    if not include_legacy:
        leg = {r[0] for r in db.execute("SELECT DISTINCT pair_id FROM labels WHERE annotator='human:legacy'")}
        df = df[~df.pair_id.isin(leg)]
    if require_text:
        ok = {r[0] for r in db.execute(
            "SELECT url FROM articles WHERE body IS NOT NULL AND length(body) > 0")}
        df = df[df.src_url.isin(ok) & df.dst_url.isin(ok)]
    print(f"pairs: {n0} in table, {len(df)} eligible", file=sys.stderr)
    return df


def sample_pairs(db, n=300, n_overlap=100, slots=4, seed=DEFAULT_SEED,
                 include_legacy=False, require_text=True):
    rng = np.random.default_rng(seed)
    df = candidate_pairs(db, include_legacy, require_text)
    if df.empty:
        raise SystemExit("no eligible pairs to sample")
    df["cont_bin"] = assign_bin(df.cont_dst_in_src, CONT_BINS)
    df["cos_bin"] = assign_bin(df.cosine, COS_BINS)
    df["stratum"] = df.cont_bin + "x" + df.cos_bin
    pop = df.groupby("stratum").size()
    cont_cap = df.groupby("cont_bin").size().to_dict()
    cont_alloc = waterfill(cont_cap, n)
    parts = []
    for cb in sorted(cont_alloc):
        sub = df[df.cont_bin == cb]
        cos_alloc = waterfill(sub.groupby("cos_bin").size().to_dict(), cont_alloc[cb])
        for kb in sorted(cos_alloc):
            parts.append(_rng_pick(sub[sub.cos_bin == kb], cos_alloc[kb], rng, "pair_id"))
    s = pd.concat(parts)
    k = s.groupby("stratum").size()
    s["stratum_pop"] = s.stratum.map(pop)
    s["weight"] = s.stratum.map(pop / k)
    s = _overlap_and_slots(s, "cont_bin", min(n_overlap, len(s)), slots, rng, "pair_id")
    cols = ["pair_id", "src_url", "dst_url", "src_outlet", "dst_outlet", "cont_bin", "cos_bin",
            "stratum", "stratum_pop", "weight", "overlap", "slot", "order"]
    return s[cols]


def story_table(db):
    return pd.read_sql_query(
        """SELECT s.story_id, COUNT(DISTINCT s.url) AS n_articles,
                  COUNT(DISTINCT a.outlet) AS n_outlets, MIN(a.published_at) AS first_published
           FROM stories s JOIN articles a ON a.url = s.url
           GROUP BY s.story_id""", db)


def sample_stories(db, n=80, n_overlap=20, slots=4, seed=DEFAULT_SEED, min_outlets=3):
    rng = np.random.default_rng(seed + 1)
    st = story_table(db)
    st = st[st.n_outlets >= min_outlets].copy()
    if st.empty:
        print("no stories with >= %d outlets" % min_outlets, file=sys.stderr)
        return pd.DataFrame(columns=["story_id", "n_articles", "n_outlets", "size_bin", "first_published",
                                     "stratum_pop", "weight", "overlap", "slot", "order"])
    edges = SIZE_BINS
    labels = [f"[{lo},{'inf' if hi >= 10 ** 9 else hi})" for lo, hi in zip(edges[:-1], edges[1:])]
    st["size_bin"] = pd.cut(st.n_articles, edges, right=False, labels=labels).astype(str)
    pop = st.groupby("size_bin").size()
    alloc = waterfill(pop.to_dict(), n)
    s = pd.concat([_rng_pick(st[st.size_bin == b], alloc[b], rng, "story_id") for b in sorted(alloc)])
    k = s.groupby("size_bin").size()
    s["stratum_pop"] = s.size_bin.map(pop)
    s["weight"] = s.size_bin.map(pop / k)
    s = _overlap_and_slots(s, "size_bin", min(n_overlap, len(s)), slots, rng, "story_id")
    return s[["story_id", "n_articles", "n_outlets", "size_bin", "first_published",
              "stratum_pop", "weight", "overlap", "slot", "order"]]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=None)
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--n-overlap", type=int, default=100)
    ap.add_argument("--n-stories", type=int, default=80)
    ap.add_argument("--n-story-overlap", type=int, default=20)
    ap.add_argument("--slots", type=int, default=4, help="number of annotators sharing the non-overlap items")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--min-outlets", type=int, default=3)
    ap.add_argument("--include-legacy", action="store_true", help="allow pairs labelled by human:legacy")
    ap.add_argument("--no-text-check", action="store_true", help="do not require article bodies")
    ap.add_argument("--outdir", default=os.path.join("data", "gold"))
    ap.add_argument("--force", action="store_true", help="overwrite existing gold files")
    ap.add_argument("--only", choices=["pairs", "stories"], default=None)
    args = ap.parse_args(argv)

    db = connect(args.db)
    os.makedirs(args.outdir, exist_ok=True)
    jobs = []
    if args.only in (None, "pairs"):
        jobs.append(("pairs_gold.csv", lambda: sample_pairs(
            db, args.n, args.n_overlap, args.slots, args.seed, args.include_legacy, not args.no_text_check)))
    if args.only in (None, "stories"):
        jobs.append(("stories_gold.csv", lambda: sample_stories(
            db, args.n_stories, args.n_story_overlap, args.slots, args.seed, args.min_outlets)))
    for name, fn in jobs:
        path = os.path.join(args.outdir, name)
        if os.path.exists(path) and not args.force:
            print(f"{path} exists; keep it (use --force to resample)", file=sys.stderr)
            continue
        df = fn()
        df.to_csv(path, index=False)
        print(f"{len(df)} rows ({int(df.overlap.sum()) if len(df) else 0} overlap) -> {path}")
        if name == "pairs_gold.csv" and len(df):
            print(pd.crosstab(df.cont_bin, df.cos_bin, margins=True).to_string())
        elif len(df):
            print(df.size_bin.value_counts().sort_index().to_string())


if __name__ == "__main__":
    main()
