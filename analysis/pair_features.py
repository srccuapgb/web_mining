"""Pair features for a candidate (src=a, dst=b) article pair. a is the EARLIER article.

    from pair_features import profile, features
    pa, pb = profile(a_dict), profile(b_dict)              # cacheable per article
    f = features(pa, pb, va=X[i], vb=X[j])                 # X: L2-normalized TF-IDF rows (corpus level)

features() also accepts raw article dicts (url, outlet, title, body, published_at[, credits]).

Returned keys (match the `pairs` table):
  cosine           TF-IDF cosine (va.vb). If no vectors are given, falls back to a word uni+bigram
                   TF cosine of the two texts (no IDF; only for ad-hoc use).
  jaccard          |sh(a) & sh(b)| / |sh(a) | sh(b)| on 5-word shingles of cleaned bodies
  cont_dst_in_src  |sh(b) & sh(a)| / |sh(b)|  (share of the later text found in the earlier one)
  cont_src_in_dst  |sh(a) & sh(b)| / |sh(a)|
  shared_sents     number of identical normalized sentences with >= 8 words
  title_sim        cosine of char 3-5-gram counts of the lowercased titles
  num_overlap      Jaccard of normalized number sets (integers < 10 ignored); None if both empty
  quote_overlap    share of b's quoted spans (>= 5 words) found in a (>= 80% of the quote's
                   5-shingles present in a); None if b has no quotes
  credit_match     1 if b credits a's outlet (text credit, not photo)
  common_credit    1 if a and b credit the same external source (text credits)
  delay_hours      t(b) - t(a) in hours
"""
import math
import os
import re
import sys
from collections import Counter
from functools import lru_cache

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import textutils as tu  # noqa: E402

TEXT_KINDS = ("outlet", "external", "unknown")


def _parse_time(t):
    if t is None or (isinstance(t, float) and math.isnan(t)):
        return None
    try:
        ts = pd.Timestamp(t)
    except (ValueError, TypeError):
        return None
    if pd.isna(ts):
        return None
    return ts.tz_convert("UTC") if ts.tzinfo else ts.tz_localize("UTC")


def _keep_number(n):
    """Drop tiny integers (1..9): they match by chance in almost every pair."""
    return not re.fullmatch(r"\d", n)


def title_grams(title):
    t = " " + re.sub(r"\s+", " ", tu.normalize(title or "").lower()) + " "
    c = Counter()
    for n in (3, 4, 5):
        for i in range(len(t) - n + 1):
            c[t[i:i + n]] += 1
    return c


@lru_cache(maxsize=20000)
def _title_grams_cached(title):
    return title_grams(title)


def _counter_cos(a, b):
    if not a or not b:
        return 0.0
    if len(a) > len(b):
        a, b = b, a
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    return dot / (na * nb) if na and nb else 0.0


def profile(art, credits=None):
    """Precompute everything a pair feature needs from one article. Memory: a few KB/article (numpy arrays)."""
    if art.get("_profile"):
        return art
    body = art["_clean"] if art.get("_clean") is not None else tu.clean_body(art.get("body") or "",
                                                                              art.get("title"))
    toks = tu.words(body, normalized=True)          # clean_body output is already normalized
    qs = []
    for q in tu.quotes(body):
        qh = tu.shingle_hashes(tu.words(q, normalized=True))
        if len(qh):
            qs.append(qh)
    cr = credits if credits is not None else art.get("credits") or []
    cr = [(c["target_id"], c["target_kind"]) if isinstance(c, dict) else tuple(c) for c in cr]
    return {
        "_profile": True,
        "url": art.get("url"),
        "outlet": art.get("outlet"),
        "title": art.get("title") or "",
        "t": _parse_time(art.get("published_at")),
        "sh": tu.shingle_hashes(toks),
        "sents": np.array(sorted(tu.long_sentence_hashes(body)), dtype=np.uint32),
        "nums": {n for n in tu.numbers(body) if _keep_number(n)},
        "quotes": qs,
        "credits": cr,
    }


def cosine_from_vectors(va, vb):
    """Cosine of two L2-normalized sparse (1 x V) rows or dense vectors."""
    if va is None or vb is None:
        return None
    if hasattr(va, "multiply"):
        return float(va.multiply(vb).sum())
    return float(np.dot(np.ravel(va), np.ravel(vb)))


def _tf_cosine(pa, pb, a_raw, b_raw):
    def bag(x):
        w = tu.words(tu.clean_body(x.get("body") or "", x.get("title")))
        c = Counter(w)
        c.update(" ".join(w[i:i + 2]) for i in range(len(w) - 1))
        return c
    return _counter_cos(bag(a_raw), bag(b_raw))


def overlap_stats(sa, sb):
    """(intersection, jaccard, cont_b_in_a, cont_a_in_b) for two sorted unique uint32 arrays."""
    if not len(sa) or not len(sb):
        return 0, 0.0, 0.0, 0.0
    inter = len(np.intersect1d(sa, sb, assume_unique=True))
    return inter, inter / (len(sa) + len(sb) - inter), inter / len(sb), inter / len(sa)


def features(a, b, va=None, vb=None, credits_a=None, credits_b=None):
    """a = earlier (src), b = later (dst). a, b: profiles or raw article dicts."""
    a_raw, b_raw = a, b
    pa = profile(a, credits_a) if not a.get("_profile") else a
    pb = profile(b, credits_b) if not b.get("_profile") else b
    inter, jac, c_ba, c_ab = overlap_stats(pa["sh"], pb["sh"])
    cos = cosine_from_vectors(va, vb)
    if cos is None:
        cos = _tf_cosine(pa, pb, a_raw, b_raw) if not a.get("_profile") else None
    nu = pa["nums"] | pb["nums"]
    num_ov = len(pa["nums"] & pb["nums"]) / len(nu) if nu else None
    if pb["quotes"]:
        found = 0
        for q in pb["quotes"]:
            hit = len(np.intersect1d(q, pa["sh"], assume_unique=True)) if len(pa["sh"]) else 0
            found += hit / len(q) >= 0.8
        q_ov = found / len(pb["quotes"])
    else:
        q_ov = None
    text_a = {(t, k) for t, k in pa["credits"] if k in TEXT_KINDS}
    text_b = {(t, k) for t, k in pb["credits"] if k in TEXT_KINDS}
    credit_match = int(any(t == pa["outlet"] and k == "outlet" for t, k in text_b))
    ext_a = {t for t, k in text_a if k == "external" and t}
    ext_b = {t for t, k in text_b if k == "external" and t}
    common = int(bool(ext_a & ext_b))
    delay = None
    if pa["t"] is not None and pb["t"] is not None:
        delay = (pb["t"] - pa["t"]).total_seconds() / 3600
    return {
        "cosine": None if cos is None else round(cos, 4),
        "jaccard": round(jac, 4),
        "cont_dst_in_src": round(c_ba, 4),
        "cont_src_in_dst": round(c_ab, 4),
        "shared_sents": int(len(np.intersect1d(pa["sents"], pb["sents"], assume_unique=True))),
        "title_sim": round(_counter_cos(_title_grams_cached(pa["title"]), _title_grams_cached(pb["title"])), 4),
        "num_overlap": None if num_ov is None else round(num_ov, 4),
        "quote_overlap": None if q_ov is None else round(q_ov, 4),
        "credit_match": credit_match,
        "common_credit": common,
        "delay_hours": None if delay is None else round(delay, 3),
    }
