"""Tests for the text modules: textutils, extract_credits, pair_features, clean_dedup, make_pairs_v2.

Run: .venv/bin/python -m pytest tests/test_text.py -q
The integration tests use data/fixtures/articles.jsonl and are skipped if it is missing.
"""
import json
import os
import sqlite3
import subprocess
import sys
import unicodedata

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "analysis"))

import clean_dedup  # noqa: E402
import pair_features as pf  # noqa: E402
import textutils as tu  # noqa: E402
from extract_credits import Extractor, Resolver  # noqa: E402

FIXTURES = os.path.join(ROOT, "data", "fixtures", "articles.jsonl")


# ============================================================== textutils
def test_normalize_nfc_and_html():
    decomposed = unicodedata.normalize("NFD", "Hà Nội")
    assert tu.normalize(decomposed) == "Hà Nội"
    assert tu.normalize("Bob&amp;apos;s &quot;x&quot;") == "Bob's \"x\""


def test_words_tokenize_vietnamese():
    assert tu.words("Hà Nội, ngày 9/12: GDP tăng 8%!") == ["hà", "nội", "ngày", "9", "12", "gdp", "tăng", "8"]
    # NFD input gives the same tokens as NFC input
    assert tu.words(unicodedata.normalize("NFD", "Thủ tướng")) == ["thủ", "tướng"]


def test_shingles():
    toks = "a b c d e f g".split()
    sh = tu.shingles(toks, 5)
    assert len(sh) == 3 and "a b c d e" in sh and "c d e f g" in sh
    assert tu.shingles(["x", "y"], 5) == {"x y"}
    assert tu.shingles([], 5) == set()
    h = tu.shingle_hashes(toks)
    assert len(h) == 3 and list(h) == sorted(h)
    assert tu.stable_hash("abc") == tu.stable_hash("abc")


def test_numbers_vietnamese_formats():
    assert tu.numbers("Dự án 1.200 tỷ đồng") == {"1200"}
    assert tu.numbers("tăng 1,2 triệu") == {"1.2"}
    assert tu.numbers("từ 93.159,64 tỉ đồng") == {"93159.64"}
    assert tu.numbers("vốn 110.200 tỉ, mục tiêu 10,81%") == {"110200", "10.81%"}
    assert tu.numbers("1.200.000 người") == {"1200000"}
    assert "4100" in tu.numbers("Giá vàng vượt mốc 4.100 USD/ounce")
    # dates in several styles normalize to the same token
    assert "d8/12" in tu.numbers("Ngày 8.12, Bộ Tư pháp")
    assert "d8/12" in tu.numbers("Ngày 8/12, Bộ Tư pháp")
    assert "d8/12" in tu.numbers("Ngày 8-12, Bộ Tư pháp")
    assert tu.numbers("nhiệm kỳ 2026-2031") == {"2026", "2031"}
    assert tu.numbers("lúc 16h30") == set()


def test_quotes():
    t = ('Ông nói: “Chúng ta sẽ chiến thắng, chúng ta sẽ vượt qua”. Cái gọi là "thủ tục" thì khác. '
         'Bà nói "đây là thông tin vô căn cứ và bôi nhọ".')
    q = tu.quotes(t)
    assert "Chúng ta sẽ chiến thắng, chúng ta sẽ vượt qua" in q
    assert "đây là thông tin vô căn cứ và bôi nhọ" in q
    assert all("thủ tục" != x for x in q)          # short scare quote ignored


def test_sentences_and_paragraphs():
    t = "Doanh thu đạt 1.200 tỷ đồng. Lợi nhuận tăng 2,5 lần! Còn lại\nĐoạn hai."
    s = tu.sentences(t)
    assert s == ["Doanh thu đạt 1.200 tỷ đồng.", "Lợi nhuận tăng 2,5 lần!", "Còn lại", "Đoạn hai."]
    assert tu.paragraphs("a\n\n b \n") == ["a", "b"]
    long_s = "Một hai ba bốn năm sáu bảy tám chín mười. Ngắn thôi."
    assert tu.long_sentence_keys(long_s) == {"một hai ba bốn năm sáu bảy tám chín mười"}


def test_strip_boilerplate():
    paras = [
        "Hủy nổ vật thể nghi ngờ là thủy lôi",                    # repeats title
        "Sáng 8/12, lực lượng công binh đã hủy nổ vật thể lạ trên bãi biển.",
        "Xem thêm: Phát hiện vật thể lạ ở Huế",
        "TIN LIÊN QUAN",
        "Ông A cho biết việc xử lý diễn ra an toàn, không có thiệt hại.",
        "Tủ sách Xã hội giới thiệu những cuốn sách hay và mới về các chủ đề thời sự.",
        "(Theo Reuters)",
        "NVIDIA bị kiện vì phục chức CEO Jensen Huang",              # related-link title
    ]
    out = tu.strip_boilerplate(paras, title="Hủy nổ vật thể nghi ngờ là thủy lôi")
    assert out == [paras[1], paras[4], "(Theo Reuters)"]
    # VietnamPlus end marker "./." cuts the related news that follows
    out = tu.strip_boilerplate(["Đoạn một có nội dung.", "Đoạn hai kết thúc bài./.",
                                "Một tin khác không liên quan, dài hơn một chút."])
    assert out == ["Đoạn một có nội dung.", "Đoạn hai kết thúc bài./."]


# ============================================================== credits
@pytest.fixture(scope="module")
def ex():
    return Extractor(Resolver())


def credits_of(ex, body, outlet="thanhnien", title="T"):
    return ex.extract({"url": "u", "outlet": outlet, "title": title, "body": body})


def targets(cs, kinds=("outlet", "external", "unknown")):
    return {(c["target_id"], c["target_kind"]) for c in cs if c["target_kind"] in kinds}


@pytest.mark.parametrize("body,expected", [
    ("Theo TTXVN, hội nghị diễn ra sáng nay tại Hà Nội.", ("ttxvn", "external")),
    ("Hà Nội (TTXVN) - Sáng 9/12, Quốc hội khai mạc kỳ họp.", ("ttxvn", "external")),
    ("Nội dung bài.\nĐoạn hai của bài.\nKết thúc bài viết tại đây. (TTXVN)", ("ttxvn", "external")),
    ("Cổ phiếu giảm mạnh trong phiên, theo Reuters.", ("reuters", "external")),
    ("Theo Hãng tin AFP, cuộc đàm phán thất bại.", ("afp", "external")),
    ("Hãng Kyodo ngày 8.12 đưa tin danh sách đã được công bố.", ("kyodo", "external")),
    ("Kênh CNBC đưa tin ngày 8-12, Bộ Tư pháp Mỹ thông báo.", ("cnbc", "external")),
    ("Bài viết dẫn nguồn Bloomberg cho biết giá dầu tăng.", ("bloomberg", "external")),
    ("Bản tin trích dẫn Tân Hoa xã cho biết số người chết tăng.", ("xinhua", "external")),
    ("Theo thông tin từ Báo Điện tử Chính phủ, nghị định có hiệu lực.", ("chinhphu", "external")),
    ("Theo Báo Chính phủ, tại Diễn đàn Doanh nghiệp Việt Nam.", ("chinhphu", "external")),
    ("Ông Musk cho biết trên tờ The Guardian rằng ông sẽ rút lui.", ("guardian", "external")),
    ("Nội dung.\nĐoạn hai.\nNguồn: VnExpress", ("vnexpress", "outlet")),
    ("Như Tuổi Trẻ đã đưa tin, sáng 1-12 người dân phát hiện vật thể lạ.", ("tuoitre", "outlet")),
    ("Theo phóng viên TTXVN tại Sydney, đây là quyết định đầu tiên.", ("ttxvn", "external")),
    ("Ông Bình trao đổi với phóng viên Báo Tiền Phong cho biết như vậy.", ("tienphong", "external")),
    ("Theo Japan Today và Anadolu, bà Takaichi được bầu.", ("anadolu", "external")),
    ("Theo báo Nga Vedomosti, Moscow đã gửi lời mời.", (None, "unknown")),
    ("Theo VietnamPlus, đây là sự kiện quan trọng.", ("vietnamplus", "outlet")),
    ("Theo Vietnam+, đây là sự kiện quan trọng.", ("vietnamplus", "outlet")),
    ("Tesla gắn bó với chính phủ hơn, theo đánh giá của AFP.", ("afp", "external")),
])
def test_credit_positive(ex, body, expected):
    assert expected in targets(credits_of(ex, body))


def test_credit_paren_list(ex):
    cs = credits_of(ex, "Nội dung bài viết.\nĐoạn hai.\nNguyễn Tiến (Theo AP, Reuters, AFP)", outlet="vnexpress")
    assert targets(cs) == {("ap", "external"), ("reuters", "external"), ("afp", "external")}
    assert all(c["position"] == "tail" and c["pattern"] == "paren_theo" for c in cs)


@pytest.mark.parametrize("body", [
    "Theo quy định, người dân phải đăng ký trước ngày 1/1.",
    "Theo ông Nguyễn Văn A, Giám đốc Sở Tài chính, dự án chậm tiến độ.",
    "theo ông Nguyễn Văn A thì việc này cần làm ngay.",
    "Theo kế hoạch, công trình sẽ hoàn thành vào năm 2027.",
    "Theo Thủ tướng, gần 30 năm qua diễn đàn đã đóng góp nhiều.",
    "Theo UBND TP.HCM, tiến độ thực hiện dự án cần điều chỉnh.",
    "Theo Bộ Tư pháp Mỹ, Thiệu Thư Vĩ là giám đốc điều hành.",
    "Theo báo cáo của Bộ Tài chính, thu ngân sách tăng.",
    "Theo tờ trình, tổng mức đầu tư dự án tăng.",
    "Theo Giám đốc Sở Tài chính, các cơ sở còn lại đã được rà soát.",
    "Theo cáo trạng, ông Shao bị cáo buộc nhiều tội.",
    "Bản cáo trạng cũng trích dẫn tin nhắn tháng 10/2025.",
    "Thông tấn xã Việt Nam (TTXVN) là cơ quan thông tấn quốc gia và có nhiều phóng viên.",
    "Theo Elon Musk, thương vụ vẫn có triển vọng.",
    "Tuổi trẻ là quãng thời gian đẹp nhất, theo nhiều người.",
    "Đây là trí tuệ nhân tạo (AI) và tổng sản phẩm quốc nội (GDP).",
])
def test_credit_negative(ex, body):
    assert targets(credits_of(ex, body)) == set(), credits_of(ex, body)


def test_photo_credit_is_not_text_credit(ex):
    cs = credits_of(ex, "Lực lượng chức năng xử lý vật thể. Ảnh: TTXVN\nĐoạn hai có nội dung dài hơn.")
    assert targets(cs) == set()
    assert {(c["target_id"], c["target_kind"], c["pattern"]) for c in cs} == {("ttxvn", "photo", "photo")}
    cs = credits_of(ex, "Tỷ phú Elon Musk - Ảnh: Reuters\nNội dung.")
    assert ("reuters", "photo") in {(c["target_id"], c["target_kind"]) for c in cs}


def test_self_credit_skipped(ex):
    cs = credits_of(ex, "(Dân trí) - Ủy ban Kiểm tra Trung ương đề nghị kỷ luật.\nNhư Dân trí đã đưa tin.",
                    outlet="dantri")
    assert cs == []
    cs = credits_of(ex, "(Dân trí) - Ủy ban Kiểm tra Trung ương đề nghị kỷ luật.", outlet="vov")
    assert targets(cs) == {("dantri", "outlet")} and cs[0]["pattern"] == "dateline"


def test_credit_positions(ex):
    body = "\n".join(["Theo Reuters, mở đầu.", "Đoạn 2.", "Đoạn 3 theo AFP.", "Đoạn 4.", "Đoạn 5.",
                      "Đoạn cuối (Theo Bloomberg)"])
    pos = {c["target_id"]: c["position"] for c in credits_of(ex, body)}
    assert pos == {"reuters": "lead", "afp": "body", "bloomberg": "tail"}


# ============================================================== pair features
LONG = ("Ủy ban Kiểm tra Trung ương đề nghị Ban Bí thư xem xét thi hành kỷ luật nguyên Thứ trưởng "
        "Bộ Y tế vì đã vi phạm nguyên tắc tập trung dân chủ và quy chế làm việc trong thời gian công tác. "
        "Theo thông báo, các vi phạm đã gây hậu quả nghiêm trọng, ảnh hưởng xấu đến uy tín của tổ chức đảng. "
        "Dự án có tổng vốn 1.200 tỷ đồng và kéo dài đến năm 2027 với nhiều hạng mục khác nhau. "
        "Ủy ban cũng yêu cầu các tổ chức đảng liên quan khẩn trương khắc phục vi phạm, khuyết điểm đã chỉ ra. "
        "Kỳ họp lần này còn xem xét nhiều nội dung quan trọng khác về công tác kiểm tra, giám sát.")


def _art(url, outlet, body, t, title="Tiêu đề", credits=None):
    return {"url": url, "outlet": outlet, "title": title, "body": body, "published_at": t, "credits": credits or []}


def test_containment_asymmetry():
    w = LONG.split()
    half = " ".join(w[:len(w) // 2])
    a = _art("a", "vtv", LONG, "2026-12-09T12:00:00+00:00")
    b = _art("b", "vov", half, "2026-12-09T14:30:00+00:00")
    f = pf.features(a, b)
    assert f["cont_dst_in_src"] > 0.95
    assert 0.4 <= f["cont_src_in_dst"] <= 0.55
    assert f["jaccard"] == pytest.approx(f["cont_src_in_dst"], abs=0.05)
    assert f["delay_hours"] == pytest.approx(2.5)
    assert f["title_sim"] == pytest.approx(1.0)


def test_identical_and_unrelated():
    a = _art("a", "vtv", LONG, "2026-12-09T12:00:00+00:00")
    b = _art("b", "vov", LONG, "2026-12-09T13:00:00+00:00")
    f = pf.features(a, b)
    assert f["jaccard"] == 1.0 and f["shared_sents"] == 5 and f["num_overlap"] == 1.0
    assert f["cosine"] == pytest.approx(1.0, abs=1e-6)
    c = _art("c", "vov", "Đội tuyển bóng đá nữ Việt Nam giữ vững vị trí số một Đông Nam Á sau trận thắng "
             "đậm trước Thái Lan với tỷ số 3-0 tại sân Mỹ Đình.", "2026-12-09T13:00:00+00:00")
    f = pf.features(a, c)
    assert f["jaccard"] == 0 and f["cont_dst_in_src"] == 0 and f["shared_sents"] == 0
    assert f["quote_overlap"] is None


def test_quote_overlap_and_credits():
    q = "“Chúng tôi sẽ khẩn trương khắc phục toàn bộ các vi phạm đã được chỉ ra”"
    a = _art("a", "vtv", LONG + " Ông A nói: " + q, "2026-12-09T12:00:00+00:00",
             credits=[{"target_id": "ttxvn", "target_kind": "external"}])
    b = _art("b", "vov", "Ông A khẳng định: " + q + " trong cuộc họp.", "2026-12-09T13:00:00+00:00",
             credits=[{"target_id": "vtv", "target_kind": "outlet"},
                      {"target_id": "ttxvn", "target_kind": "external"}])
    f = pf.features(a, b)
    assert f["quote_overlap"] == 1.0
    assert f["credit_match"] == 1 and f["common_credit"] == 1
    # photo credits do not count
    b["credits"] = [{"target_id": "vtv", "target_kind": "photo"}, {"target_id": "ttxvn", "target_kind": "photo"}]
    f = pf.features(a, b)
    assert f["credit_match"] == 0 and f["common_credit"] == 0


def test_cosine_from_vectors():
    import scipy.sparse as sp
    va = sp.csr_matrix([[0.6, 0.8, 0.0]])
    vb = sp.csr_matrix([[0.0, 1.0, 0.0]])
    assert pf.cosine_from_vectors(va, vb) == pytest.approx(0.8)
    a = pf.profile(_art("a", "vtv", LONG, "2026-12-09T12:00:00+00:00"))
    b = pf.profile(_art("b", "vov", LONG, "2026-12-09T13:00:00+00:00"))
    assert pf.features(a, b, va=va, vb=vb)["cosine"] == pytest.approx(0.8)


# ============================================================== dedup
def test_find_duplicates_same_and_cross_outlet():
    other = ("Giá vàng thế giới tăng lên mức cao nhất trong hơn hai tuần trong phiên giao dịch ngày 5/11 "
             "tại thị trường châu Á nhờ đồng USD suy yếu và lợi suất trái phiếu giảm mạnh. ") * 2
    df = pd.DataFrame([
        {"url": "z1", "outlet": "znews", "title": "x", "body": LONG, "published_at": "2026-12-09T01:00:00+00:00"},
        {"url": "z2", "outlet": "znews", "title": "x", "body": LONG + " Thêm một câu.",
         "published_at": "2026-12-09T03:00:00+00:00"},
        {"url": "z3", "outlet": "znews", "title": "x", "body": LONG, "published_at": "2026-12-30T03:00:00+00:00"},
        {"url": "v1", "outlet": "vov", "title": "x", "body": LONG, "published_at": "2026-12-09T05:00:00+00:00"},
        {"url": "o1", "outlet": "znews", "title": "y", "body": other, "published_at": "2026-12-09T05:00:00+00:00"},
    ])
    dup_map, cross = clean_dedup.find_duplicates(df, verbose=False)
    assert dup_map == {"z2": "z1"}                 # z3 is > 7 days later, v1 is another outlet
    assert {(a, b) for a, b, *_ in cross} >= {("z1", "v1"), ("z2", "v1")}


# ============================================================== integration on fixtures
needs_fixtures = pytest.mark.skipif(not os.path.exists(FIXTURES), reason="fixtures missing")


@needs_fixtures
def test_pipeline_on_fixtures(tmp_path):
    py = sys.executable
    dbp = str(tmp_path / "t.db")
    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "analysis"))
    subprocess.run([py, os.path.join(ROOT, "data/fixtures/build_test_db.py"), "--out", dbp], check=True, env=env)
    for script in ("extract_credits.py", "clean_dedup.py", "make_pairs_v2.py"):
        subprocess.run([py, os.path.join(ROOT, "analysis", script), "--db", dbp], check=True, env=env,
                       capture_output=True)
    db = sqlite3.connect(dbp)
    assert db.execute("SELECT COUNT(*) FROM credits WHERE target_kind IN ('outlet','external')").fetchone()[0] >= 20
    assert db.execute("SELECT COUNT(*) FROM articles WHERE is_dup=1").fetchone()[0] == 1
    n_pairs = db.execute("SELECT COUNT(*) FROM pairs").fetchone()[0]
    assert n_pairs >= 50
    assert db.execute("SELECT COUNT(*) FROM pairs WHERE cosine IS NULL").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM pairs WHERE origin='v2'").fetchone()[0] == n_pairs - 1
    assert db.execute("SELECT origin FROM pairs WHERE pair_id=1").fetchone()[0] == "legacy"
    # src is always the earlier article
    bad = db.execute("SELECT COUNT(*) FROM pairs p JOIN articles a ON a.url=p.src_url JOIN articles b "
                     "ON b.url=p.dst_url WHERE a.published_at > b.published_at").fetchone()[0]
    assert bad == 0
    n_story = db.execute("SELECT COUNT(DISTINCT story_id) FROM stories").fetchone()[0]
    assert n_story >= 8
    # every story spans >= 2 outlets
    assert db.execute("SELECT MIN(n) FROM (SELECT COUNT(DISTINCT a.outlet) n FROM stories s JOIN articles a "
                      "USING(url) GROUP BY story_id)").fetchone()[0] >= 2
    # re-run: pair_ids stable, NULL-feature legacy pair filled
    before = dict(db.execute("SELECT src_url || '|' || dst_url, pair_id FROM pairs"))
    urls = [r[0] for r in db.execute("SELECT url FROM articles WHERE outlet IN ('vtv','znews') AND is_dup=0 "
                                     "ORDER BY published_at LIMIT 2")]
    db.execute("INSERT INTO labels(pair_id, annotator, label) VALUES (1, 'human:test', 'same_event')")
    db.execute("INSERT INTO pairs(src_url, dst_url, origin) VALUES (?,?, 'legacy')", urls)
    db.commit()
    db.close()
    subprocess.run([py, os.path.join(ROOT, "analysis", "make_pairs_v2.py"), "--db", dbp], check=True, env=env,
                   capture_output=True)
    db = sqlite3.connect(dbp)
    after = dict(db.execute("SELECT src_url || '|' || dst_url, pair_id FROM pairs"))
    assert all(after[k] == v for k, v in before.items())
    row = db.execute("SELECT cosine, jaccard, origin FROM pairs WHERE src_url=? AND dst_url=?", urls).fetchone()
    assert row[0] is not None and row[1] is not None and row[2] == "legacy"


@needs_fixtures
def test_fixture_credit_precision():
    """All text credits on the fixtures were checked by hand (see report); guard against regressions."""
    ex_ = Extractor(Resolver())
    found = set()
    for line in open(FIXTURES, encoding="utf-8"):
        art = json.loads(line)
        for c in ex_.extract(art):
            if c["target_kind"] != "photo":
                found.add((art["outlet"], c["target_id"]))
    must = {("tuoitre", "afp"), ("vietnamnet", "cnbc"), ("vnexpress", "ap"), ("znews", "chinhphu"),
            ("thanhnien", "kyodo"), ("vietnamplus", "yonhap"), ("znews", "tienphong")}
    assert must <= found
    assert ("vov", "bộ") not in found
