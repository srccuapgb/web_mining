"""Import an old RSS-crawler database (crawler.py, data/news.db) into data/news_v2.db.

Old schema: articles(url, outlet, feed, title, summary, published_at, first_seen_at, body,
fetched_at, fetch_status, attempts). Rows are written with source='legacy' and the RSS publish
time goes in with published_at_source='rss'.

Merge rules for a URL that already exists in the new DB:
  * row already has a meta publish time -> nothing is overwritten, except that first_seen_at is
    lowered to the legacy first_seen_at when that is earlier (it is a real observation time);
  * otherwise -> empty fields (title, summary, body, lead, tail, published_at) are filled from the
    legacy row; fetch_status becomes 'ok' only if it was 'error'/'empty' and the legacy body is ok.
    'pending' rows stay pending, so `backfill_sitemap.py fetch` still gets the meta publish time.

Usage:
    python analysis/import_legacy.py OLD_DB [--db data/news_v2.db] [--refetch]
--refetch marks newly imported legacy rows as 'pending' so the backfill fetcher re-downloads them
(to obtain meta publish times and the period filter); without it their legacy status is kept.
"""
import argparse
import os
import re
import sqlite3
import sys
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db as dbmod  # noqa: E402
from backfill_sitemap import (DEFAULT_CONFIG, load_config, normalize_url, parse_pub_time,  # noqa: E402
                              split_lead_tail, sync_outlets)


def _strip_tags(s):
    if not s:
        return s
    import html
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", html.unescape(s)).strip()
    return s or None


def _outlet_for(url, outlet, domain_map):
    if outlet in domain_map.values():
        return outlet
    host = urlsplit(url).netloc.lower()
    for dom, oid in domain_map.items():
        if host == dom or host.endswith("." + dom) or dom.endswith("." + host):
            return oid
    return outlet


def _min_time(a, b):
    vals = [v for v in (a, b) if v]
    return min(vals) if vals else None


def import_legacy(old_path, new_db, cfg, refetch=False):
    old = sqlite3.connect(f"file:{old_path}?mode=ro", uri=True)
    old.row_factory = sqlite3.Row
    domain_map = {o["domain"].lower().removeprefix("www."): o["id"]
                  for o in cfg["outlets"] if o.get("kind") == "outlet"}
    sync_outlets(new_db, cfg)
    stats = dict(read=0, inserted=0, merged_meta=0, merged_other=0, skipped_media=0)
    from backfill_sitemap import is_media_url
    for r in old.execute("SELECT * FROM articles"):
        stats["read"] += 1
        url = normalize_url(r["url"])
        if is_media_url(url, cfg["_skip_re"]):
            stats["skipped_media"] += 1
            continue
        outlet = _outlet_for(url, r["outlet"], domain_map)
        pub = parse_pub_time(r["published_at"]) if r["published_at"] else None
        first_seen = parse_pub_time(r["first_seen_at"]) if r["first_seen_at"] else None
        body = r["body"]
        if body:
            body = "\n".join(p.strip() for p in body.split("\n") if p.strip()) or None
        lead, tail = split_lead_tail(body)
        status = r["fetch_status"] or "pending"
        if status == "ok" and (not body or len(body) < 200):
            status = "empty"
        title, summary = _strip_tags(r["title"]), _strip_tags(r["summary"])

        ex = new_db.execute("SELECT published_at_source, fetch_status, first_seen_at FROM articles WHERE url=?",
                            (url,)).fetchone()
        if ex is None:
            new_db.execute(
                "INSERT INTO articles(url,outlet,title,summary,body,lead,tail,published_at,published_at_source,"
                "first_seen_at,fetched_at,fetch_status,attempts,source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?, 'legacy')",
                (url, outlet, title, summary, body, lead, tail, pub, "rss" if pub else None, first_seen,
                 r["fetched_at"], "pending" if refetch else status, 0 if refetch else (r["attempts"] or 0)))
            stats["inserted"] += 1
            continue
        ex_src, ex_status, ex_seen = ex
        new_seen = _min_time(ex_seen, first_seen)
        if ex_src == "meta":
            new_db.execute("UPDATE articles SET first_seen_at=? WHERE url=?", (new_seen, url))
            stats["merged_meta"] += 1
            continue
        new_status = ex_status
        if ex_status in ("error", "empty") and status == "ok":
            new_status = "ok"
        new_db.execute(
            "UPDATE articles SET title=COALESCE(title,?), summary=COALESCE(summary,?), "
            "body=COALESCE(body,?), lead=COALESCE(lead,?), tail=COALESCE(tail,?), "
            "published_at_source=CASE WHEN published_at IS NULL AND ? IS NOT NULL THEN 'rss' "
            "  ELSE published_at_source END, "
            "published_at=COALESCE(published_at,?), first_seen_at=?, fetch_status=? WHERE url=?",
            (title, summary, body, lead, tail, pub, pub, new_seen, new_status, url))
        stats["merged_other"] += 1
    new_db.commit()
    old.close()
    return stats


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old_db")
    ap.add_argument("--db", default=dbmod.DB_PATH)
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--refetch", action="store_true")
    a = ap.parse_args(argv)
    if not os.path.exists(a.old_db):
        raise SystemExit(f"old DB not found: {a.old_db}")
    cfg = load_config(a.config)
    db = dbmod.connect(a.db)
    st = import_legacy(a.old_db, db, cfg, refetch=a.refetch)
    db.close()
    print(st)


if __name__ == "__main__":
    main()
