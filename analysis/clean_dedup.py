"""Near-duplicate detection with MinHash LSH (datasketch, 128 permutations, 5-word shingles).

Same outlet:   Jaccard >= 0.9 (verified on exact shingle sets) and published within 7 days
               -> later copies get is_dup=1, dup_of=<earliest url of the group>.
               (Typical causes: the same story republished under two URLs/sections, AMP or
               mobile duplicates, minor re-edits.)
Cross outlet:  Jaccard >= 0.9 pairs are only REPORTED (stdout, optional CSV); they are not marked
               as duplicates because they are exactly the copy signal we study.

Texts are boilerplate-cleaned (textutils.clean_body) before shingling. Articles with fewer than
--min-shingles shingles are skipped (too short to judge). Idempotent: is_dup/dup_of are reset
for all articles before writing.

CLI:  python analysis/clean_dedup.py --db data/news_v2.db [--threshold 0.9] [--days 7] [--csv out.csv]
"""
import argparse
import csv
import os
import sys
import time
from collections import defaultdict

import numpy as np
import pandas as pd
from datasketch import LeanMinHash, MinHash, MinHashLSH

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import textutils as tu  # noqa: E402

NUM_PERM = 128


def _identity(x):
    return x


def minhash_of(hashes, num_perm=NUM_PERM):
    """LeanMinHash from an array of uint32 shingle hashes (already hashed, so hashfunc=identity)."""
    m = MinHash(num_perm=num_perm, hashfunc=_identity)
    if len(hashes):
        m.update_batch(hashes.astype(np.uint64))
    return LeanMinHash(m)


def jaccard_hashes(a, b):
    if not len(a) or not len(b):
        return 0.0
    inter = len(np.intersect1d(a, b, assume_unique=True))
    return inter / (len(a) + len(b) - inter)


def article_time(df):
    t = pd.to_datetime(df["published_at"], utc=True, errors="coerce", format="ISO8601")
    for c in ("first_seen_at", "fetched_at"):
        if c in df:
            t = t.fillna(pd.to_datetime(df[c], utc=True, errors="coerce", format="ISO8601"))
    return t


def find_duplicates(df, threshold=0.9, days=7, min_shingles=20, num_perm=NUM_PERM, verbose=True):
    """df: url, outlet, title, body, published_at[, first_seen_at, fetched_at].
    Returns (dup_map {url: dup_of}, cross_pairs [(url_a, url_b, outlet_a, outlet_b, jaccard)])."""
    t0 = time.time()
    df = df.reset_index(drop=True)
    times = article_time(df)
    hours = ((times - times.min()).dt.total_seconds() / 3600).fillna(1e9).to_numpy()
    sh = [tu.shingle_hashes(tu.words(tu.clean_body(b, ti))) for b, ti in zip(df["body"], df["title"])]
    lsh = MinHashLSH(threshold=threshold, num_perm=num_perm)
    mhs = {}
    for i, h in enumerate(sh):
        if len(h) < min_shingles:
            continue
        mhs[i] = minhash_of(h, num_perm)
        lsh.insert(i, mhs[i])
    if verbose:
        print(f"  minhash+index: {len(mhs)} docs in {time.time() - t0:.1f}s")
    outlet = df["outlet"].to_numpy()
    parent = {}

    def find(x):
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    cross = []
    seen = set()
    for i, m in mhs.items():
        for j in lsh.query(m):
            if j <= i or (i, j) in seen:
                continue
            seen.add((i, j))
            jac = jaccard_hashes(sh[i], sh[j])
            if jac < threshold:
                continue
            if outlet[i] == outlet[j]:
                if abs(hours[i] - hours[j]) <= days * 24:
                    ri, rj = find(i), find(j)
                    if ri != rj:
                        parent[rj] = ri
            else:
                cross.append((i, j, jac))
    groups = defaultdict(list)
    for i in list(parent):
        groups[find(i)].append(i)
    dup_map = {}
    for root, members in groups.items():
        members = sorted(set(members) | {root}, key=lambda k: (hours[k], df.url[k]))
        keep = members[0]
        for k in members[1:]:
            dup_map[df.url[k]] = df.url[keep]
    cross_pairs = []
    for i, j, jac in cross:
        a, b = (i, j) if (hours[i], df.url[i]) <= (hours[j], df.url[j]) else (j, i)
        cross_pairs.append((df.url[a], df.url[b], outlet[a], outlet[b], round(jac, 4)))
    if verbose:
        print(f"  verified: {len(dup_map)} same-outlet duplicates, {len(cross_pairs)} cross-outlet "
              f"near-identical pairs ({time.time() - t0:.1f}s)")
    return dup_map, cross_pairs


def run_db(db_path, threshold=0.9, days=7, min_shingles=20, csv_path=None):
    from db import connect
    db = connect(db_path)
    t0 = time.time()
    df = pd.read_sql("SELECT url, outlet, title, body, published_at, first_seen_at, fetched_at "
                     "FROM articles WHERE fetch_status='ok' AND body IS NOT NULL", db)
    print(f"articles: {len(df)}")
    dup_map, cross = find_duplicates(df, threshold, days, min_shingles)
    db.execute("UPDATE articles SET is_dup=0, dup_of=NULL")
    db.executemany("UPDATE articles SET is_dup=1, dup_of=? WHERE url=?", [(v, k) for k, v in dup_map.items()])
    db.commit()
    by_outlet = defaultdict(int)
    out_of = dict(zip(df.url, df.outlet))
    for k in dup_map:
        by_outlet[out_of[k]] += 1
    print("same-outlet duplicates by outlet:", dict(by_outlet))
    pair_counts = defaultdict(int)
    for a, b, oa, ob, _ in cross:
        pair_counts[(oa, ob)] += 1
    print("cross-outlet near-identical pairs (earlier -> later):",
          {f"{a}->{b}": c for (a, b), c in sorted(pair_counts.items(), key=lambda x: -x[1])})
    if csv_path:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["src_url", "dst_url", "src_outlet", "dst_outlet", "jaccard"])
            w.writerows(cross)
        print("wrote", csv_path)
    print(f"done in {time.time() - t0:.1f}s")
    return dup_map, cross


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db")
    ap.add_argument("--threshold", type=float, default=0.9)
    ap.add_argument("--days", type=float, default=7)
    ap.add_argument("--min-shingles", type=int, default=20)
    ap.add_argument("--csv", help="write cross-outlet near-identical pairs here")
    a = ap.parse_args()
    from db import DB_PATH
    run_db(a.db or DB_PATH, a.threshold, a.days, a.min_shingles, a.csv)


if __name__ == "__main__":
    main()
