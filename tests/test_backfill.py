"""Tests for analysis/backfill_sitemap.py and analysis/import_legacy.py (no network)."""
import os
import sqlite3
import sys
from datetime import date

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "analysis"))

import backfill_sitemap as bf  # noqa: E402
import db as dbmod  # noqa: E402
import import_legacy as il  # noqa: E402


@pytest.fixture(scope="module")
def cfg():
    return bf.load_config(os.path.join(ROOT, "config", "outlets.yaml"))


# ------------------------------------------------------------------ config
def test_config_outlets(cfg):
    ids = [o["id"] for o in bf.crawled_outlets(cfg)]
    assert sorted(ids) == sorted(["tuoitre", "thanhnien", "dantri", "vietnamnet", "znews", "vtv", "vov",
                                  "vietnamplus", "vnexpress"])
    kinds = {o["id"]: o["kind"] for o in cfg["outlets"]}
    assert kinds["ttxvn"] == "wire" and kinds["chinhphu"] == "gov" and kinds["reuters"] == "foreign"
    assert cfg["_start"] == date(2026, 11, 9) and cfg["_end"] == date(2026, 12, 7)
    assert "@" not in cfg["user_agent"]


def test_period_bounds(cfg):
    lo, hi = bf.period_bounds_utc(cfg)
    assert lo.isoformat() == "2026-11-08T17:00:00+00:00"
    assert hi.isoformat() == "2026-12-07T17:00:00+00:00"


# ------------------------------------------------------------------ URLs
@pytest.mark.parametrize("raw,expected", [
    ("https://tuoitre.vn/abc-123.htm?utm_source=x#top", "https://tuoitre.vn/abc-123.htm"),
    ("  http://VietnamNet.vn/a-b-2580482.html  ", "https://vietnamnet.vn/a-b-2580482.html"),
    ("https://znews.vn/x-post1.html?a=1&amp;b=2", "https://znews.vn/x-post1.html"),
    ("<![CDATA[https://vov.vn/the-gioi/x-post1.vov]]>", "https://vov.vn/the-gioi/x-post1.vov"),
    ("https://www.vietnamplus.vn:443/x-post9.vnp", "https://www.vietnamplus.vn/x-post9.vnp"),
])
def test_normalize_url(raw, expected):
    assert bf.normalize_url(raw) == expected


@pytest.mark.parametrize("url,media", [
    ("https://dantri.com.vn/video/abc-2026.htm", True),
    ("https://vtv.vn/video/thoi-su-19h-100261105.htm", True),
    ("https://znews.vn/clip-video-hai-xe-post1.html", True),
    ("https://vietnamnet.vn/media/anh-dep-2580.html", True),
    ("https://vov.vn/podcast/ban-tin-post1.vov", True),
    ("https://thanhnien.vn/emagazine/chuyen-dai-185.htm", True),
    ("https://www.vietnamplus.vn/infographic/gia-vang-post1.vnp", True),
    ("https://tuoitre.vn/quan-chuc-iran-tham-nga-100261105230147866.htm", False),
    ("https://vnexpress.net/ha-noi-mua-lon-5142379.html", False),
    ("https://dantri.com.vn/the-thao/videotape-ky-luc-2026.htm", False),  # 'video' inside a word
])
def test_is_media_url(cfg, url, media):
    assert bf.is_media_url(url, cfg["_skip_re"]) is media
    assert bf.is_media_url(url) is media  # default pattern agrees


def test_section_from_url():
    assert bf.section_from_url("https://dantri.com.vn/the-gioi/abc.htm") == "the-gioi"
    assert bf.section_from_url("https://tuoitre.vn/abc-123.htm") is None


# ------------------------------------------------------------------ publish time
@pytest.mark.parametrize("raw,expected", [
    ("2026-11-18T10:20:30+07:00", "2026-11-18T03:20:30+00:00"),        # tuoitre / thanhnien
    ("2026-11-18T10:20:30+0700", "2026-11-18T03:20:30+00:00"),         # no colon
    ("2026-11-18T10:20:30.000+07:00", "2026-11-18T03:20:30+00:00"),    # vietnamnet / ms
    ("2026-11-18T10:20:30&#x2B;07:00", "2026-11-18T03:20:30+00:00"),   # HTML-escaped plus
    ("2026-11-18T10:20:30&#43;07:00", "2026-11-18T03:20:30+00:00"),
    ("2026-11-18T10:20:30", "2026-11-18T03:20:30+00:00"),              # no tz -> UTC+7
    ("2026-11-18 10:20:30", "2026-11-18T03:20:30+00:00"),
    ("2026-11-18T10:20", "2026-11-18T03:20:00+00:00"),
    ("2026-11-18T03:20:30Z", "2026-11-18T03:20:30+00:00"),
    ("2026-11-18T03:20:30.1234567Z", "2026-11-18T03:20:30+00:00"),     # .NET 7-digit fraction
    ("2026-11-18T10:20:30+07", "2026-11-18T03:20:30+00:00"),
    ("2026-11-18T05:20:30-05:00", "2026-11-18T10:20:30+00:00"),
    ("2026-11-18T03:20:30 GMT", "2026-11-18T03:20:30+00:00"),
    ("18/11/2026 10:20:30", "2026-11-18T03:20:30+00:00"),
    ("18/11/2026 10:20 (GMT+7)", "2026-11-18T03:20:00+00:00"),
    ("2026/11/18 10:20:30", "2026-11-18T03:20:30+00:00"),
    ("2026-11-09", "2026-11-08T17:00:00+00:00"),                       # date only = local midnight
    ("2026-11-09T00:00:00+07:00", "2026-11-08T17:00:00+00:00"),
    ("2026-11-21T03:00:00+00:00", "2026-11-21T03:00:00+00:00"),        # legacy crawler format
])
def test_parse_pub_time(raw, expected):
    assert bf.parse_pub_time(raw) == expected


@pytest.mark.parametrize("raw", [None, "", "   ", "not a date", "Thứ Ba, 18/13/2026", "0001-01-01T00:00:00"])
def test_parse_pub_time_bad(raw):
    assert bf.parse_pub_time(raw) is None


def _page(head, body="<p>x</p>"):
    return f"<html><head>{head}</head><body>{body}</body></html>"


@pytest.mark.parametrize("head,expected,how", [
    ('<meta property="article:published_time" content="2026-11-18T10:20:30+07:00">',
     "2026-11-18T03:20:30+00:00", "article:published_time"),
    ('<meta property="article:published_time" content="2026-11-18T10:20:30&#x2B;07:00" />',
     "2026-11-18T03:20:30+00:00", "article:published_time"),
    ('<meta name="article:published_time" content="2026-11-18T10:20:30" />',
     "2026-11-18T03:20:30+00:00", "article:published_time"),
    ('<script type="application/ld+json">{"@context":"https://schema.org","@type":"NewsArticle",'
     '"headline":"x","datePublished":"2026-11-18T10:20:30+07:00"}</script>',
     "2026-11-18T03:20:30+00:00", "jsonld"),
    ('<script type="application/ld+json">[{"@type":"BreadcrumbList"},{"@graph":[{"@type":"NewsArticle",'
     '"datePublished":"2026-11-18T10:20:30.000+07:00"}]}]</script>',
     "2026-11-18T03:20:30+00:00", "jsonld"),
    ('<script type="application/ld+json">{"datePublished": "2026-11-18T10:20:30+07:00", bad json,}</script>',
     "2026-11-18T03:20:30+00:00", "jsonld"),
    ('<meta itemprop="datePublished" content="2026-11-18T10:20:30+07:00">',
     "2026-11-18T03:20:30+00:00", "itemprop"),
    ('<meta name="PublishDate" content="18/11/2026 10:20:30">', "2026-11-18T03:20:30+00:00", "publishdate"),
    ('<meta name="pubdate" content="2026-11-18T10:20:30+07:00">', "2026-11-18T03:20:30+00:00", "pubdate"),
])
def test_extract_pub_time(head, expected, how):
    assert bf.extract_pub_time(_page(head)) == (expected, how)


def test_extract_pub_time_priority_and_missing():
    head = ('<meta property="article:published_time" content="2026-11-18T10:00:00+07:00">'
            '<script type="application/ld+json">{"datePublished":"2026-11-19T10:00:00+07:00"}</script>')
    assert bf.extract_pub_time(_page(head))[0] == "2026-11-18T03:00:00+00:00"
    assert bf.extract_pub_time(_page('<meta property="article:modified_time" content="2026-11-18">')) == (None, None)
    # time element with itemprop
    html = _page("", '<time itemprop="datePublished" datetime="2026-11-18T10:20:30+07:00">18/11</time>')
    assert bf.extract_pub_time(html) == ("2026-11-18T03:20:30+00:00", "itemprop")


# ------------------------------------------------------------------ lead / tail
def test_split_lead_tail():
    body = "P1\n\nP2\n  \nP3\nP4\nP5"
    assert bf.split_lead_tail(body) == ("P1\nP2", "P4\nP5")
    assert bf.split_lead_tail("only one") == ("only one", "only one")
    assert bf.split_lead_tail("A\nB") == ("A\nB", "A\nB")
    assert bf.split_lead_tail("A\nB\nC") == ("A\nB", "B\nC")
    assert bf.split_lead_tail("") == (None, None)
    assert bf.split_lead_tail(None) == (None, None)
    assert bf.split_lead_tail("\n \n") == (None, None)


def test_extract_article_offline():
    paras = "".join(f"<p>Đoạn văn số {i} của bài báo thử nghiệm, có đủ chữ để trafilatura giữ lại nội dung "
                    f"chính của trang tin này.</p>" for i in range(1, 7))
    html = ('<html><head><title>T fallback</title><meta property="og:title" content="Tiêu đề &amp; thử">'
            '<meta name="description" content="Sapo bài">'
            '<meta property="article:section" content="Thời sự">'
            '<meta property="article:published_time" content="2026-11-20T08:00:00+07:00"></head>'
            f'<body><nav>menu</nav><article><h1>Tiêu đề</h1>{paras}</article><footer>f</footer></body></html>')
    f = bf.extract_article(html, "https://tuoitre.vn/x-1.htm")
    assert f["title"] == "Tiêu đề & thử" and f["summary"] == "Sapo bài" and f["section"] == "Thời sự"
    assert f["published_at"] == "2026-11-20T01:00:00+00:00"
    assert f["body"] and "Đoạn văn số 1" in f["body"]
    assert f["lead"].split("\n")[0].startswith("Đoạn văn số 1")
    assert f["tail"].split("\n")[-1].startswith("Đoạn văn số 6")


# ------------------------------------------------------------------ sitemaps
def test_parse_sitemap():
    xml = """<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
      xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">
      <url><loc>https://a.vn/x-1.htm?x=1&amp;y=2</loc><lastmod>2026-11-20T10:00:00+07:00</lastmod></url>
      <url><loc><![CDATA[https://a.vn/y-2.htm]]></loc><news:news><news:publication_date>2026-11-21
      </news:publication_date></news:news></url>
      <url><loc>https://a.vn/z-3.htm</loc></url></urlset>"""
    assert bf.parse_sitemap(xml) == [("https://a.vn/x-1.htm?x=1&y=2", "2026-11-20T10:00:00+07:00"),
                                     ("https://a.vn/y-2.htm", "2026-11-21"), ("https://a.vn/z-3.htm", "")]
    idx = "<sitemapindex><sitemap><loc>https://a.vn/s-1.xml</loc><lastmod>2026-12-01</lastmod></sitemap></sitemapindex>"
    assert bf.parse_sitemap(idx) == [("https://a.vn/s-1.xml", "2026-12-01")]


def test_expand_templates():
    lo, hi = date(2026, 11, 8), date(2026, 12, 8)
    b = bf.expand_templates({"per": "bucket", "templates": ["https://t/{yyyy}-{m}-{a}-{b}.xml"]}, lo, hi)
    assert b[0] == "https://t/2026-11-6-10.xml" and b[-1] == "https://t/2026-12-6-10.xml"
    assert "https://t/2026-11-26-30.xml" in b and "https://t/2026-12-26-31.xml" not in b
    assert "https://t/2026-11-1-5.xml" not in b and len(b) == 7
    m = bf.expand_templates({"per": "month", "templates": ["https://t/{yyyy}-{mm}-01|{m}"]}, lo, hi)
    assert m == ["https://t/2026-11-01|11", "https://t/2026-12-01|12"]
    d = bf.expand_templates({"per": "day", "templates": ["https://t/{yyyy}{mm}{dd}"]}, lo, hi)
    assert d[0] == "https://t/20261108" and d[-1] == "https://t/20261208" and len(d) == 31


def test_lastmod_filter(cfg):
    o = next(x for x in cfg["outlets"] if x["id"] == "thanhnien")
    dsc = bf.Discoverer(cfg, o, client=None)
    assert bf._lastmod_ok("2026-12-06T10:00:00+07:00", dsc.lm_lo, dsc.lm_hi)   # late update kept
    assert bf._lastmod_ok("2026-11-08T10:00:00+07:00", dsc.lm_lo, dsc.lm_hi)   # 1-day margin
    assert not bf._lastmod_ok("2026-11-06T10:00:00+07:00", dsc.lm_lo, dsc.lm_hi)
    assert bf._lastmod_ok("", dsc.lm_lo, dsc.lm_hi)
    assert dsc.keep_url("https://thanhnien.vn/abc-185261105.htm")
    assert not dsc.keep_url("https://other.vn/abc-185261105.htm")
    assert not dsc.keep_url("https://thanhnien.vn/video/abc.htm")
    t = next(x for x in cfg["outlets"] if x["id"] == "tuoitre")
    assert not bf.Discoverer(cfg, t, client=None).keep_url("https://tuoitre.vn/nld/abc-1.htm")
    v = next(x for x in cfg["outlets"] if x["id"] == "vietnamplus")
    assert bf.Discoverer(cfg, v, client=None).keep_url("https://www.vietnamplus.vn/abc-post1.vnp")


def test_fetch_one_period_filter(cfg, monkeypatch):
    """fetch_one marks out-of-period articles 'skipped', short bodies 'empty'."""
    lo, hi = bf.period_bounds_utc(cfg)

    class R:
        def __init__(self, text):
            self.text, self.status_code, self.url, self.headers = text, 200, "https://a.vn/x-1.htm", {}

    class C:
        def __init__(self, text):
            self.text = text

        def allowed(self, url):
            return True

        def get(self, url):
            return R(self.text)

    long = "".join(f"<p>Đoạn {i}: nội dung đủ dài để vượt ngưỡng hai trăm ký tự của bộ lọc rỗng trong "
                   f"trình thu thập.</p>" for i in range(6))
    page = lambda t, body: (f'<html><head><meta property="article:published_time" content="{t}"></head>'  # noqa
                            f'<body><article>{body}</article></body></html>')
    st, f, _ = bf.fetch_one(C(page("2026-11-20T10:00:00+07:00", long)), "https://a.vn/x-1.htm", cfg, lo, hi)
    assert st == "ok" and f["published_at"] == "2026-11-20T03:00:00+00:00"
    st, f, _ = bf.fetch_one(C(page("2026-11-08T23:59:00+07:00", long)), "https://a.vn/x-1.htm", cfg, lo, hi)
    assert st == "skipped" and f["body"] is None
    st, f, _ = bf.fetch_one(C(page("2026-12-08T00:00:00+07:00", long)), "https://a.vn/x-1.htm", cfg, lo, hi)
    assert st == "skipped"
    st, f, _ = bf.fetch_one(C(page("2026-12-07T23:59:00+07:00", "<p>ngắn</p>")), "https://a.vn/x-1.htm",
                            cfg, lo, hi)
    assert st == "empty"


# ------------------------------------------------------------------ legacy import
def _make_old_db(path):
    db = sqlite3.connect(path)
    db.execute("""CREATE TABLE articles(url TEXT PRIMARY KEY, outlet TEXT, feed TEXT, title TEXT, summary TEXT,
        published_at TEXT, first_seen_at TEXT, body TEXT, fetched_at TEXT,
        fetch_status TEXT DEFAULT 'pending', attempts INTEGER DEFAULT 0)""")
    body = "\n".join(f"Đoạn {i} " + "nội dung " * 20 for i in range(5))
    rows = [
        # new article, with RSS time
        ("https://vnexpress.net/a-5147001.html?utm=rss", "vnexpress", "f", "Tin A", "<p>Sapo &amp; A</p>",
         "2026-11-21T03:00:00+00:00", "2026-11-21T03:05:00+00:00", body, "2026-11-21T03:06:00+00:00", "ok", 1),
        # exists in new DB with a meta time -> must not be overwritten
        ("https://tuoitre.vn/b-1002611.htm", "tuoitre", "f", "Tin B legacy", "", "",
         "2026-11-21T01:00:00+00:00", body, "2026-11-21T01:01:00+00:00", "ok", 1),
        # exists in new DB as pending sitemap row -> fill fields, stay pending
        ("http://thanhnien.vn/c-1852611.htm", "thanhnien", "f", "Tin C", "S", "2026-11-22T00:00:00+00:00",
         "2026-11-22T00:10:00+00:00", body, "2026-11-22T00:11:00+00:00", "ok", 1),
        # empty body
        ("https://dantri.com.vn/d-2026.htm", "dantri", "f", "Tin D", "", "", "2026-11-22T00:00:00+00:00",
         None, None, "pending", 0),
        # media URL -> skipped
        ("https://vietnamnet.vn/video/e-1.html", "vietnamnet", "f", "Video", "", "", "2026-11-22T00:00:00+00:00",
         None, None, "pending", 0),
    ]
    db.executemany("INSERT INTO articles VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    db.commit()
    db.close()


def test_import_legacy(tmp_path, cfg):
    old = tmp_path / "news.db"
    _make_old_db(str(old))
    new = dbmod.connect(str(tmp_path / "news_v2.db"))
    new.execute("INSERT INTO articles(url,outlet,title,published_at,published_at_source,first_seen_at,"
                "fetch_status,source) VALUES ('https://tuoitre.vn/b-1002611.htm','tuoitre','Tin B meta',"
                "'2026-11-21T00:30:00+00:00','meta','2026-12-10T00:00:00+00:00','ok','sitemap')")
    new.execute("INSERT INTO articles(url,outlet,first_seen_at,fetch_status,source,sitemap_lastmod) VALUES "
                "('https://thanhnien.vn/c-1852611.htm','thanhnien','2026-12-10T00:00:00+00:00','pending',"
                "'sitemap','2026-11-22T07:00+07:00')")
    new.commit()
    st = il.import_legacy(str(old), new, cfg)
    assert st == dict(read=5, inserted=2, merged_meta=1, merged_other=1, skipped_media=1)
    q = lambda url: new.execute("SELECT * FROM articles WHERE url=?", (url,)).fetchone()  # noqa
    cols = [d[1] for d in new.execute("PRAGMA table_info(articles)")]
    a = dict(zip(cols, q("https://vnexpress.net/a-5147001.html")))
    assert a["source"] == "legacy" and a["published_at_source"] == "rss"
    assert a["published_at"] == "2026-11-21T03:00:00+00:00" and a["fetch_status"] == "ok"
    assert a["summary"] == "Sapo & A" and a["lead"].startswith("Đoạn 0") and a["tail"].startswith("Đoạn 3")
    b = dict(zip(cols, q("https://tuoitre.vn/b-1002611.htm")))
    assert b["title"] == "Tin B meta" and b["published_at_source"] == "meta"
    assert b["published_at"] == "2026-11-21T00:30:00+00:00" and b["source"] == "sitemap"
    assert b["first_seen_at"] == "2026-11-21T01:00:00+00:00"          # earlier legacy sighting kept
    c = dict(zip(cols, q("https://thanhnien.vn/c-1852611.htm")))
    assert c["fetch_status"] == "pending" and c["title"] == "Tin C" and c["published_at_source"] == "rss"
    assert c["sitemap_lastmod"] == "2026-11-22T07:00+07:00"
    d = dict(zip(cols, q("https://dantri.com.vn/d-2026.htm")))
    assert d["fetch_status"] == "pending" and d["published_at"] is None and d["published_at_source"] is None
    assert q("https://vietnamnet.vn/video/e-1.html") is None
    assert new.execute("SELECT COUNT(*) FROM outlets").fetchone()[0] >= 18
    # idempotent
    st2 = il.import_legacy(str(old), new, cfg)
    assert st2["inserted"] == 0
    new.close()


def test_vov_tight_lastmod_window(cfg):
    o = next(x for x in cfg["outlets"] if x["id"] == "vov")
    dsc = bf.Discoverer(cfg, o, client=None)
    assert bf._lastmod_ok("2026-11-09T00:00:00+07:00", dsc.lm_lo, dsc.lm_hi)
    assert bf._lastmod_ok("2026-12-07T23:59:00+07:00", dsc.lm_lo, dsc.lm_hi)
    assert not bf._lastmod_ok("2026-11-08T23:59:00+07:00", dsc.lm_lo, dsc.lm_hi)
    assert not bf._lastmod_ok("2026-12-08T00:00:00+07:00", dsc.lm_lo, dsc.lm_hi)


def test_vnexpress_location_stamp():
    paras = "".join(f"<p>Đoạn {i} của bài báo có đủ độ dài để được trích xuất bởi thư viện trafilatura nhé.</p>"
                    for i in range(2, 6))
    html = ('<html><head><meta property="og:title" content="T"></head><body><article class="fck_detail">'
            '<p class="description"><span class="location-stamp">Gia Lai</span>Bốn học sinh lớp 6 tắm biển '
            'bị sóng cuốn ra xa, một em tử vong và đây là đoạn mở đầu của bài.</p>'
            f'{paras}</article></body></html>')
    f = bf.extract_article(html, "https://vnexpress.net/x-5150000.html")
    assert "Gia Lai - Bốn học sinh" in f["body"]


def test_vnexpress_items():
    html = ('<article class="item-news item-news-common thumb-left " data-offset="1"><h3 class="title-news">'
            '<a href="https://vnexpress.net/ha-noi-mua-lon-5142379.html" title="x">x</a></h3></article>'
            '<article class="item-news full-thumb"><a href="https://vnexpress.net/b-5142000.html?utm=1">b</a>'
            '</article><article class="item-news"><a href="\'+articleData[\'share_url\']+\'">t</a></article>')
    o = {"id": "vnexpress", "domain": "vnexpress.net", "discovery": {"type": "vnexpress_listing"}}
    d = bf.Discoverer(bf.load_config(os.path.join(ROOT, "config", "outlets.yaml")), o, client=None)
    assert d._vnx_items(html) == [("https://vnexpress.net/ha-noi-mua-lon-5142379.html", 5142379),
                                  ("https://vnexpress.net/b-5142000.html", 5142000)]


def _fake_extract(precision_text, recall_text):
    def fake(html, url=None, favor_precision=False, favor_recall=False, **kw):
        assert kw.get("include_comments") is False and kw.get("include_tables") is False
        return recall_text if favor_recall else precision_text
    return fake


def test_tail_adds_short_recall_lines_after_body(monkeypatch):
    import trafilatura
    prec = "P1 mở đầu\nP2 thân bài\nP3 thân bài\nP4 kết bài."
    long_teaser = "VOV.VN - " + "tin liên quan rất dài " * 20
    rec = "P1 mở đầu\nP2 thân bài\nP3 thân bài\nP4 kết bài.\n\nTheo Reuters\nNguồn: AFP\nThêm dòng\n" + long_teaser
    monkeypatch.setattr(trafilatura, "extract", _fake_extract(prec, rec))
    f = bf.extract_article("<html><head><title>T</title></head><body></body></html>", "https://a.vn/x-1.htm")
    assert f["body"] == prec and f["lead"] == "P1 mở đầu\nP2 thân bài"   # body/lead: precision only
    assert f["tail"] == "P3 thân bài\nP4 kết bài.\nTheo Reuters\nNguồn: AFP"  # max 2 extra, short only


def test_tail_ignores_recall_teasers_and_unanchored_text(monkeypatch):
    import trafilatura
    prec = "P1\nP2\nP3"
    monkeypatch.setattr(trafilatura, "extract", _fake_extract(prec, "P1\nP2\nP3\n" + "x" * 300 + "\nTheo AP"))
    assert bf.extract_article("<html><body></body></html>", "https://a.vn/x-1.htm")["tail"] == "P2\nP3"
    monkeypatch.setattr(trafilatura, "extract", _fake_extract(prec, "khác hẳn\nTheo AP"))  # no anchor
    assert bf.extract_article("<html><body></body></html>", "https://a.vn/x-1.htm")["tail"] == "P2\nP3"
    monkeypatch.setattr(trafilatura, "extract", _fake_extract(prec, None))                 # recall empty
    assert bf.extract_article("<html><body></body></html>", "https://a.vn/x-1.htm")["tail"] == "P2\nP3"


def test_tail_credit_elements(monkeypatch):
    import trafilatura
    monkeypatch.setattr(trafilatura, "extract", _fake_extract("P1\nP2\nP3", None))
    html = ('<html><body><article><p>P1</p></article><span class="author cms-author">Thùy Dương</span>'
            '<div class="article__source"><div class="source"><span class="name">(TTXVN/Vietnam+)</span></div></div>'
            '<div class="row google-source-row">Mời quý độc giả theo dõi VOV.VN trên Google</div>'
            '<div class="google-source-mock-item">V VOV vov.vn ✓</div>'
            '<aside><div class="author">Tác giả khác</div></aside></body></html>')
    assert bf.extract_article(html, "https://www.vietnamplus.vn/x-post1.vnp")["tail"] == \
        "P2\nP3\nThùy Dương\n(TTXVN/Vietnam+)"
