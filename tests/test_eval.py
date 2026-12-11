"""Tests for the eval modules (agreement, sample_gold, llm_judge, import_legacy_labels, label_app).

    .venv/bin/python -m pytest tests/test_eval.py -q
    .venv/bin/python tests/test_eval.py --make-db data/test_eval.db     # build the small demo db
"""
import importlib.util
import json
import os
import sys

import numpy as np
import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from analysis.db import connect  # noqa: E402
from analysis import agreement as ag  # noqa: E402
from analysis import sample_gold as sg  # noqa: E402
from analysis import llm_judge as lj  # noqa: E402
from analysis import import_legacy_labels as il  # noqa: E402


def _load_app():
    spec = importlib.util.spec_from_file_location("label_app", os.path.join(ROOT, "app", "label_app.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------ fixture data (fake, hand-written)
A1 = ("Chiều 18/11, mưa lớn kéo dài khiến nước sông Bồ dâng cao, nhiều thôn ở xã Quảng Thọ bị ngập sâu.\n"
      "Ông Nguyễn Văn Hùng (52 tuổi, thôn La Vân) cho biết nước lên rất nhanh lúc 3h sáng, gia đình kịp đưa 12 con bò lên đê.\n"
      "Chính quyền xã đã sơ tán 87 hộ dân đến trường tiểu học Quảng Thọ và nhà văn hóa thôn.\n"
      "Lực lượng biên phòng dùng xuồng máy tiếp tế mì tôm, nước uống cho những hộ còn bị cô lập.")
A2 = ("Theo Tuổi Trẻ, nước sông Bồ dâng cao trong chiều 18/11 làm nhiều thôn của xã Quảng Thọ ngập sâu.\n"
      "Khoảng 3 giờ sáng nước dâng rất nhanh, ông Hùng (52 tuổi) phải lùa 12 con bò lên đê để tránh lũ.\n"
      "Xã đã đưa 87 hộ dân tới trường tiểu học và nhà văn hóa thôn để tránh lũ.\n"
      "Bộ đội biên phòng dùng xuồng tiếp tế lương thực cho các hộ bị cô lập.")
A3 = ("Chiều 18/11, mưa lớn kéo dài khiến nước sông Bồ dâng cao, nhiều thôn ở xã Quảng Thọ bị ngập sâu.\n"
      "Ông Nguyễn Văn Hùng (52 tuổi, thôn La Vân) cho biết nước lên rất nhanh lúc 3h sáng, gia đình kịp đưa 12 con bò lên đê.\n"
      "Chính quyền xã đã sơ tán 87 hộ dân đến trường tiểu học Quảng Thọ và nhà văn hóa thôn.\n"
      "Dự báo mưa còn kéo dài đến hết ngày 20/11, người dân cần theo dõi thông tin cảnh báo.")
A4 = ("Sáng 19/11, Ban Chỉ huy phòng chống thiên tai tỉnh cho biết lũ trên sông Bồ đã vượt báo động 3.\n"
      "Toàn tỉnh có hơn 2.300 ngôi nhà bị ngập, 4 tuyến đường tỉnh lộ bị chia cắt.\n"
      "Phóng viên ghi nhận tại phường Hương Văn, nhiều tiểu thương phải kê cao hàng hóa từ đêm qua.\n"
      "Bà Trần Thị Mai, chủ một tiệm tạp hóa, nói đây là trận lũ lớn nhất từ năm 2020.")
B1 = ("Sáng 20/11, tại trụ sở Chính phủ, Thủ tướng chủ trì phiên họp Chính phủ thường kỳ tháng 11.\n"
      "Phiên họp đánh giá tình hình kinh tế - xã hội 11 tháng, tăng trưởng tín dụng đạt 14,2%.\n"
      "Thủ tướng yêu cầu các bộ ngành đẩy mạnh giải ngân vốn đầu tư công trong tháng cuối năm. (TTXVN)")
B2 = ("Sáng 20/11, Thủ tướng chủ trì phiên họp Chính phủ thường kỳ tháng 11.\n"
      "Trao đổi với Tuổi Trẻ, một chuyên gia kinh tế cho rằng điểm nghẽn giải ngân nằm ở khâu giải phóng mặt bằng.\n"
      "Theo TTXVN, Thủ tướng yêu cầu các bộ ngành đẩy mạnh giải ngân vốn đầu tư công trong tháng cuối năm.")
B3 = ("Phiên họp Chính phủ thường kỳ tháng 11 diễn ra sáng 20/11 dưới sự chủ trì của Thủ tướng.\n"
      "Tăng trưởng tín dụng 11 tháng đạt 14,2%, theo báo cáo tại phiên họp.\n"
      "Nguồn: TTXVN.")
C1 = ("Chiều 21/11, giá vàng nhẫn tại các doanh nghiệp lớn tăng thêm 1,2 triệu đồng mỗi lượng.\n"
      "Nhiều người dân xếp hàng từ sớm tại các cửa hàng trên phố Trần Nhân Tông, Hà Nội.")
C2 = ("Giá vàng miếng SJC sáng 24/11 giảm 800.000 đồng mỗi lượng so với cuối tuần trước.\n"
      "Ngân hàng Nhà nước tiếp tục đấu thầu vàng miếng để bình ổn thị trường.")

ARTICLES = [  # url, outlet, title, published_at, body, story
    ("https://tuoitre.vn/lu-song-bo-1.htm", "tuoitre", "Lũ sông Bồ dâng cao, xã Quảng Thọ sơ tán 87 hộ", "2026-11-18T09:00:00+00:00", A1, 1),
    ("https://vietnamnet.vn/lu-song-bo-2.html", "vietnamnet", "Nước sông Bồ lên nhanh, dân lùa bò lên đê", "2026-11-18T11:30:00+00:00", A2, 1),
    ("https://dantri.com.vn/lu-song-bo-3.htm", "dantri", "Lũ sông Bồ, nhiều thôn ngập sâu", "2026-11-18T13:00:00+00:00", A3, 1),
    ("https://thanhnien.vn/lu-song-bo-4.htm", "thanhnien", "Lũ sông Bồ vượt báo động 3, hơn 2.300 nhà ngập", "2026-11-19T02:00:00+00:00", A4, 1),
    ("https://www.vietnamplus.vn/hop-chinh-phu-1.vnp", "vietnamplus", "Thủ tướng chủ trì phiên họp Chính phủ tháng 11", "2026-11-20T01:00:00+00:00", B1, 2),
    ("https://tuoitre.vn/hop-chinh-phu-2.htm", "tuoitre", "Chính phủ họp thường kỳ, bàn giải ngân", "2026-11-20T03:30:00+00:00", B2, 2),
    ("https://znews.vn/hop-chinh-phu-3.html", "znews", "Tín dụng 11 tháng tăng 14,2%", "2026-11-20T04:00:00+00:00", B3, 2),
    ("https://vnexpress.net/vang-nhan-1.html", "vnexpress", "Giá vàng nhẫn tăng 1,2 triệu", "2026-11-21T07:00:00+00:00", C1, None),
    ("https://dantri.com.vn/vang-mieng-2.htm", "dantri", "Vàng miếng SJC giảm", "2026-11-24T02:00:00+00:00", C2, None),
]
# (src idx, dst idx, cosine, cont_dst_in_src)
PAIRS = [(0, 1, 0.62, 0.12), (0, 2, 0.91, 0.74), (0, 3, 0.41, 0.01), (1, 2, 0.58, 0.20), (1, 3, 0.37, 0.01),
         (2, 3, 0.40, 0.02), (4, 5, 0.66, 0.35), (4, 6, 0.55, 0.10), (5, 6, 0.48, 0.05), (7, 8, 0.36, 0.0)]
CREDITS = [("https://vietnamnet.vn/lu-song-bo-2.html", "Theo Tuổi Trẻ", "tuoitre", "outlet", "lead", "theo"),
           ("https://www.vietnamplus.vn/hop-chinh-phu-1.vnp", "(TTXVN)", "ttxvn", "external", "tail", "paren"),
           ("https://tuoitre.vn/hop-chinh-phu-2.htm", "Theo TTXVN", "ttxvn", "external", "tail", "theo"),
           ("https://znews.vn/hop-chinh-phu-3.html", "Nguồn: TTXVN", "ttxvn", "external", "tail", "nguon")]


def make_test_db(path):
    if os.path.exists(path):
        os.remove(path)
    db = connect(path)
    db.executemany("INSERT INTO outlets VALUES (?,?,?,?,?)", [
        ("tuoitre", "Tuổi Trẻ", "tuoitre.vn", None, "outlet"), ("vietnamnet", "VietNamNet", "vietnamnet.vn", None, "outlet"),
        ("dantri", "Dân Trí", "dantri.com.vn", None, "outlet"), ("thanhnien", "Thanh Niên", "thanhnien.vn", None, "outlet"),
        ("vietnamplus", "Vietnam+", "vietnamplus.vn", "ttxvn", "outlet"), ("znews", "Znews", "znews.vn", None, "outlet"),
        ("vnexpress", "VnExpress", "vnexpress.net", None, "outlet"), ("ttxvn", "TTXVN", None, None, "wire")])
    for url, outlet, title, pub, body, story in ARTICLES:
        paras = body.split("\n")
        db.execute("""INSERT INTO articles(url, outlet, title, body, lead, tail, published_at, published_at_source,
                      fetch_status, source) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                   (url, outlet, title, body, "\n".join(paras[:2]), "\n".join(paras[-2:]), pub, "meta", "ok", "test"))
        if story:
            db.execute("INSERT INTO stories VALUES (?,?)", (story, url))
    for i, (s, d, cos, cont) in enumerate(PAIRS, 1):
        a, b = ARTICLES[s], ARTICLES[d]
        delay = (pd.Timestamp(b[3]) - pd.Timestamp(a[3])).total_seconds() / 3600
        db.execute("""INSERT INTO pairs(pair_id, src_url, dst_url, src_outlet, dst_outlet, delay_hours, cosine,
                      cont_dst_in_src, story_id) VALUES (?,?,?,?,?,?,?,?,?)""",
                   (i, a[0], b[0], a[1], b[1], delay, cos, cont, a[5]))
    db.executemany("INSERT INTO credits VALUES (?,?,?,?,?,?)", CREDITS)
    db.commit()
    return db


def make_synthetic_db(path, n_pairs=2000, seed=0):
    """Many random pairs for sampling tests (short placeholder bodies)."""
    rng = np.random.default_rng(seed)
    db = connect(path)
    outlets = ["tuoitre", "vnexpress", "dantri", "vietnamnet", "thanhnien", "znews", "vtv", "vov"]
    urls = [f"https://x{i}.vn/a{i}" for i in range(400)]
    art_outlet = {u: outlets[i % len(outlets)] for i, u in enumerate(urls)}
    db.executemany("INSERT INTO articles(url, outlet, title, body, published_at) VALUES (?,?,?,?,?)",
                   [(u, art_outlet[u], f"t{i}", f"nội dung {i}", f"2026-11-{10 + i % 18:02d}T00:00:00+00:00")
                    for i, u in enumerate(urls)])
    rows, seen = [], set()
    while len(rows) < n_pairs:
        s, d = rng.choice(len(urls), 2, replace=False)
        if art_outlet[urls[s]] == art_outlet[urls[d]] or (s, d) in seen:
            continue
        seen.add((s, d))
        cont = float(rng.beta(0.4, 4))          # mostly low containment, few high
        cos = float(min(1, 0.3 + 0.5 * cont + rng.uniform(0, 0.4)))
        rows.append((len(rows) + 1, urls[s], urls[d], art_outlet[urls[s]], art_outlet[urls[d]], cos, cont))
    db.executemany("INSERT INTO pairs(pair_id, src_url, dst_url, src_outlet, dst_outlet, cosine, cont_dst_in_src) "
                   "VALUES (?,?,?,?,?,?,?)", rows)
    # stories: 150 stories of 2..20 articles
    for sid in range(1, 151):
        k = int(rng.integers(2, 21))
        for u in rng.choice(urls, k, replace=False):
            db.execute("INSERT INTO stories VALUES (?,?)", (sid, str(u)))
    db.commit()
    return db


@pytest.fixture
def tdb(tmp_path):
    return make_test_db(str(tmp_path / "t.db"))


@pytest.fixture
def sdb(tmp_path):
    return make_synthetic_db(str(tmp_path / "s.db"))


# ------------------------------------------------------------------ kappa / agreement
def test_kappa_known_values():
    from sklearn.metrics import cohen_kappa_score
    a = ["yes"] * 20 + ["no"] * 5 + ["yes"] * 10 + ["no"] * 15   # classic 2x2 example: po=0.7, pe=0.5
    b = ["yes"] * 20 + ["yes"] * 5 + ["no"] * 10 + ["no"] * 15
    assert ag.cohen_kappa(a, b) == pytest.approx(0.4)
    assert ag.cohen_kappa(a, b) == pytest.approx(cohen_kappa_score(a, b))
    assert ag.cohen_kappa(["near", "rewrite"], ["near", "rewrite"]) == 1.0
    assert ag.cohen_kappa(["same_event"] * 4, ["same_event"] * 4) == 1.0
    x = ["verbatim", "near", "rewrite", "same_event", "unrelated", "same_event", "rewrite", "near"]
    y = ["near", "near", "same_event", "same_event", "unrelated", "rewrite", "rewrite", "verbatim"]
    assert ag.cohen_kappa(x, y, ag.LABELS) == pytest.approx(cohen_kappa_score(x, y, labels=ag.LABELS))
    # perfect disagreement on balanced binary -> -1
    assert ag.cohen_kappa([0, 1, 0, 1], [1, 0, 1, 0]) == pytest.approx(-1.0)


def _put_labels(db, rows):
    db.executemany("INSERT INTO labels(pair_id, annotator, label, created_at, note) VALUES (?,?,?,?,?)",
                   [(p, a, l, f"2026-12-10T00:00:{i:02d}+00:00", n) for i, (p, a, l, n) in enumerate(rows)])
    db.commit()


def test_agreement_and_adjudication(tdb):
    _put_labels(tdb, [
        (1, "human:an", "rewrite", ""), (1, "human:bao", "rewrite", ""), (1, "agent:x", "same_event", ""),
        (2, "human:an", "near", ""), (2, "human:bao", "verbatim", ""),
        (3, "human:an", "same_event", "[common_source:ttxvn]"), (3, "human:bao", "same_event", ""),
        (3, "human:duong", "same_event", "[common_source]"),
        (4, "human:an", "rewrite", ""), (4, "human:bao", "same_event", ""), (4, "human:duong", "same_event", ""),
        (5, "agent:x", "rewrite", ""), (5, "human:legacy", "same_event", ""),
        (6, "agent:x", "unrelated", ""),
        (7, "human:an", "near", ""), (7, "human:bao", "rewrite", ""), (7, "human:adjudicator", "rewrite", ""),
        (8, "human:an", "rewrite", ""), (8, "human:an", "same_event", ""),          # relabel: latest wins
    ])
    lab = ag.load_labels(tdb)
    assert lab[(lab.pair_id == 8) & (lab.annotator == "human:an")].label.item() == "same_event"
    assert lab[(lab.pair_id == 3) & (lab.annotator == "human:an")].common_source_name.item() == "ttxvn"
    pa = ag.pairwise_agreement(lab).set_index(["annotator_1", "annotator_2"])
    r = pa.loc[("human:an", "human:bao")]
    assert r.n == 5  # pairs 1,2,3,4,7
    assert r.agree_5 == pytest.approx(2 / 5)
    assert r.agree_bin == pytest.approx(4 / 5)
    cm = ag.confusion(lab, "human:an", "human:bao")
    assert cm.loc["near", "verbatim"] == 1 and cm.values.sum() == 5
    adj = ag.adjudicate(lab).set_index("pair_id")
    assert adj.loc[1, "gold_label"] == "rewrite" and adj.loc[1, "status"] == "unanimous"
    assert adj.loc[1, "lower_tier_disagree"]                       # agent said same_event
    assert adj.loc[2, "status"] == "tie" and adj.loc[2, "gold_label"] == "near"   # less severe of the tie
    assert adj.loc[2, "gold_derived"] == 1
    assert adj.loc[3, "common_source"] == 1
    assert adj.loc[4, "gold_label"] == "same_event" and adj.loc[4, "status"] == "majority" and adj.loc[4, "flag"]
    assert adj.loc[5, "gold_label"] == "same_event" and adj.loc[5, "tier"] == 1  # legacy beats agent
    assert adj.loc[6, "tier"] == 0
    assert adj.loc[7, "status"] == "adjudicated" and adj.loc[7, "gold_label"] == "rewrite"
    counts = ag.annotator_counts(lab)
    assert counts.loc["human:an", "total"] == 6


def test_evaluate_score():
    df = pd.DataFrame({"gold_derived": [1, 1, 0, 0, 1, 0],
                       "s": [0.9, 0.8, 0.3, 0.1, 0.2, 0.85],
                       "llm": ["near", "rewrite", "same_event", "unrelated", "same_event", "rewrite"]})
    r = ag.evaluate_score(df, "s", thresholds=[0.5])
    fixed = r[r.kind == "fixed"].iloc[0]
    assert fixed.precision == pytest.approx(2 / 3) and fixed.recall == pytest.approx(2 / 3)
    assert fixed.auc == pytest.approx(6 / 9)
    best = r[r.kind == "best_f1"].iloc[0]
    assert best.f1 >= fixed.f1
    lab = ag.evaluate_score(df, "llm").iloc[0]
    assert lab.precision == pytest.approx(2 / 3) and lab.recall == pytest.approx(2 / 3)


# ------------------------------------------------------------------ sampling
def test_waterfill():
    assert sg.waterfill({"a": 100, "b": 100, "c": 100}, 90) == {"a": 30, "b": 30, "c": 30}
    assert sg.waterfill({"a": 5, "b": 100, "c": 100}, 90) == {"a": 5, "b": 43, "c": 42}
    assert sg.waterfill({"a": 5, "b": 3}, 90) == {"a": 5, "b": 3}


def test_sample_pairs_stratified_and_deterministic(sdb):
    s1 = sg.sample_pairs(sdb, n=300, n_overlap=100, slots=4, seed=7)
    s2 = sg.sample_pairs(sdb, n=300, n_overlap=100, slots=4, seed=7)
    s3 = sg.sample_pairs(sdb, n=300, n_overlap=100, slots=4, seed=8)
    assert len(s1) == 300 and s1.pair_id.is_unique
    pd.testing.assert_frame_equal(s1, s2)
    assert set(s1.pair_id) != set(s3.pair_id)
    assert s1.overlap.sum() == 100 and (s1[s1.overlap == 1].slot == 0).all()
    assert sorted(s1[s1.overlap == 0].slot.value_counts().tolist()) == [50, 50, 50, 50]
    # every containment bin represented; rare high bins over-sampled vs. population
    pop = sg.candidate_pairs(sdb)
    pop_bins = sg.assign_bin(pop.cont_dst_in_src, sg.CONT_BINS).value_counts()
    smp_bins = s1.cont_bin.value_counts()
    assert set(smp_bins.index) == set(pop_bins.index)
    for b in pop_bins.index:
        assert smp_bins[b] == min(pop_bins[b], smp_bins.max()) or smp_bins[b] >= 300 // 5 - 1
    # weights reconstruct the population size
    assert s1.weight.sum() == pytest.approx(len(pop))
    # overlap subset spans bins
    assert s1[s1.overlap == 1].cont_bin.nunique() == len(pop_bins)


def test_sample_excludes_legacy(sdb):
    _put_labels(sdb, [(p, "human:legacy", "same_event", "") for p in range(1, 1001)])
    s = sg.sample_pairs(sdb, n=200, n_overlap=50, seed=1)
    assert (s.pair_id > 1000).all()
    s_inc = sg.sample_pairs(sdb, n=200, n_overlap=50, seed=1, include_legacy=True)
    assert (s_inc.pair_id <= 1000).any()


def test_sample_stories(sdb):
    st = sg.sample_stories(sdb, n=80, n_overlap=20, seed=3)
    st2 = sg.sample_stories(sdb, n=80, n_overlap=20, seed=3)
    pd.testing.assert_frame_equal(st, st2)
    assert len(st) == 80 and (st.n_outlets >= 3).all() and st.overlap.sum() == 20
    assert st.size_bin.nunique() >= 3


def test_sample_gold_cli_refuses_overwrite(tmp_path, tdb, capsys):
    path = str(tmp_path / "t.db")
    out = str(tmp_path / "gold")
    sg.main(["--db", path, "--outdir", out, "--n", "8", "--n-overlap", "4", "--slots", "2"])
    first = pd.read_csv(os.path.join(out, "pairs_gold.csv"))
    assert len(first) == 8
    sg.main(["--db", path, "--outdir", out, "--n", "5"])
    assert len(pd.read_csv(os.path.join(out, "pairs_gold.csv"))) == 8   # unchanged without --force
    st = pd.read_csv(os.path.join(out, "stories_gold.csv"))
    assert set(st.story_id) == {1, 2}


# ------------------------------------------------------------------ LLM judge
def test_prompt_contents_and_truncation(tdb):
    rows = lj.load_pair_rows(tdb, [1])
    p = lj.build_prompt(rows[0])
    assert "Article A (earlier)" in p and "ông Hùng" in p and "Theo Tuổi Trẻ" in p
    assert "cosine" not in p.lower() and "cont_dst" not in p
    assert p.count("--- Example") == len(lj.FEW_SHOT) and 2 <= len(lj.FEW_SHOT) <= 4
    long = " ".join(f"từ{i}" for i in range(3000))
    t = lj.truncate_words(long, 1500)
    assert len(t.split()) == 1501 and t.endswith("[...truncated]")
    assert lj.truncate_words("a b\nc", 1500) == "a b\nc"


def test_answer_validation():
    ok, err = lj.validate_answer({"pair_id": "3", "label": "Near-Copy", "direction_hint": "src_to_dst", "evidence": "x"})
    assert err is None and ok["label"] == "near" and ok["pair_id"] == 3
    ok, err = lj.validate_answer({"pair_id": 4, "response": 'Evidence: shared sentences {not json}\n'
                                  '{"label": "rewrite", "direction_hint": "common source", "evidence": "a {b}"}'})
    assert err is None and ok["label"] == "rewrite" and ok["direction_hint"] == "common_source"
    assert ok["evidence"] == "a {b}"
    _, err = lj.validate_answer({"pair_id": 5, "label": "copied"})
    assert "invalid label" in err
    _, err = lj.validate_answer({"pair_id": 5, "label": "near", "direction_hint": "sideways"})
    assert "direction_hint" in err
    _, err = lj.validate_answer({"label": "near"})
    assert "pair_id" in err
    _, err = lj.validate_answer({"pair_id": 6, "response": "no json here"})
    assert "no JSON" in err
    ok, _ = lj.validate_answer({"pair_id": 7, "label": "same_event"})
    assert ok["direction_hint"] == "unclear"


def test_export_import_roundtrip(tdb, tmp_path):
    out = str(tmp_path / "llm" / "batch_XX.jsonl")
    paths = lj.export(tdb, list(range(1, 11)), out, batch_size=4)
    assert [os.path.basename(p) for p in paths] == ["batch_01.jsonl", "batch_02.jsonl", "batch_03.jsonl"]
    recs = [json.loads(l) for p in paths for l in open(p, encoding="utf-8")]
    assert [r["pair_id"] for r in recs] == list(range(1, 11))
    assert all(set(r) == {"pair_id", "prompt"} for r in recs)
    # a fake judge answers; one invalid line, one unknown pair
    ans = tmp_path / "llm" / "answers_01.jsonl"
    with open(ans, "w", encoding="utf-8") as f:
        for r in recs:
            lab = "near" if r["pair_id"] == 2 else "same_event"
            f.write(json.dumps({"pair_id": r["pair_id"], "label": lab,
                                "direction_hint": "common_source" if r["pair_id"] == 7 else "unclear",
                                "evidence": "bằng chứng"}, ensure_ascii=False) + "\n")
        f.write('{"pair_id": 3, "label": "plagiarism"}\n')
        f.write('{"pair_id": 999, "label": "near"}\n')
        f.write("not json\n")
    answers, errors = lj.read_answers([str(ans)])
    assert len(answers) == 11 and len(errors) == 2
    n, unknown = lj.store_answers(tdb, answers, "agent:test", as_agent_labels=True)
    assert n == 10 and unknown == [999]
    got = dict(tdb.execute("SELECT pair_id, label FROM llm_labels WHERE model='agent:test'").fetchall())
    assert got[2] == "near" and len(got) == 10
    raw = json.loads(tdb.execute("SELECT raw_json FROM llm_labels WHERE pair_id=2").fetchone()[0])
    assert raw["evidence"] == "bằng chứng"
    note = tdb.execute("SELECT note FROM labels WHERE annotator='agent:test' AND pair_id=7").fetchone()[0]
    assert ag.parse_common_source(note)[0]
    # re-import replaces, does not duplicate
    lj.store_answers(tdb, answers, "agent:test")
    assert tdb.execute("SELECT COUNT(*) FROM llm_labels").fetchone()[0] == 10
    # CLI import + shared instructions export
    lj.main(["--db", str(tmp_path / "t.db"), "import", "--in", str(tmp_path / "llm" / "answers_*.jsonl"),
             "--model", "m2"])
    assert tdb.execute("SELECT COUNT(*) FROM llm_labels WHERE model='m2'").fetchone()[0] == 10
    p2 = lj.export(tdb, [1, 2], str(tmp_path / "x" / "b.jsonl"), batch_size=25, shared_instructions=True)
    assert os.path.exists(str(tmp_path / "x" / "b.instructions.txt"))
    assert "Labels (choose exactly one)" not in open(p2[0], encoding="utf-8").read()
    # llm labels appear in the evaluation frame
    _put_labels(tdb, [(2, "human:an", "near", ""), (1, "human:an", "same_event", "")])
    ev = ag.evaluation_frame(tdb, ag.adjudicate(ag.load_labels(tdb, include_agents=False)))
    assert "llm:agent:test" in ev.columns and "cosine" in ev.columns


def test_select_pair_ids(tdb, tmp_path):
    assert lj.select_pair_ids(tdb, "ids:3,1") == [3, 1]
    assert lj.select_pair_ids(tdb, "sample:4", seed=1) == lj.select_pair_ids(tdb, "sample:4", seed=1)
    assert len(lj.select_pair_ids(tdb, "all")) == 10
    csv = tmp_path / "p.csv"
    pd.DataFrame({"src_url": [ARTICLES[2][0]], "dst_url": [ARTICLES[0][0]]}).to_csv(csv, index=False)
    assert lj.select_pair_ids(tdb, str(csv)) == [2]   # reversed direction still found


def test_run_requires_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit) as e:
        lj.main(["run", "--backend", "anthropic", "--model", "claude-opus-5-5"])
    assert "ANTHROPIC_API_KEY" in str(e.value)


# ------------------------------------------------------------------ legacy import
def test_import_legacy(tdb, tmp_path):
    a = [x[0] for x in ARTICLES]
    leg = pd.DataFrame([
        # exact match (pair 1), with query string and http
        {"src_url": a[0].replace("https", "http") + "?utm=x", "dst_url": a[1], "label": "rewrite", "overlap5": 0.1},
        # reversed direction of pair 2
        {"src_url": a[2], "dst_url": a[0], "label": "near", "overlap5": 0.7},
        # not in pairs, both articles exist, reversed by time -> insert as (a[3] earlier? no: a[1] earlier)
        {"src_url": a[6], "dst_url": a[1], "label": "unrelated", "overlap5": 0.0},
        # unmatched
        {"src_url": "https://vnexpress.net/khong-co.html", "dst_url": a[0], "label": "same_event", "overlap5": 0.0},
        {"src_url": a[0], "dst_url": a[1], "label": "", "overlap5": 0.0},  # empty label ignored
    ])
    leg["cosine"] = 0.5
    leg["delay_hours"] = 1.0
    leg["shared_sents"] = 0
    leg["label_old"] = "rewrite"
    csv = tmp_path / "leg.csv"
    leg.to_csv(csv, index=False)
    stats, unmatched = il.import_legacy(tdb, str(csv))
    assert stats["matched"] == 1 and stats["matched_reversed"] == 1 and stats["inserted_pairs"] == 1
    assert stats["unmatched"] == 1 and unmatched.reason.iloc[0] == "src article missing"
    labs = dict(tdb.execute("SELECT pair_id, label FROM labels WHERE annotator='human:legacy'").fetchall())
    assert labs[1] == "rewrite" and labs[2] == "near" and len(labs) == 3
    new = tdb.execute("SELECT src_url, dst_url, cont_dst_in_src, cont_src_in_dst, cosine FROM pairs "
                      "WHERE pair_id NOT IN (1,2,3,4,5,6,7,8,9,10)").fetchone()
    assert new[0] == a[1] and new[1] == a[6]          # src = earlier article
    assert new[2] is None and new[3] == 0.0 and new[4] == 0.5
    # idempotent
    il.import_legacy(tdb, str(csv))
    assert tdb.execute("SELECT COUNT(*) FROM labels WHERE annotator='human:legacy'").fetchone()[0] == 3
    assert tdb.execute("SELECT COUNT(*) FROM pairs").fetchone()[0] == 11


def test_import_real_legacy_csv_dry_run(tdb):
    path = os.path.join(ROOT, "data", "to_label_overlap.csv")
    if not os.path.exists(path):
        pytest.skip("legacy CSV not present")
    stats, unmatched = il.import_legacy(tdb, path, dry_run=True)
    assert stats["rows"] == 199 and stats["unmatched"] == len(unmatched) == 199


# ------------------------------------------------------------------ labelling app helpers
def test_label_app_helpers(tdb, tmp_path):
    app = _load_app()
    assert app.normalize_annotator(" Ngoc Anh ") == "human:ngoc_anh"
    assert app.normalize_annotator("human:bao") == "human:bao"
    for bad in ["", "agent:x", "legacy", "human:legacy"]:
        with pytest.raises(ValueError):
            app.normalize_annotator(bad)
    p = app.fetch_pair(tdb, 2)
    assert p["a"]["outlet"] == "tuoitre" and p["b"]["outlet"] == "dantri"
    assert "cosine" not in p and "cosine" not in p["a"]
    gold = pd.DataFrame({"pair_id": [5, 1, 2, 3], "overlap": [1, 1, 0, 0], "slot": [0, 0, 1, 2],
                         "order": [1, 2, 3, 4]})
    assert app.queue_options(gold) == ["overlap", "all", "slot:1", "slot:2"]
    assert app.queue_ids(gold, "overlap") == [5, 1] and app.queue_ids(gold, "slot:2") == [3]
    ann = "human:an"
    assert app.next_item([5, 1], app.labelled_pairs(tdb, ann)) == 5
    app.save_label(tdb, 5, ann, "same_event", common_source=True, source_name="ttxvn", note="unsure")
    app.save_label(tdb, 1, ann, "near")
    app.save_label(tdb, 1, ann, "rewrite")   # relabel replaces
    assert app.next_item([5, 1, 2], app.labelled_pairs(tdb, ann)) == 2
    assert app.next_item([5, 1, 2], app.labelled_pairs(tdb, ann), skipped={2}) is None
    assert tdb.execute("SELECT COUNT(*) FROM labels WHERE annotator=?", (ann,)).fetchone()[0] == 2
    lab, note = app.my_label(tdb, 5, ann)
    assert lab == "same_event" and ag.parse_common_source(note) == (True, "ttxvn") and "unsure" in note
    with pytest.raises(ValueError):
        app.save_label(tdb, 1, ann, "copied")
    sh = app.shared_sentences(A1, A3)
    assert len(sh) == 3 and len(app.shared_sentences(A1, A4)) == 0
    h = app.body_html(A1 + "\n<script>x</script>", sh)
    assert h.count("<mark>") == 3 and "<script>" not in h
    assert app.fmt_time("2026-11-18T09:00:00+00:00") == "18/11/2026 16:00 (giờ VN)"
    # story mode
    arts = app.story_articles(tdb, 2)
    assert arts.outlet.tolist() == ["vietnamplus", "tuoitre", "znews"]
    cr = app.story_credits(tdb, arts.url.tolist())
    assert len(cr) == 3
    opts = app.ext_options(tdb, cr)
    assert opts[0] == "EXT:ttxvn" and "EXT:other" in opts
    app.save_origin(tdb, 2, ann, "EXT:ttxvn", "all credit TTXVN")
    app.save_origin(tdb, 2, ann, "EXT:ttxvn", "again")
    assert app.labelled_stories(tdb, ann) == {2}
    assert tdb.execute("SELECT COUNT(*) FROM story_origin").fetchone()[0] == 1
    with pytest.raises(ValueError):
        app.save_origin(tdb, 1, ann, "tuoitre")


def test_label_app_ui_headless(tmp_path, monkeypatch):
    """Drive the Streamlit UI without a browser: label one pair, then one story origin."""
    from streamlit.testing.v1 import AppTest
    path = str(tmp_path / "ui.db")
    db = make_test_db(path)
    gold = str(tmp_path / "gold")
    sg.main(["--db", path, "--outdir", gold, "--n", "6", "--n-overlap", "3", "--slots", "1"])
    monkeypatch.setenv("NEWS_DB", path)
    monkeypatch.setenv("GOLD_DIR", gold)
    at = AppTest.from_file(os.path.join(ROOT, "app", "label_app.py"), default_timeout=30).run()
    assert not at.exception
    at.sidebar.text_input[0].input("Tester").run()
    assert not at.exception and at.subheader[0].value.startswith("Cặp #")
    first = int(at.subheader[0].value.split("#")[1].split()[0])
    at.main.radio[0].set_value("rewrite")
    at.main.button[0].click().run()          # "Lưu nhãn"
    assert not at.exception
    assert db.execute("SELECT pair_id, label FROM labels WHERE annotator='human:tester'").fetchall() == \
        [(first, "rewrite")]
    assert at.expander[0].label == f"Kiểm tra cặp vừa gán #{first}"
    at.sidebar.radio[0].set_value("Nguồn gốc câu chuyện (story)").run()
    assert not at.exception and at.subheader[0].value.startswith("Câu chuyện #")
    at.main.radio[-1].set_value("unclear")
    at.main.button[0].click().run()
    assert not at.exception
    assert db.execute("SELECT origin FROM story_origin WHERE annotator='human:tester'").fetchone()[0] == "unclear"


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--make-db", default=os.path.join("data", "test_eval.db"))
    a = ap.parse_args()
    make_test_db(a.make_db)
    print("test db ->", a.make_db)
