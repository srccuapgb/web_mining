"""Shared SQLite access for Phase B. See docs/DATA_CONTRACT.md."""
import os
import sqlite3

DB_PATH = os.environ.get("NEWS_DB", "data/news_v2.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles(
    url TEXT PRIMARY KEY, outlet TEXT, section TEXT, title TEXT, summary TEXT,
    body TEXT, lead TEXT, tail TEXT,
    published_at TEXT, published_at_source TEXT, sitemap_lastmod TEXT,
    first_seen_at TEXT, fetched_at TEXT,
    fetch_status TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0,
    source TEXT, is_dup INTEGER DEFAULT 0, dup_of TEXT);
CREATE INDEX IF NOT EXISTS idx_art_outlet_time ON articles(outlet, published_at);
CREATE INDEX IF NOT EXISTS idx_art_status ON articles(fetch_status);

CREATE TABLE IF NOT EXISTS outlets(
    outlet_id TEXT PRIMARY KEY, name TEXT, domain TEXT, owner_group TEXT, kind TEXT);

CREATE TABLE IF NOT EXISTS credits(
    url TEXT, raw TEXT, target_id TEXT, target_kind TEXT, position TEXT, pattern TEXT);
CREATE INDEX IF NOT EXISTS idx_credits_url ON credits(url);

CREATE TABLE IF NOT EXISTS stories(story_id INTEGER, url TEXT);
CREATE INDEX IF NOT EXISTS idx_stories ON stories(story_id);

CREATE TABLE IF NOT EXISTS pairs(
    pair_id INTEGER PRIMARY KEY, src_url TEXT, dst_url TEXT, src_outlet TEXT, dst_outlet TEXT,
    delay_hours REAL, cosine REAL, jaccard REAL, cont_dst_in_src REAL, cont_src_in_dst REAL,
    shared_sents INTEGER, title_sim REAL, num_overlap REAL, quote_overlap REAL,
    credit_match INTEGER, common_credit INTEGER, p_derived REAL, story_id INTEGER,
    UNIQUE(src_url, dst_url));

CREATE TABLE IF NOT EXISTS labels(
    pair_id INTEGER, annotator TEXT, label TEXT, created_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS story_origin(
    story_id INTEGER, annotator TEXT, origin TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS llm_labels(
    pair_id INTEGER, model TEXT, label TEXT, direction_hint TEXT, evidence TEXT, raw_json TEXT);

CREATE TABLE IF NOT EXISTS edges(
    story_id INTEGER, src_node TEXT, dst_node TEXT, score REAL, edge_type TEXT,
    credited INTEGER, p_derived REAL);
"""

DERIVED = ("verbatim", "near", "rewrite")

# Columns added after the first schema version (table, column, type). connect() adds them if missing.
MIGRATIONS = [
    ("pairs", "origin", "TEXT"),            # 'v2' (make_pairs_v2) or 'legacy'
    ("labels", "common_source", "INTEGER"),
    ("labels", "src_url", "TEXT"),          # backup key in case pair_id changes
    ("labels", "dst_url", "TEXT"),
    ("story_origin", "created_at", "TEXT"),
]


def _migrate(db):
    for table, col, typ in MIGRATIONS:
        cols = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        if col not in cols:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    db.commit()


def connect(path=None):
    path = path or DB_PATH
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    db = sqlite3.connect(path, timeout=60)
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(SCHEMA)
    _migrate(db)
    return db
