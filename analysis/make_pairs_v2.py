"""Candidate pairs + features + stories over the whole database (Phase B).

Input : articles with fetch_status='ok', is_dup=0, published_at NOT NULL, body NOT NULL;
        credits table (run extract_credits.py first; credit features are 0 otherwise).
Output: `pairs` (src = earlier article) with all features of pair_features.py;
        `stories` (connected components with >= 2 outlets) and pairs.story_id.

Candidates = different outlets, |dt| <= --max-hours, and
   (a) TF-IDF cosine >= --min-cos (hashed uni+bigram TF-IDF, sublinear tf, df in [2, 0.5 N];
       time-sorted chunked sparse matmul, each chunk only against the +72 h window), OR
   (b) MinHash LSH (datasketch, 128 perms, 5-shingles) at Jaccard threshold --lsh-threshold,
       verified on exact shingle sets: kept if max containment >= --lsh-min-cont
       or Jaccard >= --lsh-threshold / 2.  (b) adds copies that share long passages but
       have low cosine, e.g. a short article contained in a long one.
Stories: connected components of the graph whose edges are pairs with
   cosine >= --tau-story OR max(cont_dst_in_src, cont_src_in_dst) >= --cont-story.
   Digest/round-up articles ("Tin tức thế giới 9-12", "Bản tin", "Nóng 24h", ...) are not used as
   story edges (they would chain unrelated stories). Components larger than --max-story are split
   by raising both thresholds by 0.05 inside them until they fit (or tau reaches 0.95).
   story_id = smallest pair_id among the component's edges (stable across re-runs as long as
   the pair is kept).
Idempotent / stable pair_id (docs/DATA_CONTRACT.md, "Stability rule"): pairs are UPSERTed on
(src_url, dst_url) with origin='v2' (an existing origin such as 'legacy' is kept); `pairs` is never
dropped. v2 pairs of earlier runs that are no longer candidates are kept (reported) unless
--prune-stale (then only unlabelled ones are deleted). Rows with NULL features (legacy imports)
get their features computed when both articles exist. `stories` is rewritten (DELETE + INSERT)
and pairs.story_id is updated in place.

CLI: python analysis/make_pairs_v2.py --db data/news_v2.db [--min-cos 0.35] [--lsh-threshold 0.1]
          [--tau-story 0.45] [--cont-story 0.15] [--max-hours 72]
"""
import argparse
import os
import re
import sys
import time
from collections import defaultdict

import numpy as np
import pandas as pd
import scipy.sparse as sp
from datasketch import MinHashLSH
from scipy.sparse.csgraph import connected_components
from sklearn.feature_extraction.text import HashingVectorizer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pair_features as pf  # noqa: E402
import textutils as tu  # noqa: E402
from clean_dedup import NUM_PERM, minhash_of  # noqa: E402

DIGEST_TITLE = re.compile(
    r"^(?:tin tức|tin nóng|bản tin|điểm tin|nóng 24h|tin sáng|tin tối|tin trưa|thời sự quốc tế|"
    r"tin thế giới|tin tức thế giới|tin tức sáng|tin tức tối|tin tức trong ngày|tin vắn|"
    r"thời sự (?:sáng|trưa|tối)|tin chính|chuyển động 24h|tin quốc tế|tin thể thao|"
    r"toàn cảnh|cập nhật)\b", re.IGNORECASE)

PAIR_COLS = ["src_url", "dst_url", "src_outlet", "dst_outlet", "delay_hours", "cosine", "jaccard",
             "cont_dst_in_src", "cont_src_in_dst", "shared_sents", "title_sim", "num_overlap",
             "quote_overlap", "credit_match", "common_credit"]


def log(*a):
    print(*a, flush=True)


# --------------------------------------------------------------------------- loading
def load_articles(db):
    df = pd.read_sql(
        "SELECT url, outlet, title, body, published_at FROM articles "
        "WHERE fetch_status='ok' AND COALESCE(is_dup,0)=0 AND published_at IS NOT NULL "
        "AND published_at != '' AND body IS NOT NULL", db)
    df["t"] = pd.to_datetime(df["published_at"], utc=True, errors="coerce", format="ISO8601")
    df = df[df["t"].notna()].sort_values(["t", "url"]).reset_index(drop=True)
    return df


def load_credits(db):
    cr = defaultdict(list)
    for url, tid, kind in db.execute("SELECT url, target_id, target_kind FROM credits"):
        cr[url].append((tid, kind))
    return cr


# --------------------------------------------------------------------------- TF-IDF
def tfidf_fit(texts, n_features=2 ** 21, max_df=0.5, min_df=2):
    """Hashed uni+bigram TF-IDF (sublinear tf, smooth idf, L2 rows). Memory-light for 60k docs.
    Returns (X, transform) where transform(list_of_texts) maps new texts into the same space."""
    hv = HashingVectorizer(n_features=n_features, ngram_range=(1, 2), alternate_sign=False, norm=None,
                           token_pattern=r"(?u)\b\w+\b", lowercase=True, dtype=np.float32)
    C = hv.transform(texts).tocsr()
    n = C.shape[0]
    df = np.bincount(C.indices, minlength=C.shape[1])
    keep = np.where((df >= min_df) & (df <= max(max_df * n, min_df)))[0]
    idf = sp.diags((np.log((1 + n) / (1 + df[keep])) + 1).astype(np.float32))

    def weigh(M):
        M = M[:, keep].tocsr()
        M.data = 1 + np.log(M.data)
        M = M @ idf
        norms = np.sqrt(np.asarray(M.multiply(M).sum(1)).ravel())
        norms[norms == 0] = 1
        return (sp.diags(1 / norms) @ M).tocsr().astype(np.float32)

    return weigh(C), lambda new_texts: weigh(hv.transform(new_texts).tocsr())


def cosine_candidates(X, hours, outlet, min_cos, max_hours, chunk=1000):
    """Pairs (i<j) with cosine >= min_cos, different outlet, t_j - t_i <= max_hours.
    Rows are time-sorted so each chunk is multiplied only with its forward time window."""
    n = X.shape[0]
    out = {}
    for s in range(0, n, chunk):
        e = min(n, s + chunk)
        hi = int(np.searchsorted(hours, hours[e - 1] + max_hours, side="right"))
        S = (X[s:e] @ X[s:hi].T).toarray()
        rows, cols = np.nonzero(S >= min_cos)
        for r, c in zip(rows, cols):
            i, j = s + r, s + c
            if j <= i or outlet[i] == outlet[j] or hours[j] - hours[i] > max_hours:
                continue
            out[(i, j)] = float(S[r, c])
    return out


def lsh_candidates(profiles, hours, outlet, threshold, max_hours, min_shingles=10):
    lsh = MinHashLSH(threshold=threshold, num_perm=NUM_PERM)
    mh = {}
    for i, p in enumerate(profiles):
        if len(p["sh"]) >= min_shingles:
            mh[i] = minhash_of(p["sh"])
            lsh.insert(i, mh[i])
    raw = set()
    for i, m in mh.items():
        for j in lsh.query(m):
            if j == i or outlet[i] == outlet[j] or abs(hours[j] - hours[i]) > max_hours:
                continue
            raw.add((min(i, j), max(i, j)))
    return raw, len(lsh.hashtables), lsh.b, lsh.r


# --------------------------------------------------------------------------- stories
def build_stories(pairs, tau, cont, max_story, digest):
    """pairs: DataFrame with pair_id, src_url, dst_url, cosine, cont_*. Returns {url: story_id}."""
    urls = pd.unique(pd.concat([pairs.src_url, pairs.dst_url]))
    idx = {u: k for k, u in enumerate(urls)}
    p = pairs.assign(cmax=np.maximum(pairs.cont_dst_in_src, pairs.cont_src_in_dst),
                     a=pairs.src_url.map(idx), b=pairs.dst_url.map(idx))
    p = p[~(p.src_url.isin(digest) | p.dst_url.isin(digest))]

    def components(sub, t, c, nodes):
        e = sub[(sub.cosine >= t) | (sub.cmax >= c)]
        if e.empty:
            return []
        loc = {u: k for k, u in enumerate(nodes)}
        a = e.a.map(loc).to_numpy()
        b = e.b.map(loc).to_numpy()
        g = sp.coo_matrix((np.ones(len(a)), (a, b)), shape=(len(nodes), len(nodes)))
        _, lab = connected_components(g, directed=False)
        comps = defaultdict(set)
        for x, y in zip(a, b):
            comps[lab[x]].update((nodes[x], nodes[y]))
        out = []
        for members in comps.values():
            members = sorted(members)
            inner = e[e.a.isin(members) & e.b.isin(members)]
            if len(members) > max_story and t < 0.95:
                out.extend(components(inner, t + 0.05, c + 0.05, members))
            else:
                out.append((members, int(inner.pair_id.min())))
        return out

    comps = components(p, tau, cont, list(range(len(urls))))
    url_story = {}
    for members, sid in comps:
        for k in members:
            url_story[urls[k]] = sid
    return url_story, comps


def fill_missing_features(db, df, profiles, X, to_vec, credits):
    """Compute features for rows of `pairs` whose cosine or jaccard is NULL (legacy imports).
    Orientation of the stored row is kept (a = src_url, b = dst_url). Articles not in the working
    set (e.g. is_dup=1 or no published_at) are loaded from `articles` if they have a body."""
    todo = db.execute("SELECT pair_id, src_url, dst_url FROM pairs WHERE cosine IS NULL OR jaccard IS NULL").fetchall()
    if not todo:
        return 0
    pos = {u: k for k, u in enumerate(df.url)}
    extra = {}
    need = {u for _, s_, d_ in todo for u in (s_, d_) if u not in pos}
    for u in need:
        r = db.execute("SELECT url, outlet, title, body, published_at FROM articles WHERE url=? "
                       "AND body IS NOT NULL", (u,)).fetchone()
        if r:
            art = dict(zip(["url", "outlet", "title", "body", "published_at"], r))
            c = tu.clean_body(art["body"], art["title"])
            art["_clean"] = c
            extra[u] = (pf.profile(art, credits.get(u, [])), to_vec([(art["title"] or "") + ". " + c])[0])

    def get(u):
        if u in pos:
            return profiles[pos[u]], X[pos[u]]
        return extra.get(u, (None, None))

    upd = []
    for pid, s_, d_ in todo:
        (pa, va), (pb, vb) = get(s_), get(d_)
        if pa is None or pb is None:
            continue
        f = pf.features(pa, pb, va=va, vb=vb)
        upd.append((pa["outlet"], pb["outlet"]) + tuple(f[c] for c in PAIR_COLS[4:]) + (pid,))
    db.executemany("UPDATE pairs SET src_outlet=COALESCE(src_outlet, ?), dst_outlet=COALESCE(dst_outlet, ?), "
                   + ", ".join(f"{c}=?" for c in PAIR_COLS[4:]) + " WHERE pair_id=?", upd)
    db.commit()
    return len(upd)


# --------------------------------------------------------------------------- main
def run(db_path, min_cos=0.35, lsh_threshold=0.1, lsh_min_cont=0.1, max_hours=72.0, tau_story=0.45,
        cont_story=0.15, max_story=50, chunk=1000, prune_stale=False):
    from db import connect
    T = {}
    t0 = time.time()
    db = connect(db_path)
    df = load_articles(db)
    credits = load_credits(db)
    n = len(df)
    log(f"articles used: {n} | by outlet: {df.outlet.value_counts().to_dict()}")
    if df.outlet.nunique() < 2:
        raise SystemExit("need >= 2 outlets")
    T["load"] = time.time() - t0

    t1 = time.time()
    clean = [tu.clean_body(b, ti) for b, ti in zip(df.body, df.title)]
    df = df.drop(columns=["body"])               # free memory: only the cleaned text is used below
    profiles = [pf.profile({"url": u, "outlet": o, "title": ti, "published_at": pa, "_clean": c},
                           credits=credits.get(u, []))
                for u, o, ti, pa, c in zip(df.url, df.outlet, df.title, df.published_at, clean)]
    T["profiles"] = time.time() - t1

    t1 = time.time()
    X, to_vec = tfidf_fit([(ti or "") + ". " + c for ti, c in zip(df.title, clean)])
    hours = ((df.t - df.t.min()).dt.total_seconds() / 3600).to_numpy()
    outlet = df.outlet.to_numpy()
    cos = cosine_candidates(X, hours, outlet, min_cos, max_hours, chunk)
    T["tfidf+cosine"] = time.time() - t1
    log(f"cosine candidates (>= {min_cos}): {len(cos)}  [{T['tfidf+cosine']:.1f}s]")

    t1 = time.time()
    raw, _, b, r = lsh_candidates(profiles, hours, outlet, lsh_threshold, max_hours)
    lsh_keep = set()
    for i, j in raw:
        inter, jac, c_ji, c_ij = pf.overlap_stats(profiles[i]["sh"], profiles[j]["sh"])
        if max(c_ji, c_ij) >= lsh_min_cont or jac >= lsh_threshold / 2:
            lsh_keep.add((i, j))
    T["lsh"] = time.time() - t1
    only_lsh = lsh_keep - set(cos)
    log(f"LSH (b={b}, r={r}) raw candidates: {len(raw)}, verified: {len(lsh_keep)}, "
        f"new (not in cosine set): {len(only_lsh)}  [{T['lsh']:.1f}s]")

    t1 = time.time()
    rows = []
    for (i, j) in sorted(set(cos) | lsh_keep):
        f = pf.features(profiles[i], profiles[j], va=X[i], vb=X[j])
        rows.append((df.url[i], df.url[j], outlet[i], outlet[j], f["delay_hours"], f["cosine"], f["jaccard"],
                     f["cont_dst_in_src"], f["cont_src_in_dst"], f["shared_sents"], f["title_sim"],
                     f["num_overlap"], f["quote_overlap"], f["credit_match"], f["common_credit"]))
    T["features"] = time.time() - t1
    log(f"pairs: {len(rows)}  [features {T['features']:.1f}s]")

    t1 = time.time()
    db.execute("CREATE TEMP TABLE IF NOT EXISTS _cur(src_url TEXT, dst_url TEXT)")
    db.execute("DELETE FROM _cur")
    db.executemany("INSERT INTO _cur VALUES (?,?)", [(r_[0], r_[1]) for r_ in rows])
    # UPSERT: pair_id is stable (labels / llm_labels / gold CSVs reference it). Never drop `pairs`.
    # origin: 'v2' for new rows; an existing origin (e.g. 'legacy') is kept.
    sets = ", ".join(f"{c}=excluded.{c}" for c in PAIR_COLS[2:])
    db.executemany(
        f"INSERT INTO pairs({', '.join(PAIR_COLS)}, origin) VALUES ({', '.join('?' * len(PAIR_COLS))}, 'v2') "
        f"ON CONFLICT(src_url, dst_url) DO UPDATE SET {sets}, origin=COALESCE(pairs.origin, 'v2')", rows)
    stale_q = ("FROM pairs WHERE COALESCE(origin,'v2')='v2' AND NOT EXISTS (SELECT 1 FROM _cur c "
               "WHERE c.src_url=pairs.src_url AND c.dst_url=pairs.dst_url)")
    stale = db.execute("SELECT COUNT(*) " + stale_q).fetchone()[0]
    if stale and prune_stale:
        db.execute("DELETE " + stale_q + " AND pair_id NOT IN (SELECT pair_id FROM labels WHERE pair_id "
                   "IS NOT NULL) AND pair_id NOT IN (SELECT pair_id FROM llm_labels WHERE pair_id IS NOT NULL)")
    db.commit()
    if stale:
        log(f"v2 pairs from earlier runs that are no longer candidates: {stale} "
            f"({'pruned if unlabelled' if prune_stale else 'kept; use --prune-stale to delete unlabelled ones'})")

    # Pairs with NULL features (legacy rows from import_legacy_labels.py): compute them in place.
    n_fill = fill_missing_features(db, df, profiles, X, to_vec, credits)
    if n_fill:
        log(f"filled features of {n_fill} pre-existing pairs with NULL features (e.g. origin='legacy')")

    # stories use every pair (current candidates + kept/legacy ones) whose two articles are in use
    pairs = pd.read_sql("SELECT pair_id, src_url, dst_url, cosine, cont_dst_in_src, cont_src_in_dst "
                        "FROM pairs WHERE cosine IS NOT NULL", db)
    used = set(df.url)
    pairs = pairs[pairs.src_url.isin(used) & pairs.dst_url.isin(used)]
    digest = set(df.url[df.title.fillna("").str.match(DIGEST_TITLE)])
    url_story, comps = build_stories(pairs, tau_story, cont_story, max_story, digest) if len(pairs) else ({}, [])
    db.execute("DELETE FROM stories")
    db.executemany("INSERT INTO stories(story_id, url) VALUES (?,?)", [(s, u) for u, s in url_story.items()])
    db.execute("UPDATE pairs SET story_id=NULL WHERE story_id IS NOT NULL")
    db.executemany("UPDATE pairs SET story_id=? WHERE pair_id=?",
                   [(url_story[s], int(pid)) for pid, s, d in zip(pairs.pair_id, pairs.src_url, pairs.dst_url)
                    if s in url_story and url_story[s] == url_story.get(d)])
    db.commit()
    T["write+stories"] = time.time() - t1
    sizes = sorted((len(m) for m, _ in comps), reverse=True)
    log(f"stories: {len(comps)} | articles in stories: {sum(sizes)} | largest: {sizes[:5]} | "
        f"digest articles excluded from story edges: {len(digest)}")
    T["total"] = time.time() - t0
    log("timing (s): " + ", ".join(f"{k}={v:.1f}" for k, v in T.items()))
    return T


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db")
    ap.add_argument("--min-cos", type=float, default=0.35)
    ap.add_argument("--lsh-threshold", type=float, default=0.1)
    ap.add_argument("--lsh-min-cont", type=float, default=0.1)
    ap.add_argument("--max-hours", type=float, default=72)
    ap.add_argument("--tau-story", type=float, default=0.45)
    ap.add_argument("--cont-story", type=float, default=0.15)
    ap.add_argument("--max-story", type=int, default=50)
    ap.add_argument("--chunk", type=int, default=1000)
    ap.add_argument("--prune-stale", action="store_true",
                    help="delete v2 pairs of earlier runs that are no longer candidates and have no labels "
                         "(off by default: gold CSVs may reference their pair_id)")
    a = ap.parse_args()
    from db import DB_PATH
    run(a.db or DB_PATH, a.min_cos, a.lsh_threshold, a.lsh_min_cont, a.max_hours, a.tau_story,
        a.cont_story, a.max_story, a.chunk, a.prune_stale)


if __name__ == "__main__":
    main()
