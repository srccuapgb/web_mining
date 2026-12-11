"""Tests for analysis/label_package.py (make -> label -> import) and remap_story_labels.match_stories."""
import os
import sqlite3
import sys

import pandas as pd
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "analysis"))
import db as dbm  # noqa: E402
import label_package as lp  # noqa: E402
from remap_story_labels import match_stories  # noqa: E402

U = [f"https://o{i % 3}.vn/a{i}" for i in range(8)]


@pytest.fixture
def master(tmp_path):
    path = str(tmp_path / "master.db")
    db = dbm.connect(path)
    for i, u in enumerate(U):
        db.execute("INSERT INTO articles(url, outlet, title, body, published_at, fetch_status) VALUES (?,?,?,?,?, 'ok')",
                   (u, f"o{i % 3}", f"t{i}", f"body {i}", f"2026-11-20T0{i}:00:00+00:00"))
    db.execute("INSERT INTO outlets VALUES ('o0','O0','o0.vn','g','outlet'), ('o1','O1','o1.vn','g','outlet')")
    pairs = [(1, U[0], U[1]), (2, U[1], U[2]), (3, U[3], U[4]), (4, U[5], U[6])]
    db.executemany("INSERT INTO pairs(pair_id, src_url, dst_url) VALUES (?,?,?)", pairs)
    db.executemany("INSERT INTO stories VALUES (?,?)", [(10, U[0]), (10, U[1]), (10, U[2]), (20, U[3]), (20, U[4])])
    db.execute("INSERT INTO credits(url, raw, target_id, target_kind, position) VALUES (?, 'Theo TTXVN', 'ttxvn', 'external', 'tail')",
               (U[0],))
    db.commit()
    db.close()
    gold = tmp_path / "gold"
    gold.mkdir()
    pd.DataFrame({"pair_id": [1, 3]}).to_csv(gold / "pairs_gold.csv", index=False)
    pd.DataFrame({"story_id": [10]}).to_csv(gold / "stories_gold.csv", index=False)
    return path, str(gold), tmp_path


def test_make_package_contents_and_snapshot(master):
    path, gold, tmp = master
    out, snap = str(tmp / "pkg.db"), str(tmp / "snap.csv")
    pd.DataFrame({"story_id": [99], "url": ["https://x.vn/old"]}).to_csv(snap, index=False)
    lp.make_package(path, gold, out, snapshot=snap)
    pkg = sqlite3.connect(out)
    assert sorted(r[0] for r in pkg.execute("SELECT pair_id FROM pairs")) == [1, 3]
    urls = {r[0] for r in pkg.execute("SELECT url FROM articles")}
    assert urls == {U[0], U[1], U[2], U[3], U[4]}            # pair articles + story members, nothing else
    assert pkg.execute("SELECT COUNT(*) FROM credits").fetchone()[0] == 1
    assert pkg.execute("SELECT COUNT(*) FROM outlets").fetchone()[0] == 2
    assert not os.path.exists(out + "-wal")
    s = pd.read_csv(snap)
    assert set(s.story_id) == {99, 10} and len(s[s.story_id == 10]) == 3
    with pytest.raises(SystemExit):                          # never overwrite a package silently
        lp.make_package(path, gold, out, snapshot=None)


def _label(pkg_path):
    pkg = dbm.connect(pkg_path)
    pkg.execute("INSERT INTO labels(pair_id, annotator, label, created_at, note) VALUES (1,'human:an','near','t','')")
    pkg.execute("INSERT INTO labels(pair_id, annotator, label, created_at, note) VALUES (3,'human:an','same_event','t','')")
    pkg.execute("INSERT INTO labels(pair_id, annotator, label, created_at, note) VALUES (3,'agent:x','near','t','')")
    pkg.execute("INSERT INTO story_origin(story_id, annotator, origin, note) VALUES (10,'human:an',?, '')", (U[0],))
    pkg.execute("INSERT INTO story_origin(story_id, annotator, origin, note) VALUES (10,'human:binh','unclear', '')")
    pkg.commit()
    pkg.close()


def test_import_maps_by_url_and_membership_and_is_idempotent(master):
    path, gold, tmp = master
    out = str(tmp / "pkg.db")
    lp.make_package(path, gold, out, snapshot=None)
    _label(out)
    # the main DB is re-run after packaging: pair 1 gets a new id, story 10 becomes story 11 with one extra article
    db = sqlite3.connect(path)
    db.execute("UPDATE pairs SET pair_id=101 WHERE pair_id=1")
    db.execute("DELETE FROM stories")
    db.executemany("INSERT INTO stories VALUES (?,?)", [(11, U[0]), (11, U[1]), (11, U[2]), (11, U[7])])
    db.commit()
    db.close()

    t = lp.import_packages(path, [out], dry_run=True)
    assert t == dict(pairs=2, pairs_missing=0, stories=2, stories_unmatched=0)
    assert sqlite3.connect(path).execute("SELECT COUNT(*) FROM labels").fetchone()[0] == 0

    lp.import_packages(path, [out])
    lp.import_packages(path, [out])                          # second import replaces, does not duplicate
    db = sqlite3.connect(path)
    labels = db.execute("SELECT pair_id, annotator, label, src_url FROM labels ORDER BY pair_id").fetchall()
    assert labels == [(3, "human:an", "same_event", U[3]), (101, "human:an", "near", U[0])]   # agent labels ignored
    so = db.execute("SELECT story_id, annotator, origin FROM story_origin ORDER BY annotator").fetchall()
    assert so == [(11, "human:an", U[0]), (11, "human:binh", "unclear")]


def test_match_stories_threshold():
    snap = pd.DataFrame({"story_id": [1, 1, 1, 2, 2], "url": ["a", "b", "c", "d", "e"]})
    new = pd.DataFrame({"story_id": [7, 7, 7, 8, 8, 8, 8], "url": ["a", "b", "c", "d", "x", "y", "z"]})
    mapping, rep = match_stories(snap, new, 0.5)
    assert mapping == {1: 7, 2: None}                        # story 2: Jaccard 1/5 < 0.5
    assert list(rep.matched) == [True, False]
