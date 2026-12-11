"""Small labelling databases for the blind human gold set, and merging the labels back.

The main database (~400 MB, article texts) stays on one machine. Each annotator gets a small SQLite file
with only the articles of the gold sample, labels it with app/label_app.py, and sends the file back.

    # 1. build the package from data/gold/{pairs_gold,stories_gold}.csv (analysis/sample_gold.py)
    python analysis/label_package.py make   --db data/news_v2.db --gold-dir data/gold --out data/gold/label_package.db
    # 2. each annotator:  NEWS_DB=label_package.db GOLD_DIR=<folder with the two CSVs> streamlit run app/label_app.py
    # 3. merge the returned files into the main database (human:* labels only; safe to repeat)
    python analysis/label_package.py import --db data/news_v2.db data/gold/returned/*.db [--dry-run]

`make` also adds the membership of the gold stories to the story snapshot used by remap_story_labels.py
(D11), so their labels keep following the stories when make_pairs_v2.py is re-run.
`import` maps pairs by (src_url, dst_url) and stories by article overlap with the package's own story
membership (Jaccard >= 0.5), so it works even if the main database was re-run after the package was made.
The package contains article texts: share it only inside the team, never publish it.
"""
import argparse
import os
import sqlite3
import sys

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db as dbm  # noqa: E402
from remap_story_labels import match_stories  # noqa: E402

DEFAULT_SNAPSHOT = os.path.join("data", "gold_agent", "stories_snapshot.csv")


def _ids(path, col):
    df = pd.read_csv(path)
    return [int(x) for x in df[col].dropna().unique()]


def make_package(master, gold_dir, out, snapshot=DEFAULT_SNAPSHOT, force=False):
    if os.path.exists(out):
        if not force:
            raise SystemExit(f"{out} exists (annotators may be using it); use --force to rebuild")
        for ext in ("", "-wal", "-shm"):
            if os.path.exists(out + ext):
                os.remove(out + ext)
    pair_ids = _ids(os.path.join(gold_dir, "pairs_gold.csv"), "pair_id")
    story_ids = _ids(os.path.join(gold_dir, "stories_gold.csv"), "story_id")

    pkg = dbm.connect(out)
    pkg.execute("ATTACH DATABASE ? AS m", (master,))
    pkg.execute("CREATE TEMP TABLE want_pairs(pair_id INTEGER PRIMARY KEY)")
    pkg.execute("CREATE TEMP TABLE want_stories(story_id INTEGER PRIMARY KEY)")
    pkg.executemany("INSERT INTO want_pairs VALUES (?)", [(i,) for i in pair_ids])
    pkg.executemany("INSERT INTO want_stories VALUES (?)", [(i,) for i in story_ids])

    pkg.execute("INSERT INTO pairs SELECT p.* FROM m.pairs p JOIN want_pairs w USING(pair_id)")
    pkg.execute("INSERT INTO stories SELECT s.* FROM m.stories s JOIN want_stories w USING(story_id)")
    pkg.execute("""CREATE TEMP TABLE want_urls AS
                   SELECT src_url AS url FROM pairs UNION SELECT dst_url FROM pairs UNION SELECT url FROM stories""")
    pkg.execute("INSERT INTO articles SELECT a.* FROM m.articles a WHERE a.url IN (SELECT url FROM want_urls)")
    pkg.execute("INSERT INTO credits SELECT c.* FROM m.credits c WHERE c.url IN (SELECT url FROM want_urls)")
    pkg.execute("INSERT INTO outlets SELECT * FROM m.outlets")
    pkg.commit()
    n = {t: pkg.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("pairs", "stories", "articles", "credits")}
    missing_p = len(pair_ids) - n["pairs"]
    missing_s = len(story_ids) - pkg.execute("SELECT COUNT(DISTINCT story_id) FROM stories").fetchone()[0]
    members = pd.read_sql("SELECT story_id, url FROM stories", pkg)
    pkg.execute("DETACH DATABASE m")
    pkg.execute("PRAGMA journal_mode=DELETE")       # one self-contained file to send around
    pkg.execute("VACUUM")
    pkg.close()

    if snapshot:
        if os.path.exists(snapshot):
            snap = pd.read_csv(snapshot)
            snap = pd.concat([snap, members[~members.story_id.isin(snap.story_id)]], ignore_index=True)
        else:
            snap = members
        snap.drop_duplicates().to_csv(snapshot, index=False)
    print(f"wrote {out}: {n} ({os.path.getsize(out) / 1e6:.1f} MB); "
          f"missing pairs {missing_p}, missing stories {missing_s}; snapshot {snapshot or '-'} updated")
    return n


def import_packages(master, paths, min_jaccard=0.5, dry_run=False):
    db = dbm.connect(master)
    cur_pairs = pd.read_sql("SELECT pair_id, src_url, dst_url FROM pairs", db)
    key = {(r.src_url, r.dst_url): int(r.pair_id) for r in cur_pairs.itertuples()}
    cur_stories = pd.read_sql("SELECT story_id, url FROM stories", db)
    cur_members = cur_stories.groupby("story_id").url.apply(set)
    totals = dict(pairs=0, pairs_missing=0, stories=0, stories_unmatched=0)

    for path in paths:
        pkg = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        pl = pd.read_sql("""SELECT l.annotator, l.label, l.note, l.created_at, l.common_source, p.src_url, p.dst_url
                            FROM labels l JOIN pairs p USING(pair_id) WHERE l.annotator LIKE 'human:%'""", pkg)
        cols = {r[1] for r in pkg.execute("PRAGMA table_info(story_origin)")}
        created = "created_at" if "created_at" in cols else "NULL AS created_at"
        sl = pd.read_sql(f"SELECT story_id, annotator, origin, note, {created} FROM story_origin "
                         "WHERE annotator LIKE 'human:%'", pkg)
        members = pd.read_sql("SELECT story_id, url FROM stories", pkg)
        pkg.close()

        rows_p, miss_p = [], 0
        for r in pl.itertuples():
            pid = key.get((r.src_url, r.dst_url))
            if pid is None:
                miss_p += 1
                continue
            rows_p.append((pid, r.annotator, r.label, r.created_at, r.note, r.common_source, r.src_url, r.dst_url))

        mapping, _ = match_stories(members[members.story_id.isin(sl.story_id)], cur_stories, min_jaccard)
        rows_s, miss_s = [], 0
        for r in sl.itertuples():
            nsid = mapping.get(int(r.story_id))
            origin = str(r.origin)
            if nsid is None or (origin.startswith("http") and origin not in cur_members.get(nsid, set())):
                miss_s += 1
                continue
            rows_s.append((nsid, r.annotator, origin, r.note, r.created_at))

        print(f"{path}: pair labels {len(rows_p)} (+{miss_p} without a current pair), "
              f"story labels {len(rows_s)} (+{miss_s} unmatched); annotators {sorted(set(pl.annotator) | set(sl.annotator))}")
        totals["pairs"] += len(rows_p)
        totals["pairs_missing"] += miss_p
        totals["stories"] += len(rows_s)
        totals["stories_unmatched"] += miss_s
        if dry_run:
            continue
        # replace earlier imports of the same (item, annotator): importing twice gives the same result
        db.executemany("DELETE FROM labels WHERE pair_id=? AND annotator=?", [(r[0], r[1]) for r in rows_p])
        db.executemany("INSERT INTO labels(pair_id, annotator, label, created_at, note, common_source, src_url, dst_url) "
                       "VALUES (?,?,?,?,?,?,?,?)", rows_p)
        db.executemany("DELETE FROM story_origin WHERE story_id=? AND annotator=?", [(r[0], r[1]) for r in rows_s])
        db.executemany("INSERT INTO story_origin(story_id, annotator, origin, note, created_at) VALUES (?,?,?,?,?)",
                       rows_s)
        db.commit()
    print(("[dry run] " if dry_run else "") + f"total: {totals}")
    return totals


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--db", default=dbm.DB_PATH)
    m.add_argument("--gold-dir", default=os.path.join("data", "gold"))
    m.add_argument("--out", default=os.path.join("data", "gold", "label_package.db"))
    m.add_argument("--snapshot", default=DEFAULT_SNAPSHOT, help="story snapshot to extend ('' = do not touch)")
    m.add_argument("--force", action="store_true")
    i = sub.add_parser("import")
    i.add_argument("--db", default=dbm.DB_PATH)
    i.add_argument("--min-jaccard", type=float, default=0.5)
    i.add_argument("--dry-run", action="store_true")
    i.add_argument("packages", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "make":
        make_package(a.db, a.gold_dir, a.out, a.snapshot or None, a.force)
    else:
        import_packages(a.db, a.packages, a.min_jaccard, a.dry_run)


if __name__ == "__main__":
    main()
