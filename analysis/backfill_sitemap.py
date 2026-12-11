"""Polite backfill crawler for the Phase B dataset.

Discovers article URLs of the study period from sitemaps (or VnExpress day listings), then
downloads and extracts each article. Settings live in config/outlets.yaml; schema in
docs/DATA_CONTRACT.md.

Usage (from the repository root):
    python analysis/backfill_sitemap.py discover [--outlets a,b] [--from 2026-11-20 --to 2026-11-21]
    python analysis/backfill_sitemap.py fetch    [--outlets a,b] [--max-per-outlet N] [--order random]
    python analysis/backfill_sitemap.py stats
All commands accept --db PATH (default data/news_v2.db) and --config PATH.

Politeness: robots.txt is read with our User-Agent before any request; one worker thread per
domain; requests to the same domain are strictly sequential with max(delay_seconds, robots
Crawl-delay) between them. `fetch` is resumable (only rows with fetch_status='pending' and
attempts < max_attempts are processed) and every row is committed immediately, so Ctrl-C is safe.
"""
import argparse
import calendar
import html as htmlmod
import json
import logging
import os
import re
import signal
import sqlite3
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from urllib import robotparser
from urllib.parse import urlsplit, urlunsplit

import requests
import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db as dbmod  # noqa: E402  (analysis/db.py)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join(ROOT, "config", "outlets.yaml")
log = logging.getLogger("backfill")
LOCK_RETRIES = 60  # x (10 s pause + 60 s sqlite timeout) before a fetch worker gives up on a locked DB


# ----------------------------------------------------------------------------- config
def load_config(path=DEFAULT_CONFIG):
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    p = cfg["period"]
    cfg["_start"] = _as_date(p["start"])
    cfg["_end"] = _as_date(p["end"])
    cfg["_tz"] = timezone(timedelta(hours=cfg.get("tz_offset_hours", 7)))
    cfg["_skip_re"] = re.compile("|".join(re.escape(s) for s in cfg.get("skip_url_patterns", [])) or "$^")
    return cfg


def _as_date(x):
    return x if isinstance(x, date) else date.fromisoformat(str(x))


def crawled_outlets(cfg, only=None):
    out = [o for o in cfg["outlets"] if o.get("kind") == "outlet" and o.get("discovery")]
    if only:
        want = set(only)
        unknown = want - {o["id"] for o in out}
        if unknown:
            raise SystemExit(f"unknown outlet ids: {sorted(unknown)}")
        out = [o for o in out if o["id"] in want]
    return out


def period_bounds_utc(cfg, start=None, end=None):
    """[start 00:00 local, (end+1) 00:00 local) as aware UTC datetimes."""
    tz = cfg["_tz"]
    s = start or cfg["_start"]
    e = end or cfg["_end"]
    lo = datetime(s.year, s.month, s.day, tzinfo=tz).astimezone(timezone.utc)
    hi = (datetime(e.year, e.month, e.day, tzinfo=tz) + timedelta(days=1)).astimezone(timezone.utc)
    return lo, hi


def sync_outlets(db, cfg):
    for o in cfg["outlets"]:
        db.execute("INSERT OR REPLACE INTO outlets(outlet_id,name,domain,owner_group,kind) VALUES (?,?,?,?,?)",
                   (o["id"], o.get("name"), o.get("domain"), o.get("owner_group"), o.get("kind", "outlet")))
    db.commit()


# ----------------------------------------------------------------------------- pure helpers
def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def normalize_url(url):
    """Strip query string and fragment, unescape &amp;, lowercase host, force https."""
    if not url:
        return url
    u = htmlmod.unescape(url.strip())
    if u.startswith("<![CDATA["):
        u = u[9:].rstrip("]>").strip()
    p = urlsplit(u)
    scheme = "https" if p.scheme in ("http", "https", "") else p.scheme
    host = p.netloc.lower()
    if host.endswith(":443") or host.endswith(":80"):
        host = host.rsplit(":", 1)[0]
    return urlunsplit((scheme, host, p.path or "/", "", ""))


def is_media_url(url, skip_re=None):
    """True for video / photo / podcast / e-magazine / infographic pages."""
    path = urlsplit(url).path.lower()
    if skip_re is None:
        skip_re = re.compile(r"/videos?/|-video-|/video-|/media/|/multimedia/|/podcasts?/|/e-?magazine/"
                             r"|/infographics?/|/photo/|/longform/|/interactive/")
    return bool(skip_re.search(path))


_TZ_RE = re.compile(r"(Z|[+-]\d{2}(?::?\d{2})?)$")


def parse_pub_time(s, default_offset_hours=7):
    """Parse the many date formats found in meta tags / sitemaps; return UTC ISO string or None.

    Accepts ISO 8601 with "+07:00", "+0700", "+07", "Z", fractions (1-9 digits), an HTML-escaped
    plus sign ("&#x2B;07:00"), a space instead of "T", no timezone (assumed UTC+7), date only,
    "dd/mm/yyyy HH:MM[:SS]" and "yyyy/mm/dd HH:MM[:SS]", trailing "GMT"/"UTC".
    """
    if s is None:
        return None
    s = htmlmod.unescape(str(s)).replace("\u00a0", " ").strip()
    if not s:
        return None
    m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})(?:[ T,]+(\d{1,2}):(\d{2})(?::(\d{2}))?)?(.*)$", s)
    if m:
        d, mo, y, hh, mi, ss, rest = m.groups()
        s = f"{y}-{int(mo):02d}-{int(d):02d}T{int(hh or 0):02d}:{mi or '00'}:{ss or '00'}{rest}"
    m = re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})(.*)$", s)
    if m:
        y, mo, d, rest = m.groups()
        s = f"{y}-{int(mo):02d}-{int(d):02d}{rest}"
    s = re.sub(r"\s*\(?(?:GMT|UTC)\s*([+-])(\d{1,2})\)?$",
               lambda g: f"{g.group(1)}{int(g.group(2)):02d}:00", s)  # "(GMT+7)"
    s = re.sub(r"\s*(GMT|UTC)$", "Z", s)
    s = re.sub(r"^(\d{4}-\d{1,2}-\d{1,2})\s+(?=\d)", r"\1T", s)
    s = re.sub(r"\s+", "", s)
    tzpart = ""
    if re.search(r"T\d", s):
        m = _TZ_RE.search(s)
        if m:
            tzpart, s = m.group(1), s[: m.start()]
    s = re.sub(r"(\.\d{1,6})\d*$", r"\1", s)  # at most 6 fractional digits
    try:
        dt = datetime.fromisoformat(s) if "T" in s else datetime.fromisoformat(s[:10])
    except ValueError:
        return None
    if tzpart == "Z":
        dt = dt.replace(tzinfo=timezone.utc)
    elif tzpart:
        sign = 1 if tzpart[0] == "+" else -1
        digits = tzpart[1:].replace(":", "")
        off = timedelta(hours=int(digits[:2]), minutes=int(digits[2:4] or 0))
        dt = dt.replace(tzinfo=timezone(sign * off))
    else:
        dt = dt.replace(tzinfo=timezone(timedelta(hours=default_offset_hours)))
    if not (1990 <= dt.year <= 2100):
        return None
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


_META_PUB_KEYS = [
    ("article:published_time", "property"),
    ("article:published_time", "name"),
    ("article:published_time", "itemprop"),
]
_META_OTHER_KEYS = ["datepublished", "publishdate", "pubdate", "publish-date", "publish_date",
                    "dc.date.issued", "dc.date", "date", "og:published_time", "article:published"]


def _meta_map(tree):
    """{lowercased key: content} from <meta property|name|itemprop=... content=...>."""
    out = {}
    for m in tree.iter("meta"):
        content = m.get("content")
        if content is None:
            continue
        for attr in ("property", "name", "itemprop"):
            k = m.get(attr)
            if k:
                out.setdefault(k.strip().lower(), content.strip())
    return out


def _jsonld_dates(tree, raw_html):
    found = []

    def walk(o):
        if isinstance(o, dict):
            if "datePublished" in o and isinstance(o["datePublished"], str):
                found.append(o["datePublished"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for sc in tree.iter("script"):
        if (sc.get("type") or "").lower() != "application/ld+json":
            continue
        txt = (sc.text or "").strip()
        try:
            walk(json.loads(txt))
        except Exception:
            m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', txt)
            if m:
                found.append(m.group(1))
    if not found:  # scripts the HTML parser could not see (e.g. broken markup)
        m = re.search(r'"datePublished"\s*:\s*"([^"]+)"', raw_html or "")
        if m:
            found.append(m.group(1))
    return found


def _jsonld_section(raw_html):
    m = re.search(r'"articleSection"\s*:\s*(?:\[\s*)?"([^"]+)"', raw_html or "")
    return m.group(1) if m else None


def _parse_html(html):
    from lxml import html as lh
    try:
        return lh.fromstring(html)
    except Exception:
        return None


def extract_pub_time(html, tree=None):
    """Return (utc_iso, how) from an article page, or (None, None)."""
    if tree is None:
        tree = _parse_html(html)
    if tree is None:
        return None, None
    meta = _meta_map(tree)
    v = meta.get("article:published_time")
    if v and parse_pub_time(v):
        return parse_pub_time(v), "article:published_time"
    for d in _jsonld_dates(tree, html):
        if parse_pub_time(d):
            return parse_pub_time(d), "jsonld"
    for el in tree.xpath('//*[@itemprop="datePublished"]'):
        v = el.get("content") or el.get("datetime") or (el.text_content() or "").strip()
        if parse_pub_time(v):
            return parse_pub_time(v), "itemprop"
    for k in _META_OTHER_KEYS:
        if meta.get(k) and parse_pub_time(meta[k]):
            return parse_pub_time(meta[k]), k
    return None, None


# class tokens like "author", "cms-author", "article-author", "article__source", "source", "author-name",
# "byline", "tac-gia", "nguon" (whole tokens only: "google-source-row" does not match)
_CREDIT_TOKEN = re.compile(r"^(?:[a-z0-9]+(?:-|__|_))?(author|source|byline|tacgia|tac-gia|nguon)(?:[-_]name)?$", re.I)
_CREDIT_JUNK = re.compile(r"Google|theo dõi|Mời (quý )?(bạn|độc giả)|Đăng ký|Xem hướng dẫn|Bản quyền|©|×|^[\w.-]+\.(vn|com|net)\W*$", re.I)


def _norm_key(s, n=60):
    return re.sub(r"\s+", " ", s or "").strip().lower()[:n]


def recall_extra(html, precision_paras, url=None, max_extra=2, max_len=120):
    """Short paragraphs that a recall-oriented extraction finds right AFTER the last paragraph of the
    precision extraction (typical place of "(TTXVN/Vietnam+)", "Theo Reuters", "Nguồn: ..." lines).
    Long paragraphs (related-article teasers) end the scan. Returns a list (may be empty)."""
    import trafilatura
    if not precision_paras:
        return []
    try:
        txt = trafilatura.extract(html, url=url, favor_recall=True, include_comments=False,
                                  include_tables=False)
    except Exception:
        return []
    rec = [p.strip() for p in (txt or "").split("\n") if p.strip()]
    key = _norm_key(precision_paras[-1])
    idx = [i for i, p in enumerate(rec) if _norm_key(p) == key]
    if not idx:
        return []
    out = []
    for p in rec[idx[-1] + 1:]:
        if len(p) > max_len or len(out) >= max_extra:
            break
        out.append(p)
    return out


def credit_elements(tree, max_n=2, max_len=120):
    """Short texts of byline / source elements (e.g. VietnamPlus <div class="article__source">)."""
    out = []
    if tree is None:
        return out
    for el in tree.xpath("//*[@class]"):
        if not any(_CREDIT_TOKEN.match(tok) for tok in (el.get("class") or "").split()):
            continue
        if el.xpath("ancestor::nav|ancestor::aside|ancestor::footer|ancestor::header"):
            continue
        t = re.sub(r"\s+", " ", el.text_content() or "").strip()
        if _CREDIT_JUNK.search(t):
            continue
        if 2 <= len(t) <= max_len and t not in out and not any(t in o or o in t for o in out):
            out.append(t)
        if len(out) >= max_n:
            break
    return out


def build_tail(body, html, tree=None, url=None):
    """tail = last 2 paragraphs of the precision body + short trailing paragraphs from a recall-oriented
    extraction + short byline/source elements (credits that favor_precision drops)."""
    paras = [p.strip() for p in (body or "").split("\n") if p.strip()]
    tail = paras[-2:]
    for extra in recall_extra(html, paras, url) + credit_elements(tree):
        if not any(_norm_key(extra, 200) == _norm_key(t, 200) for t in tail):
            tail.append(extra)
    return "\n".join(tail) or None


def split_lead_tail(body, n=2):
    """First n and last n non-empty paragraphs (separated by newlines)."""
    if not body:
        return None, None
    paras = [p.strip() for p in body.split("\n") if p.strip()]
    if not paras:
        return None, None
    return "\n".join(paras[:n]), "\n".join(paras[-n:])


def section_from_url(url):
    segs = [s for s in urlsplit(url).path.split("/") if s]
    return segs[0].lower() if len(segs) >= 2 else None


def extract_article(html, url):
    """Extract fields from an article page. Returns a dict (body may be None)."""
    import trafilatura
    tree = _parse_html(html)
    meta = _meta_map(tree) if tree is not None else {}
    title = meta.get("og:title")
    if not title and tree is not None:
        t = tree.find(".//title")
        title = t.text_content().strip() if t is not None else None
    summary = meta.get("description") or meta.get("og:description")
    section = meta.get("article:section") or _jsonld_section(html) or section_from_url(url)
    pub, how = extract_pub_time(html, tree)
    # VnExpress: "<span class="location-stamp">Gia Lai</span>Bốn học sinh..." -> keep a separator
    html_for_text = re.sub(r'(<span class="location-stamp"[^>]*>[^<]*)</span>', r"\1 - </span>", html)
    body = trafilatura.extract(html_for_text, url=url, favor_precision=True, include_comments=False,
                               include_tables=False)
    if body:
        paras = [p.strip() for p in body.split("\n") if p.strip()]
        heads = {_norm_line(x) for x in (title, meta.get("og:title")) if x}
        if tree is not None:
            heads |= {_norm_line(h.text_content()) for h in tree.iter("h1")}
        while paras and _norm_line(paras[0]) in heads:  # drop the headline repeated as first line
            paras.pop(0)
        body = "\n".join(paras) or None
    lead, tail = split_lead_tail(body)
    # favor_precision often drops end-of-article credits ("(TTXVN/Vietnam+)", "Theo Reuters", "Nguồn: ...").
    # `tail` adds them back from the same HTML (no extra request); see build_tail.
    if body:
        tail = build_tail(body, html_for_text, tree, url)
    return dict(title=_clean(title),summary=_clean(summary), section=_clean(section), body=body,
                lead=lead, tail=tail, published_at=pub, pub_how=how)


def _norm_line(s):
    return re.sub(r"\s+", " ", htmlmod.unescape(s or "")).strip().lower()


def _clean(s):
    if s is None:
        return None
    s = re.sub(r"\s+", " ", htmlmod.unescape(s)).strip()
    return s or None


# ----------------------------------------------------------------------------- sitemap parsing
_BLOCK_RE = re.compile(r"<(url|sitemap)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
_LOC_RE = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.S | re.I)
_LASTMOD_RE = re.compile(r"<lastmod>\s*(.*?)\s*</lastmod>", re.S | re.I)
_PUBDATE_RE = re.compile(r"<news:publication_date>\s*(.*?)\s*</news:publication_date>", re.S | re.I)


def parse_sitemap(xml):
    """Return list of (loc, lastmod_raw) from a urlset or sitemapindex document."""
    out = []
    for _, blk in _BLOCK_RE.findall(xml):
        m = _LOC_RE.search(blk)
        if not m:
            continue
        loc = m.group(1)
        if loc.startswith("<![CDATA["):
            loc = loc[9:].split("]]>")[0]
        t = _LASTMOD_RE.search(blk) or _PUBDATE_RE.search(blk)
        out.append((htmlmod.unescape(loc.strip()), t.group(1).strip() if t else ""))
    return out


# ----------------------------------------------------------------------------- polite HTTP
class DomainClient:
    """Sequential, robots-aware HTTP client for one domain (use from one thread only)."""

    def __init__(self, cfg, stop_event=None):
        self.cfg = cfg
        self.ua = cfg["user_agent"]
        self.base_delay = float(cfg.get("delay_seconds", 1.5))
        self.timeout = cfg.get("timeout_seconds", 30)
        self.sess = requests.Session()
        self.sess.headers.update({"User-Agent": self.ua, "Accept-Language": "vi,en;q=0.8",
                                  "Accept-Encoding": "gzip, deflate"})
        self.robots = {}
        self.delays = {}
        self.last = {}
        self.stop = stop_event or threading.Event()
        self.n_requests = 0

    def _robots(self, host):
        if host in self.robots:
            return self.robots[host]
        rp = robotparser.RobotFileParser()
        url = f"https://{host}/robots.txt"
        self._wait(host)
        try:
            r = self.sess.get(url, timeout=(15, self.timeout))
            self.n_requests += 1
            if r.status_code in (401, 403):
                rp.disallow_all = True
            elif r.status_code >= 400:
                rp.allow_all = True
            else:
                rp.parse(r.text.splitlines())
        except requests.RequestException as e:
            log.warning("robots.txt unreadable for %s (%s); assuming allowed", host, e)
            rp.allow_all = True
        finally:
            self.last[host] = time.monotonic()
        cd = None
        try:
            cd = rp.crawl_delay(self.ua)
        except Exception:
            pass
        self.delays[host] = max(self.base_delay, float(cd or 0))
        if cd:
            log.info("%s: robots Crawl-delay %s s -> using %.1f s", host, cd, self.delays[host])
        self.robots[host] = rp
        return rp

    def delay_for(self, host):
        self._robots(host)
        return self.delays[host]

    def allowed(self, url):
        host = urlsplit(url).netloc
        return self._robots(host).can_fetch(self.ua, url)

    def _wait(self, host):
        d = self.delays.get(host, self.base_delay)
        last = self.last.get(host)
        if last is not None:
            gap = d - (time.monotonic() - last)
            if gap > 0 and self.stop.wait(gap):
                raise KeyboardInterrupt("stop requested")
        if self.stop.is_set():
            raise KeyboardInterrupt("stop requested")

    def get(self, url, stream=False):
        """GET after robots check and per-host delay. Returns Response or None if disallowed."""
        host = urlsplit(url).netloc
        if not self.allowed(url):
            return None
        self._wait(host)
        try:
            r = self.sess.get(url, timeout=(15, self.timeout), stream=stream, allow_redirects=True)
            self.n_requests += 1
            return r
        finally:
            self.last[host] = time.monotonic()

    def get_text(self, url, tries=3):
        """GET with up to `tries` attempts (back-off 15 s, 45 s) on network errors / 5xx / 429."""
        for i in range(tries):
            try:
                r = self.get(url)
                if r is not None and (r.status_code >= 500 or r.status_code == 429):
                    raise requests.HTTPError(f"HTTP {r.status_code}", response=r)
                break
            except requests.RequestException as e:
                if i == tries - 1:
                    raise
                wait = 15 * 3 ** i
                log.warning("%s failed (%s); retry in %d s", url, e, wait)
                if self.stop.wait(wait):
                    raise KeyboardInterrupt("stop requested")
        if r is None:
            raise PermissionError(f"robots.txt disallows {url}")
        r.raise_for_status()
        if "charset" not in r.headers.get("content-type", "").lower():
            r.encoding = "utf-8"
        return r


# ----------------------------------------------------------------------------- discovery
def _months(lo, hi):
    y, m = lo.year, lo.month
    while (y, m) <= (hi.year, hi.month):
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def _fmt(t, y, m, d=None, a=None, b=None):
    return t.format(yyyy=y, m=m, mm=f"{m:02d}", d=d, dd=f"{d:02d}" if d else "", a=a, b=b)


def expand_templates(disc, lo, hi):
    """Sitemap URLs for every month / 5-day bucket / day overlapping [lo, hi] (local dates)."""
    per = disc.get("per", "month")
    urls = []
    for t in disc["templates"]:
        if per == "month":
            urls += [_fmt(t, y, m) for y, m in _months(lo, hi)]
        elif per == "day":
            d = lo
            while d <= hi:
                urls.append(_fmt(t, d.year, d.month, d.day))
                d += timedelta(days=1)
        elif per == "bucket":
            for y, m in _months(lo, hi):
                last = calendar.monthrange(y, m)[1]
                for a in (1, 6, 11, 16, 21, 26):
                    b = last if a == 26 else a + 4
                    if date(y, m, b) >= lo and date(y, m, a) <= hi:
                        urls.append(_fmt(t, y, m, a=a, b=b))
        else:
            raise ValueError(f"unknown per: {per}")
    return urls


def _lastmod_ok(raw, lo_utc, hi_utc):
    if not raw:
        return True
    t = parse_pub_time(raw)
    return t is None or lo_utc.isoformat() <= t < hi_utc.isoformat()


class Discoverer:
    def __init__(self, cfg, outlet, client, start=None, end=None, sink=None):
        """`sink(rows)` is called with each new batch of (url, lastmod, source) rows (e.g. a DB insert),
        so an interrupted discovery keeps what it found so far."""
        self.cfg, self.o, self.c = cfg, outlet, client
        self.sink = sink or (lambda rows: None)
        self.categories = None  # optional override of VnExpress categories
        self.start = start or cfg["_start"]
        self.end = end or cfg["_end"]
        w = outlet.get("lastmod_window_days") or cfg.get("lastmod_window_days", {"before": 1, "after": 40})
        p_lo, p_hi = period_bounds_utc(cfg, self.start, self.end)
        self.lm_lo = p_lo - timedelta(days=w.get("before", 1))
        self.lm_hi = p_hi + timedelta(days=w.get("after", 40))
        self.disc = outlet["discovery"]
        self.domain = outlet["domain"].lower()
        self.excl = re.compile(self.disc["exclude_url"]) if self.disc.get("exclude_url") else None
        self.stats = dict(sitemaps=0, entries=0, kept=0, media=0, offhost=0, lastmod_out=0, excluded=0)

    def keep_url(self, url):
        host = urlsplit(url).netloc
        if host != self.domain and host != "www." + self.domain and "www." + host != self.domain:
            self.stats["offhost"] += 1
            return False
        if is_media_url(url, self.cfg["_skip_re"]):
            self.stats["media"] += 1
            return False
        if self.excl and self.excl.search(url):
            self.stats["excluded"] += 1
            return False
        path = urlsplit(url).path
        if path in ("", "/"):
            return False
        return True

    def run(self):
        t = self.disc["type"]
        if t == "sitemap_template":
            lo, hi = self.start - timedelta(days=1), self.end + timedelta(days=1)
            return self._from_sitemaps(expand_templates(self.disc, lo, hi))
        if t == "sitemap_index":
            return self._from_index()
        if t == "vnexpress_listing":
            return self._vnexpress_listing()
        raise ValueError(f"unknown discovery type {t}")

    def _from_index(self):
        r = self.c.get_text(self.disc["index"])
        children = [loc for loc, _ in parse_sitemap(r.text)]
        pats = []
        for y, m in _months(self.start - timedelta(days=1), self.end + timedelta(days=1)):
            pats.append(_fmt(self.disc["include"], y, m))
        inc = re.compile("|".join(f"(?:{p})" for p in dict.fromkeys(pats)))
        exc = re.compile(self.disc["exclude"]) if self.disc.get("exclude") else None
        urls = [u for u in children if inc.search(u) and not (exc and exc.search(u))]
        log.info("%s: index lists %d sitemaps, %d selected", self.o["id"], len(children), len(urls))
        return self._from_sitemaps(urls, sorted_desc=self.disc.get("sorted_desc", False))

    def _from_sitemaps(self, sitemap_urls, sorted_desc=False):
        found = {}
        for sm in sitemap_urls:
            try:
                entries = self._read_sorted(sm) if sorted_desc else self._read(sm)
            except PermissionError as e:
                log.warning("%s", e)
                continue
            except requests.RequestException as e:
                log.warning("%s: sitemap %s failed: %s", self.o["id"], sm, e)
                continue
            self.stats["sitemaps"] += 1
            batch = []
            for loc, lm in entries:
                self.stats["entries"] += 1
                url = normalize_url(loc)
                if url in found or not self.keep_url(url):
                    continue
                if not _lastmod_ok(lm, self.lm_lo, self.lm_hi):
                    self.stats["lastmod_out"] += 1
                    continue
                found[url] = lm or None
                batch.append((url, lm or None, "sitemap"))
            self.sink(batch)
        self.stats["kept"] = len(found)
        return [(u, lm, "sitemap") for u, lm in found.items()]

    def _read(self, sm):
        r = self.c.get_text(sm)
        if r.url.rstrip("/") != sm.rstrip("/") and urlsplit(r.url).path in ("", "/"):
            log.warning("%s: sitemap %s redirected to %s; skipped", self.o["id"], sm, r.url)
            return []
        return parse_sitemap(r.text)

    def _read_sorted(self, sm, stop_after=30, tries=3):
        """Stream a newest-first sitemap; stop after `stop_after` consecutive too-old entries."""
        for i in range(tries):
            try:
                return self._read_sorted_once(sm, stop_after)
            except requests.RequestException as e:
                if i == tries - 1:
                    raise
                log.warning("%s failed (%s); retry in %d s", sm, e, 15 * 3 ** i)
                if self.c.stop.wait(15 * 3 ** i):
                    raise KeyboardInterrupt("stop requested")

    def _read_sorted_once(self, sm, stop_after):
        r = self.c.get(sm, stream=True)
        if r is None:
            raise PermissionError(f"robots.txt disallows {sm}")
        out, buf, old_run, nbytes = [], "", 0, 0
        try:
            r.raise_for_status()
            for chunk in r.iter_content(chunk_size=65536):
                nbytes += len(chunk)
                buf += chunk.decode("utf-8", "replace")
                cut = buf.rfind("</url>")
                if cut < 0:
                    continue
                part, buf = buf[: cut + 6], buf[cut + 6:]
                for loc, lm in parse_sitemap(part):
                    out.append((loc, lm))
                    t = parse_pub_time(lm) if lm else None
                    if t is not None and t < self.lm_lo.isoformat():
                        old_run += 1
                    else:
                        old_run = 0
                if old_run >= stop_after:
                    break
        finally:
            r.close()
        out += parse_sitemap(buf) if old_run < stop_after else []
        log.info("%s: %s streamed %d entries (%.1f MB decoded)", self.o["id"], sm, len(out), nbytes / 1e6)
        return out

    # ---- VnExpress: category listing pages ------------------------------------------------
    # Listing pages (/<cat>, /<cat>-p2 ... -p20) show ~30 articles each, newest first, without dates.
    # Article ids grow with creation time, so we (1) calibrate an id window from the "news by day"
    # archive pages (median id of day start-2 and of day end+1), (2) paginate every category until the
    # page median id is below id_lo; a category that hits the 20-page cap first is split into its
    # subcategories (read from its menu). The exact period filter is applied later from the page meta.
    _VNX_ITEM = re.compile(r'<article class="item-news[^"]*"(.*?)</article>', re.S)
    _VNX_HREF = re.compile(r'href="(https://vnexpress\.net/[^"\s]+-(\d{6,8})\.html)')

    def _vnx_items(self, html):
        out = []
        for b in self._VNX_ITEM.findall(html):
            m = self._VNX_HREF.search(b)
            if m:
                out.append((normalize_url(m.group(1)), int(m.group(2))))
        return out

    def _vnx_calibrate(self):
        tz = self.cfg["_tz"]

        def day_median(d):
            t0 = int(datetime(d.year, d.month, d.day, tzinfo=tz).timestamp())
            ids = []
            for cid in self.disc["calibration_cateids"]:
                r = self.c.get_text(self.disc["archive_url"].format(cateid=cid, t0=t0, t1=t0 + 86399))
                ids += [i for _, i in self._vnx_items(r.text)]
            if not ids:
                raise RuntimeError(f"vnexpress calibration: no ids for {d}")
            ids.sort()
            return ids[len(ids) // 2]

        m = int(self.disc.get("id_margin_days", 2))
        id_lo = day_median(self.start - timedelta(days=m))
        id_hi = day_median(self.end + timedelta(days=1))
        log.info("vnexpress: id window [%d, %d] (median ids of %s and %s)", id_lo, id_hi,
                 self.start - timedelta(days=m), self.end + timedelta(days=1))
        return id_lo, id_hi

    def _vnexpress_listing(self):
        id_lo, id_hi = self._vnx_calibrate()
        self.stats.update(id_lo=id_lo, id_hi=id_hi, capped=[])
        found = {}
        max_pages = int(self.disc.get("max_pages", 20))
        queue = list(self.categories or self.disc["categories"])
        seen_cats = set()
        while queue:
            cat = queue.pop(0)
            if cat in seen_cats:
                continue
            seen_cats.add(cat)
            batch, reached, subs = [], False, []
            for page in range(1, max_pages + 1):
                url = f"https://vnexpress.net/{cat}" + (f"-p{page}" if page > 1 else "")
                try:
                    r = self.c.get_text(url)
                except (requests.RequestException, PermissionError) as e:
                    log.warning("vnexpress listing %s failed: %s", url, e)
                    break
                self.stats["sitemaps"] += 1
                if urlsplit(r.url).netloc != "vnexpress.net":   # past the last page -> search page
                    break
                if page == 1:
                    subs = sorted(set(re.findall(r'href="/(%s/[a-z0-9-]+)"' % re.escape(cat), r.text)))
                items = self._vnx_items(r.text)
                if not items:
                    break
                for u, i in items:
                    self.stats["entries"] += 1
                    if not (id_lo <= i <= id_hi) or u in found or not self.keep_url(u):
                        continue
                    found[u] = None
                    batch.append((u, None, "listing"))
                ids = sorted(i for _, i in items)
                if ids[len(ids) // 2] < id_lo:
                    reached = True
                    break
            self.sink(batch)
            log.info("vnexpress: %s -> %d pages, %d new, total %d%s", cat, page, len(batch), len(found),
                     "" if reached else f" (page cap hit; {len(subs)} subcategories queued)")
            if not reached:
                if subs:
                    queue = subs + queue
                else:
                    self.stats["capped"].append(cat)
                    log.warning("vnexpress: %s hit the page cap before the period start; coverage gap", cat)
        self.stats["kept"] = len(found)
        return [(u, None, "listing") for u in found]


def cmd_discover(args, cfg):
    outlets = crawled_outlets(cfg, args.outlets)
    start = date.fromisoformat(args.date_from) if args.date_from else None
    end = date.fromisoformat(args.date_to) if args.date_to else None
    stop = threading.Event()
    results = {}

    def work(o):
        client = DomainClient(cfg, stop)
        db = dbmod.connect(args.db)
        before = db.total_changes

        def sink(rows):
            if rows:
                ts = now_iso()
                db.executemany(
                    "INSERT OR IGNORE INTO articles(url,outlet,sitemap_lastmod,first_seen_at,fetch_status,"
                    "attempts,source) VALUES (?,?,?,?, 'pending', 0, ?)",
                    [(u, o["id"], lm, ts, src) for u, lm, src in rows])
                db.commit()

        dsc = Discoverer(cfg, o, client, start, end, sink=sink)
        dsc.categories = getattr(args, "categories", None)
        try:
            dsc.run()
            st = dict(dsc.stats)
            log.info("%s: discovery done", o["id"])
        except KeyboardInterrupt:
            st = dict(dsc.stats, error="interrupted (partial results kept)")
        except Exception as e:
            log.exception("%s: discovery failed: %s", o["id"], e)
            st = dict(dsc.stats, error=str(e))
        st.update(inserted=db.total_changes - before, requests=client.n_requests)
        db.close()
        results[o["id"]] = st
        log.info("%s: %s", o["id"], st)

    _run_threads(outlets, work, stop)
    print(f"{'outlet':12} {'sitemaps':>8} {'entries':>8} {'kept':>7} {'new':>7} {'media':>6} "
          f"{'lm_out':>7} {'reqs':>5}")
    for o in outlets:
        s = results.get(o["id"], {})
        print(f"{o['id']:12} {s.get('sitemaps', 0):8} {s.get('entries', 0):8} {s.get('kept', 0):7} "
              f"{s.get('inserted', 0):7} {s.get('media', 0):6} {s.get('lastmod_out', 0):7} "
              f"{s.get('requests', 0):5}" + (f"  ERROR: {s['error']}" if "error" in s else ""))


# ----------------------------------------------------------------------------- fetch
def _run_threads(outlets, work, stop):
    threads = [threading.Thread(target=work, args=(o,), name=o["id"], daemon=True) for o in outlets]
    for t in threads:
        t.start()
    try:
        while any(t.is_alive() for t in threads):
            for t in threads:
                t.join(0.5)
    except KeyboardInterrupt:
        log.warning("Ctrl-C: stopping after the current request of each worker ...")
        stop.set()
        for t in threads:
            t.join(60)


def fetch_one(client, url, cfg, p_lo, p_hi):
    """Download + extract one article. Returns (status, fields-dict or None, error-or-None)."""
    if not client.allowed(url):
        return "blocked", None, "robots.txt"
    try:
        r = client.get(url)
    except requests.RequestException as e:
        return "retry", None, str(e)
    if r is None:
        return "blocked", None, "robots.txt"
    if r.status_code in (403, 429, 503):
        return "backoff", None, f"HTTP {r.status_code}"
    if r.status_code in (404, 410):
        return "error", None, f"HTTP {r.status_code}"
    if r.status_code >= 400:
        return "retry", None, f"HTTP {r.status_code}"
    if urlsplit(r.url).path in ("", "/") and urlsplit(url).path not in ("", "/"):
        return "blocked", None, f"redirected to {r.url}"
    if "charset" not in r.headers.get("content-type", "").lower():
        r.encoding = "utf-8"
    try:
        f = extract_article(r.text, url)
    except Exception as e:  # extraction bug: do not retry forever
        return "error", None, f"extract: {e}"
    pub = f["published_at"]
    if pub and not (p_lo.isoformat() <= pub < p_hi.isoformat()):
        f.update(body=None, lead=None, tail=None)
        return "skipped", f, None
    if not f["body"] or len(f["body"]) < 200:
        return "empty", f, None
    return "ok", f, None


def cmd_fetch(args, cfg):
    outlets = crawled_outlets(cfg, args.outlets)
    p_lo, p_hi = period_bounds_utc(cfg)
    max_att = int(cfg.get("max_attempts", 3))
    stop = threading.Event()
    order = "RANDOM()" if args.order == "random" else "rowid"

    def work(o):
        db = dbmod.connect(args.db)
        client = DomainClient(cfg, stop)
        n, counts, t0 = 0, {}, time.time()
        limit = args.max_per_outlet
        try:
            delay = client.delay_for(o["domain"])
            todo = db.execute("SELECT COUNT(*) FROM articles WHERE outlet=? AND fetch_status='pending' "
                              "AND attempts<?", (o["id"], max_att)).fetchone()[0]
            log.info("%s: %d pending, delay %.1f s -> ~%.1f h", o["id"], todo, delay,
                     todo * delay / 3600)
            while not stop.is_set() and (limit is None or n < limit):
                batch = db.execute(
                    f"SELECT url FROM articles WHERE outlet=? AND fetch_status='pending' AND attempts<? "
                    f"ORDER BY {order} LIMIT ?",
                    (o["id"], max_att, min(200, (limit - n) if limit else 200))).fetchall()
                if not batch:
                    break
                for (url,) in batch:
                    if stop.is_set() or (limit is not None and n >= limit):
                        break
                    status, f, err = fetch_one(client, url, cfg, p_lo, p_hi)
                    ts = now_iso()
                    for lock_try in range(LOCK_RETRIES):  # another process (e.g. the pipeline) may hold
                        try:                               # the write lock longer than the 60 s timeout
                            if status in ("retry", "backoff"):
                                att = db.execute("SELECT attempts FROM articles WHERE url=?", (url,)).fetchone()[0] + 1
                                st = "error" if att >= max_att else "pending"
                                db.execute("UPDATE articles SET attempts=?, fetch_status=?, fetched_at=? WHERE url=?",
                                           (att, st, ts, url))
                                log.warning("%s: %s (%s) attempt %d", o["id"], url, err, att)
                            elif f is None:
                                db.execute("UPDATE articles SET fetch_status=?, attempts=attempts+1, fetched_at=? "
                                           "WHERE url=?", (status, ts, url))
                                if err:
                                    log.info("%s: %s -> %s (%s)", o["id"], url, status, err)
                            else:
                                db.execute(
                                    "UPDATE articles SET title=?, summary=?, section=?, body=?, lead=?, tail=?, "
                                    "published_at=COALESCE(?, published_at), "
                                    "published_at_source=CASE WHEN ? IS NOT NULL THEN 'meta' ELSE published_at_source END, "
                                    "fetched_at=?, fetch_status=?, attempts=attempts+1 WHERE url=?",
                                    (f["title"], f["summary"], f["section"], f["body"], f["lead"], f["tail"],
                                     f["published_at"], f["published_at"], ts, status, url))
                            db.commit()
                            break
                        except sqlite3.OperationalError as e:
                            if "locked" not in str(e) and "busy" not in str(e):
                                raise
                            db.rollback()
                            log.warning("%s: database locked, retry %d/%d in 10 s", o["id"], lock_try + 1, LOCK_RETRIES)
                            if stop.wait(10):
                                break
                    else:
                        raise sqlite3.OperationalError("database stayed locked; giving up")
                    if status == "backoff":
                        log.warning("%s: server says slow down; pausing 120 s", o["id"])
                        if stop.wait(120):
                            break
                    n += 1
                    counts[status] = counts.get(status, 0) + 1
                    if n % 50 == 0:
                        rate = n / max(1e-9, time.time() - t0) * 3600
                        log.info("%s: %d done %s (%.0f/h)", o["id"], n, counts, rate)
        except KeyboardInterrupt:
            pass
        except Exception as e:
            log.exception("%s: worker crashed: %s", o["id"], e)
        finally:
            log.info("%s: finished this run: %d processed %s", o["id"], n, counts)
            db.close()

    _run_threads(outlets, work, stop)


# ----------------------------------------------------------------------------- stats
def cmd_stats(args, cfg):
    db = dbmod.connect(args.db)
    p_lo, p_hi = period_bounds_utc(cfg)
    rows = db.execute("SELECT outlet, fetch_status, COUNT(*) FROM articles GROUP BY 1,2").fetchall()
    statuses = ["pending", "ok", "empty", "skipped", "error", "blocked"]
    tab = {}
    for o, s, c in rows:
        tab.setdefault(o, {})[s] = c
    print("== articles per outlet x fetch_status ==")
    print(f"{'outlet':12}" + "".join(f"{s:>9}" for s in statuses) + f"{'total':>9}")
    for o in sorted(tab):
        print(f"{o:12}" + "".join(f"{tab[o].get(s, 0):9}" for s in statuses) + f"{sum(tab[o].values()):9}")
    print("\n== publish-time coverage among fetched rows (ok + empty) ==")
    for o, n, nm, nr, nin in db.execute(
            "SELECT outlet, COUNT(*), SUM(published_at_source='meta'), SUM(published_at_source='rss'), "
            "SUM(published_at>=? AND published_at<?) FROM articles WHERE fetch_status IN ('ok','empty') "
            "GROUP BY outlet ORDER BY outlet", (p_lo.isoformat(), p_hi.isoformat())):
        print(f"{o:12} fetched={n:6}  meta={nm or 0:6} ({100 * (nm or 0) / max(n, 1):5.1f}%)  "
              f"rss={nr or 0:5}  in_period={nin or 0:6}")
    print("\n== ok articles per Vietnam-local day ==")
    data = db.execute(
        "SELECT outlet, date(published_at, '+7 hours') d, COUNT(*) FROM articles "
        "WHERE fetch_status='ok' AND published_at IS NOT NULL GROUP BY 1,2").fetchall()
    outs = sorted({r[0] for r in data})
    days = sorted({r[1] for r in data})
    cell = {(o, d): c for o, d, c in data}
    print(f"{'day':10}" + "".join(f"{o[:10]:>11}" for o in outs) + f"{'total':>8}")
    for d in days:
        print(f"{d:10}" + "".join(f"{cell.get((o, d), 0):11}" for o in outs)
              + f"{sum(cell.get((o, d), 0) for o in outs):8}")
    db.close()


# ----------------------------------------------------------------------------- main
def setup_logging(db_path):
    logdir = os.path.dirname(os.path.abspath(db_path))
    os.makedirs(logdir, exist_ok=True)
    fmt = "%(asctime)s %(levelname)s [%(threadName)s] %(message)s"
    logging.basicConfig(level=logging.INFO, format=fmt,
                        handlers=[logging.StreamHandler(),
                                  logging.FileHandler(os.path.join(logdir, "backfill.log"), encoding="utf-8")])
    logging.getLogger("trafilatura").setLevel(logging.ERROR)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["discover", "fetch", "stats"])
    ap.add_argument("--db", default=dbmod.DB_PATH)
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--outlets", type=lambda s: [x.strip() for x in s.split(",") if x.strip()])
    ap.add_argument("--from", dest="date_from", help="discover: override period start (YYYY-MM-DD, local)")
    ap.add_argument("--to", dest="date_to", help="discover: override period end (YYYY-MM-DD, local)")
    ap.add_argument("--categories", type=lambda s: [x.strip() for x in s.split(",") if x.strip()],
                    help="discover: restrict VnExpress listing categories (for tests)")
    ap.add_argument("--max-per-outlet", type=int, default=None, help="fetch: stop after N articles per outlet")
    ap.add_argument("--order", choices=["rowid", "random"], default="rowid", help="fetch: queue order")
    args = ap.parse_args(argv)
    # Ctrl-C and `kill` (SIGTERM) both stop the workers cleanly after their current request.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    cfg = load_config(args.config)
    setup_logging(args.db)
    db = dbmod.connect(args.db)
    sync_outlets(db, cfg)
    db.close()
    {"discover": cmd_discover, "fetch": cmd_fetch, "stats": cmd_stats}[args.cmd](args, cfg)


if __name__ == "__main__":
    main()
