"""Render every dashboard page against the real database (read-only) with Streamlit's AppTest.

Skipped if data/news_v2.db (or $NEWS_DB) is missing. Also unit-tests the pure helpers in app/dashboard_utils.py.
"""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import dashboard_utils as U  # noqa: E402

DB = U.db_path()
APP = str(ROOT / "app" / "dashboard.py")
needs_db = pytest.mark.skipif(not DB.exists(), reason=f"{DB} missing")
PAGES = ["Tổng quan", "Câu chuyện", "So sánh cặp bài", "Hồ sơ tòa soạn", "Mạng lưới", "Kết quả"]


# --------------------------------------------------------------------------- pure helpers
def test_fold_strips_vietnamese_accents():
    assert U.fold("Bão số 15 ĐỔ BỘ") == "bao so 15 do bo"


def test_to_vn_adds_seven_hours():
    import pandas as pd
    s = U.fmt_vn(pd.Series(["2026-11-22T20:15:00+00:00"]))
    assert s.iloc[0] == "2026-11-23 03:15"


def test_shared_sentences_and_highlight():
    a = ["Mưa lớn kéo dài khiến nhiều tuyến đường ở Hà Nội bị ngập sâu trong chiều nay. Câu ngắn."]
    b = ["Theo ghi nhận, mưa lớn kéo dài khiến nhiều tuyến đường ở Hà Nội bị ngập sâu trong chiều nay!"]
    b2 = ["Mưa lớn kéo dài khiến nhiều tuyến đường ở Hà Nội bị ngập sâu trong chiều nay."]
    assert U.shared_sentence_keys(a, b) == set()          # different sentence (extra words)
    shared = U.shared_sentence_keys(a, b2)
    assert len(shared) == 1                               # "Câu ngắn." has < 8 words
    h = U.highlight_html(a, shared)
    assert h.count("<mark>") == 1 and "Câu ngắn." in h


def test_highlight_escapes_html():
    h = U.highlight_html(["<script>alert(1)</script> một hai ba bốn năm sáu bảy tám."], set())
    assert "<script>" not in h and "&lt;script&gt;" in h


def test_default_pair_prefers_highest_p_derived_edge():
    import pandas as pd
    e = pd.DataFrame({"src_node": ["ROOT", "a", "b"], "dst_node": ["a", "b", "c"], "score": [0, 1, 1],
                      "edge_type": ["root", "derived", "derived"], "credited": [0, 0, 1], "p_derived": [None, 0.6, 0.9]})
    assert U.default_pair(e, None) == ("b", "c")


def test_read_csv_missing_returns_none(tmp_path):
    assert U.read_csv("nope.csv", tmp_path) is None
    assert U.read_json("nope.json", tmp_path) is None


# --------------------------------------------------------------------------- real database
@needs_db
def test_connection_is_read_only():
    import sqlite3
    db = U.connect_ro()
    with pytest.raises(sqlite3.OperationalError):
        db.execute("CREATE TABLE _dashboard_probe(x)")
    db.close()


@needs_db
def test_story_helpers_on_real_db():
    idx = U.story_index()
    assert len(idx) > 0
    sid = int(idx.sort_values("n_articles", ascending=False).iloc[0]["story_id"])
    arts = U.story_articles(sid)
    edges = U.story_edges(sid)
    tl = U.timeline(arts, U.story_credits(arts["url"].tolist()), edges)
    assert len(tl) == len(arts)
    html = U.tree_html(arts, edges)
    assert "vis.Network" in html and '"id": "ROOT"' not in html


def _run(at, page):
    at.session_state["page"] = page
    at.run()
    assert not at.exception, f"{page}: {[e.value for e in at.exception]}"
    return at


@needs_db
@pytest.mark.parametrize("page", PAGES)
def test_dashboard_page_renders(page):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    assert not at.exception
    _run(at, page)
    assert len(at.title) >= 1


@needs_db
def test_story_then_pair_viewer_share_selection():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    _run(at, "Câu chuyện")
    at.text_input(key="kw").set_value("thuế").run()
    assert not at.exception
    sid = at.session_state["story_id"]
    _run(at, "So sánh cặp bài")
    assert at.session_state["story_id"] == sid
    assert any("Câu trùng" in m.label for m in at.metric)


def test_tree_html_neutralises_script_in_titles():
    import pandas as pd
    arts = pd.DataFrame({"url": ["u1", "u2"], "outlet": ["vtv", "tuoitre"], "title": ["</script><b>x", "ok"],
                         "published_at": ["2026-11-20T01:00:00+00:00", "2026-11-20T02:00:00+00:00"],
                         "time_vn": ["2026-11-20 08:00", "2026-11-20 09:00"]})
    edges = pd.DataFrame({"src_node": ["ROOT", "u1", "EXT:ttxvn"], "dst_node": ["u1", "u2", "u1"], "score": [0, 1, 5],
                          "edge_type": ["root", "derived", "external"], "credited": [0, 0, 1],
                          "p_derived": [None, 0.8, None]})
    html = U.tree_html(arts, edges)
    assert "</script><b>x" not in html
    assert "uncredited p=0.80" in html and '"id": "ROOT"' not in html
