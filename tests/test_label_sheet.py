"""Tests for analysis/label_sheet.py: package -> workbook -> filled workbook -> labelling DB -> import."""
import os
import sqlite3
import sys

import pandas as pd
import pytest
from openpyxl import load_workbook

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "analysis"))
import db as dbm  # noqa: E402
import label_package as lp  # noqa: E402
from analysis import label_sheet as ls  # noqa: E402

U = [f"https://o{i % 3}.vn/a{i}" for i in range(8)]


@pytest.fixture
def package(tmp_path):
    master = str(tmp_path / "master.db")
    db = dbm.connect(master)
    for i, u in enumerate(U):
        db.execute("INSERT INTO articles(url, outlet, title, body, published_at, fetch_status) VALUES (?,?,?,?,?, 'ok')",
                   (u, f"o{i % 3}", f"t{i}", f"body {i}\nđoạn hai", f"2026-11-20T0{i}:00:00+00:00"))
    db.executemany("INSERT INTO pairs(pair_id, src_url, dst_url) VALUES (?,?,?)",
                   [(1, U[0], U[1]), (2, U[1], U[2]), (3, U[3], U[4])])
    db.executemany("INSERT INTO stories VALUES (?,?)", [(10, U[0]), (10, U[1]), (10, U[2]), (20, U[3]), (20, U[4])])
    db.execute("INSERT INTO credits(url, raw, target_id, target_kind, position) "
               "VALUES (?, 'Theo TTXVN', 'ttxvn', 'external', 'tail')", (U[0],))
    db.commit()
    db.close()
    gold = tmp_path / "gold"
    gold.mkdir()
    # pairs 1 and 3 shared by everyone, pair 2 only for slot 2; story 10 shared, story 20 slot 1
    pd.DataFrame({"pair_id": [1, 3, 2], "overlap": [1, 1, 0], "slot": [0, 0, 2], "order": [1, 2, 3]}
                 ).to_csv(gold / "pairs_gold.csv", index=False)
    pd.DataFrame({"story_id": [10, 20], "overlap": [1, 0], "slot": [0, 1], "order": [1, 2]}
                 ).to_csv(gold / "stories_gold.csv", index=False)
    pkg = str(tmp_path / "pkg.db")
    lp.make_package(master, str(gold), pkg, snapshot=None)
    return master, str(gold), pkg, tmp_path


def test_make_sheets_per_slot(package):
    _, gold, pkg, tmp = package
    out = tmp / "send"
    ls.make_sheets(pkg, gold, str(out), {1: "an", 2: "binh"})
    wb = load_workbook(out / "nhan_gold_an.xlsx")
    assert wb[ls.INFO_SHEET]["B2"].value == "human:an"
    ws = wb[ls.PAIR_SHEET]
    assert [c.value for c in ws[1]] == ls.PAIR_COLS
    assert [ws.cell(r, 10).value for r in range(2, ws.max_row + 1)] == [1, 3]      # slot 1: overlap only
    st = wb[ls.STORY_SHEET]
    ids = [st.cell(r, 11).value for r in range(2, st.max_row + 1)]
    assert ids == [10] * 4 + [20] * 3                         # header row + articles per story
    wb2 = load_workbook(out / "nhan_gold_binh.xlsx")
    assert [wb2[ls.PAIR_SHEET].cell(r, 10).value for r in (2, 3, 4)] == [1, 3, 2]
    text = (out / "doc_bai_an.html").read_text(encoding="utf-8")
    assert "Cặp STT 2" in text and "Story S2" in text and "cos" not in text.lower()


def test_filled_sheet_to_db_and_import(package):
    master, gold, pkg, tmp = package
    out = tmp / "send"
    ls.make_sheets(pkg, gold, str(out), {1: "an"})
    path = out / "nhan_gold_an.xlsx"
    wb = load_workbook(path)
    ws = wb[ls.PAIR_SHEET]
    ws["B2"], ws["C2"], ws["D2"], ws["E2"] = "Near", "có", "ttxvn", "unsure"
    ws["B3"] = "bogus"
    st = wb[ls.STORY_SHEET]
    st["B2"] = 2                                              # story 10: article 2 (U[1]) is the origin
    st["C6"] = "EXT:BoCongAn"                                 # story 20 header row: EXT khác overrides
    wb.save(path)

    r = ls.sheet_to_db(str(path), pkg, str(tmp / "an.db"))
    assert r["annotator"] == "human:an" and r["pairs"] == 1 and r["stories"] == 2
    assert any("bogus" in p for p in r["problems"])
    db = sqlite3.connect(tmp / "an.db")
    assert db.execute("SELECT pair_id, label, note FROM labels").fetchall() == \
        [(1, "near", "[common_source:ttxvn] unsure")]
    assert dict(db.execute("SELECT story_id, origin FROM story_origin").fetchall()) == \
        {10: U[1], 20: "EXT:bocongan"}
    with pytest.raises(SystemExit):                           # never overwrite silently
        ls.sheet_to_db(str(path), pkg, str(tmp / "an.db"))

    t = lp.import_packages(master, [str(tmp / "an.db")])
    assert t == dict(pairs=1, pairs_missing=0, stories=2, stories_unmatched=0)
