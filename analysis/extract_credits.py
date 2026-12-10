"""Extract source credits ("Theo TTXVN", "(Theo Reuters)", "Hà Nội (TTXVN) -", "Kyodo đưa tin", ...)
from articles and fill the `credits` table (docs/DATA_CONTRACT.md).

Rows: url, raw (matched text), target_id (alias id, NULL if unresolved),
      target_kind ('outlet' | 'external' | 'unknown' | 'photo'), position ('lead','tail','body'),
      pattern (see PATTERNS below).

Decisions
- A name counts as a credit only if it resolves to an alias in config/credit_aliases.yaml, OR it is
  introduced by a media word ("báo", "tờ", "hãng tin", "kênh", "tạp chí", "phóng viên" ...), OR it
  looks like a foreign media title ("The X", "... Post/Times/News/Daily/..."). This rejects
  "theo quy định", "theo ông Nguyễn Văn A", "Theo Thủ tướng", "Theo UBND TP.HCM", "Theo Bộ Tư pháp".
  Unresolved media names are stored with target_id NULL and target_kind 'unknown'.
- Self-credits (Dân trí article starting "(Dân trí) -", "Như Tuổi Trẻ đã đưa tin") are skipped.
- Photo credits ("Ảnh: TTXVN", "Nguồn ảnh: Reuters", "Video: VTV") are stored with
  pattern='photo' and target_kind='photo' (target_id resolved when possible). They are NOT text
  credits: consumers that want text credits filter target_kind IN ('outlet','external','unknown').
- Positions are computed on the boilerplate-cleaned paragraphs: lead = first 2, tail = last 2,
  body = the rest. All positions are searched; the position column lets consumers prefer lead/tail.
- One row per (target, kind, position); if several patterns hit the same target in the same
  position, the strongest pattern (earliest in PATTERNS) is kept.

CLI
  python analysis/extract_credits.py --db data/news_v2.db            # delete + rewrite credits
  python analysis/extract_credits.py --jsonl data/fixtures/articles.jsonl --show   # inspect only
"""
import argparse
import json
import os
import re
import sys
import time
from collections import Counter

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import textutils as tu  # noqa: E402

ALIASES_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "config", "credit_aliases.yaml")

PATTERNS = ["dateline", "paren_theo", "nguon", "paren_end", "theo", "theo_thong_tin", "dua_tin",
            "dan_nguon", "trich_dan", "cho_biet_tren", "reporter", "phong_van", "byline", "photo"]
_PRIO = {p: i for i, p in enumerate(PATTERNS)}

UP = "A-ZĐÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴ"

# words that introduce a media name ("theo báo X", "hãng tin X đưa tin", "phóng viên TTXVN")
MEDIA_PREFIX = re.compile(
    r"(?:(?:các|nhiều|một số)\s+)?(?:hãng thông tấn|thông tấn xã|cơ quan thông tấn|hãng tin tức|hãng tin|"
    r"báo điện tử|tờ báo|nhật báo|tuần báo|tạp chí|báo|tờ|kênh truyền hình|kênh tin tức|kênh|"
    r"đài truyền hình|đài phát thanh|đài|trang tin điện tử|trang tin|trang web|trang mạng|trang|"
    r"mạng xã hội|nền tảng|cổng thông tin điện tử|cổng thông tin|cổng TTĐT|tập đoàn truyền thông|"
    r"phóng viên thường trú|nhóm phóng viên|phóng viên|PV|hãng)\s+",
    re.IGNORECASE)
# a name introduced by these words is not media even after a prefix ("theo báo cáo", "tờ trình")
MEDIA_KEYWORDS = {"post", "times", "news", "daily", "journal", "today", "insider", "herald", "tribune",
                  "telegraph", "gazette", "press", "agency", "tv", "radio", "network", "media", "magazine",
                  "observer", "express", "mail", "star", "chronicle", "monitor", "wire", "digital", "online",
                  "channel", "broadcasting", "weekly", "examiner", "standard", "reporter", "bulletin"}
# first words that mark officials/agencies/people (never media without an explicit media prefix)
NON_MEDIA_FIRST = {"bộ", "sở", "ủy", "uỷ", "ubnd", "hđnd", "cục", "tổng", "viện", "ban", "hội", "công",
                   "tòa", "toà", "văn", "thủ", "chủ", "giám", "phó", "ông", "bà", "anh", "chị", "ts", "pgs",
                   "gs", "liên", "quỹ", "ngân", "trung", "cơ", "chính", "nhà", "đại", "thượng", "trung",
                   "thiếu", "đội", "phòng", "trường", "bệnh", "tập", "tỉnh", "thành", "huyện", "xã",
                   "phường", "quận", "mặt", "đảng", "nghị", "quyết", "luật", "điều", "thông", "kế",
                   "dự", "báo", "lãnh", "người", "đoàn", "lực", "quân", "cảnh", "công", "điện", "hiệp",
                   "chương", "kết", "theo", "các", "những", "một", "hai", "ba", "this", "that"}
CONNECTORS = {"of", "the", "de", "du", "and", "&", "for", "on"}

_STOP_CHARS = ",;:()[]“”\"\n!?"


class Resolver:
    """Alias dictionary with prefix / suffix / find-all matching."""

    def __init__(self, path=ALIASES_PATH):
        with open(path, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        self.info = {}
        ci, cs = [], []
        for tid, e in cfg.items():
            kind = e.get("kind", "external")
            self.info[tid] = {"kind": kind, "name": e.get("name", tid), "group": e.get("group")}
            for a in e.get("aliases") or []:
                ci.append((tu.normalize(str(a)), tid))
            for a in e.get("aliases_cs") or []:
                cs.append((tu.normalize(str(a)), tid))
        self.ci = {a.lower(): t for a, t in ci}
        self.cs = {a: t for a, t in cs}

        def alt(keys):
            keys = sorted(set(keys), key=len, reverse=True)
            return "|".join(re.escape(k) for k in keys)
        self._pre_ci = re.compile(r"^(?:%s)(?![\w+])" % alt(self.ci), re.IGNORECASE)
        self._pre_cs = re.compile(r"^(?:%s)(?![\w+])" % alt(self.cs))
        self._suf_ci = re.compile(r"(?<![\w])(?:%s)$" % alt(self.ci), re.IGNORECASE)
        self._suf_cs = re.compile(r"(?<![\w])(?:%s)$" % alt(self.cs))
        self._all_ci = re.compile(r"(?<![\w])(?:%s)(?![\w+])" % alt(self.ci), re.IGNORECASE)
        self._all_cs = re.compile(r"(?<![\w])(?:%s)(?![\w+])" % alt(self.cs))

    def _lookup(self, s):
        return self.cs.get(s) or self.ci.get(s.lower())

    def kind(self, tid):
        return self.info.get(tid, {}).get("kind", "unknown") if tid else "unknown"

    def prefix(self, text):
        """Longest alias at the start of text -> (target_id, matched_len) or (None, 0)."""
        best = (None, 0)
        for rx in (self._pre_ci, self._pre_cs):
            m = rx.match(text)
            if m and len(m.group(0)) > best[1]:
                best = (self._lookup(m.group(0)), len(m.group(0)))
        return best

    def suffix(self, text):
        best = (None, 0)
        for rx in (self._suf_ci, self._suf_cs):
            m = rx.search(text)
            if m and len(m.group(0)) > best[1]:
                best = (self._lookup(m.group(0)), len(m.group(0)))
        return best

    def findall(self, text):
        out = []
        for rx in (self._all_ci, self._all_cs):
            for m in rx.finditer(text):
                out.append((m.start(), m.end(), self._lookup(m.group(0))))
        return out


# --------------------------------------------------------------------------- name helpers
def _cap_name(text, max_tokens=6):
    """Capitalized name at the start of text ('Japan Today và ...' -> 'Japan Today')."""
    toks = re.split(r"(\s+)", text)
    name, n = [], 0
    for i in range(0, len(toks), 2):
        t = toks[i]
        if not t:
            break
        core = t.rstrip(".,;:)]!?”\"'’")
        trail = len(core) < len(t)
        ok = bool(core) and (core[0].isupper() or core[0].isdigit())
        if not ok and core.lower() in CONNECTORS and name:
            nxt = toks[i + 2] if i + 2 < len(toks) else ""
            ok = bool(nxt) and nxt[0].isupper()
        if not ok:
            break
        name.append(core)
        n += 1
        if trail or n >= max_tokens:
            break
    return " ".join(name)


def _media_like(name):
    """Unknown name accepted without media prefix: ASCII foreign media title."""
    if not name or not re.fullmatch(r"[A-Za-z0-9 .&'’+-]+", name):
        return False
    w = name.split()
    if w[0] == "The" and len(w) >= 2:
        return True
    return any(x.lower().strip(".") in MEDIA_KEYWORDS for x in w[1:])


def _valid_unknown(name, had_prefix):
    if not name or len(name) < 2 or name.isdigit():
        return False
    first = name.split()[0].lower()
    if first in NON_MEDIA_FIRST:
        return False
    if had_prefix:
        return True
    return _media_like(name)


class Extractor:
    def __init__(self, resolver=None):
        self.r = resolver or Resolver()

    # -------- resolve a name at the start of `text`; returns list of (tid, kind, raw_end)
    def resolve_forward(self, text, allow_unknown=True, loose=False, max_items=5):
        out = []
        pos = 0
        for _ in range(max_items):
            seg = text[pos:]
            lead_ws = len(seg) - len(seg.lstrip())
            seg = seg.lstrip()
            base = pos + lead_ws
            tid, ln = self.r.prefix(seg)
            had_prefix = False
            if not tid:
                cur = seg
                consumed = 0
                for _k in range(2):           # e.g. "phóng viên báo X"
                    m = MEDIA_PREFIX.match(cur)
                    if not m:
                        break
                    had_prefix = True
                    consumed += m.end()
                    cur = cur[m.end():]
                    tid, ln = self.r.prefix(cur)
                    if tid:
                        break
                if tid:
                    ln += consumed
                else:
                    name = _cap_name(cur)
                    if allow_unknown and (_valid_unknown(name, had_prefix) or
                                          (loose and _valid_unknown(name, True))):
                        out.append((None, "unknown", base + consumed + len(name), name))
                        pos = base + consumed + len(name)
                    else:
                        break
            if tid:
                out.append((tid, self.r.kind(tid), base + ln, seg[:ln] if not had_prefix else seg[:ln]))
                pos = base + ln
            m = re.match(r"\s*(?:,|;|/|\bvà\b|\band\b|&|\bcùng\b)\s*", text[pos:])
            if not m:
                break
            pos += m.end()
        return out

    def resolve_backward(self, text):
        """Media name at the end of text (for '<X> đưa tin', '<X> dẫn ...')."""
        t = text.rstrip(" ,")
        # strip trailing time / adverb phrases: "Kyodo ngày 8.12", "Washington Post hôm 28/11", "vừa"
        tail_rx = re.compile(
            r"(?:\s+(?:(?:vào\s+)?(?:ngày|hôm|tối|sáng|chiều|trưa|đêm|rạng sáng)(?:\s+(?:nay|qua|mai|kia|"
            r"\d{1,2}(?:[/.\-]\d{1,2}(?:[/.\-]\d{2,4})?)?))?|cùng ngày|mới đây|gần đây|trước đó|hôm nay|"
            r"vừa|đã|mới|cũng|từng|lần đầu|trước|đầu tiên|\d{1,2}[/.\-]\d{1,2}(?:[/.\-]\d{2,4})?|"
            r"\(\s*[^()]{1,30}\))\s*)$", re.IGNORECASE)
        for _ in range(4):
            m = tail_rx.search(t)
            if not m:
                break
            t = t[:m.start()].rstrip(" ,")
        tid, ln = self.r.suffix(t)
        if tid:
            return tid, self.r.kind(tid), t[len(t) - ln:]
        # media prefix + capitalized name at the end: "trang tin Politico"
        m = re.search(r"(?:^|\s)(" + MEDIA_PREFIX.pattern + r")([" + UP + r"0-9][^\s,;:]*(?:\s+[" + UP +
                      r"0-9&][^\s,;:]*){0,4})$", t, re.IGNORECASE)
        if m:
            name = m.group(2).strip()
            if name[:1].isupper() and _valid_unknown(name, True):
                return None, "unknown", name
        m = re.search(r"((?:The\s+)?[A-Z][A-Za-z0-9.&'’+-]*(?:\s+(?:of\s+)?[A-Z][A-Za-z0-9.&'’+-]*){0,4})$", t)
        if m and _media_like(m.group(1)):
            return None, "unknown", m.group(1)
        return None, None, None

    # -------- per-paragraph pattern matching
    def _para_hits(self, p, idx, n, outlet):
        hits = []   # (pattern, tid, kind, raw)

        def add_fwd(pattern, m, text_after, **kw):
            for tid, kind, end, name in self.resolve_forward(text_after, **kw):
                hits.append((pattern, tid, kind, (m.group(0) + text_after[:end]).strip()))

        # dateline: "(Dân trí) -", "Hà Nội (TTXVN) -", "TTO -"
        if idx == 0:
            m = re.match(r"^\s*(?:[" + UP + r"][\w.]*(?:\s+[\w.]+){0,3}\s*)?\(([^()]{2,40})\)\s*[-–—:]", p)
            if m:
                for part in re.split(r"\s*[/,]\s*", m.group(1)):
                    tid, ln = self.r.prefix(part)
                    if tid and ln == len(part):
                        hits.append(("dateline", tid, self.r.kind(tid), m.group(0).strip(" -–—:")))
                    elif re.fullmatch(r"[" + UP + r"][A-Za-zĐđ+.&]{1,15}", part) and part.isupper():
                        hits.append(("dateline", None, "unknown", m.group(0).strip(" -–—:")))
            m = re.match(r"^\s*(TTO|VTV\.vn|VOV\.vn|PLO|NDO|VTC News|Dân trí|Zing|Znews)\s*[-–—]\s", p)
            if m:
                tid, _ = self.r.prefix(m.group(1))
                if tid:
                    hits.append(("dateline", tid, self.r.kind(tid), m.group(0).strip(" -–—")))

        # (Theo X, Y) / (Nguồn: X) / (Tổng hợp từ X)
        for m in re.finditer(r"\(\s*(?:[Tt]heo|[Nn]guồn\s*:?|[Tt]ổng hợp(?: từ)?|[Ll]ược dịch(?: từ)?|"
                             r"[Dd]ịch(?: từ| theo)?)\s+([^()]{2,150})\)", p):
            for tid, kind, end, name in self.resolve_forward(m.group(1), loose=True):
                hits.append(("paren_theo", tid, kind, m.group(0)))

        # Nguồn: X   (Nguồn ảnh: X -> photo)
        for m in re.finditer(r"(?<![\w(])[Nn]guồn(\s+(?:ảnh|video|clip|hình|tin))?\s*:\s*", p):
            if m.group(1) and m.group(1).strip().lower() != "tin":
                pat = "photo"
            else:
                pat = "nguon"
            rest = p[m.end():m.end() + 150]
            for tid, kind, end, name in self.resolve_forward(rest):
                hits.append((pat, tid, "photo" if pat == "photo" else kind, (m.group(0) + rest[:end]).strip()))

        # paren at end of a tail paragraph: "... ./. (TTXVN)", "(Reuters)"
        if idx >= n - 2:
            m = re.search(r"\(([^()]{2,40})\)\s*\.?\s*$", p)
            if m and not re.match(r"\s*(?:[Tt]heo|[Nn]guồn)", m.group(1)):
                for part in re.split(r"\s*[/,]\s*", m.group(1)):
                    tid, ln = self.r.prefix(part)
                    if tid and ln == len(part):
                        hits.append(("paren_end", tid, self.r.kind(tid), m.group(0).strip()))

        # theo thông tin từ X / theo nguồn tin từ X / theo đánh giá của X
        for m in re.finditer(r"(?<!\w)[Tt]heo\s+(?:thông tin|nguồn tin|tin|nguồn|đánh giá|phân tích|nhận định|"
                             r"dữ liệu|số liệu|thống kê|tính toán|khảo sát|bài viết|bài báo|báo cáo)\s+"
                             r"(?:từ|của|trên)\s+", p):
            add_fwd("theo_thong_tin", m, p[m.end():m.end() + 150], allow_unknown=True)
        # theo X
        for m in re.finditer(r"(?<!\w)[Tt]heo\s+(?!thông tin\b|nguồn tin\b|tin (?:từ|của)\b)", p):
            add_fwd("theo", m, p[m.end():m.end() + 150])

        # X đưa tin / X loan tin / X dẫn (lời|nguồn|...) / X đăng tải
        for m in re.finditer(r"(?<!\w)(?:đã\s+)?(?:đưa tin|loan tin|dẫn lời|dẫn nguồn|dẫn tin|dẫn thông tin|"
                             r"dẫn dữ liệu|dẫn số liệu|dẫn)(?!\w)", p):
            before = p[:m.start()]
            cut = max(before.rfind("."), before.rfind(","), before.rfind(";"), before.rfind(":"),
                      before.rfind("\n"))
            # keep "8.12" dates: only cut on '.' followed by space
            seg_start = 0
            for mm in re.finditer(r"[.;:,](?=\s)|\n", before):
                seg_start = mm.end()
            seg = before[seg_start:][-90:]
            del cut
            m_nhu = re.match(r"\s*(?:Như|như)\s+", seg)
            if m_nhu:
                seg = seg[m_nhu.end():]
            tid, kind, raw = self.resolve_backward(seg)
            if kind:
                pat = "dua_tin" if "tin" in m.group(0) and "dẫn" not in m.group(0) else "dan_nguon"
                hits.append((pat, tid, kind, (raw + " " + m.group(0)).strip()))
        # dẫn nguồn X / dẫn lời X / dẫn tin từ X
        for m in re.finditer(r"(?<!\w)dẫn\s+(?:nguồn(?:\s+tin)?|lời|tin|thông tin|bài viết|bài báo)"
                             r"(?:\s+(?:từ|của|trên))?\s+", p):
            add_fwd("dan_nguon", m, p[m.end():m.end() + 150])
        # trích dẫn (từ) X
        for m in re.finditer(r"(?<!\w)trích(?:\s+dẫn)?(?:\s+(?:từ|lời|nguồn))?\s+", p):
            add_fwd("trich_dan", m, p[m.end():m.end() + 150])
        # cho biết trên X / viết trên X / đăng trên X
        for m in re.finditer(r"(?<!\w)(?:cho biết|cho hay|chia sẻ|viết|phát biểu|nói|tuyên bố|thông báo|"
                             r"đăng tải|đăng|xuất hiện|đưa ra)\s+trên\s+", p):
            add_fwd("cho_biet_tren", m, p[m.end():m.end() + 150])
        # (trao đổi|trả lời|chia sẻ) với phóng viên X
        for m in re.finditer(r"(?<!\w)(?:trao đổi|chia sẻ|trả lời|nói|cho biết|thông tin)\s+với\s+"
                             r"(?=(?:phóng viên|PV|nhóm phóng viên|báo|tờ|kênh|đài|hãng)\b)", p):
            add_fwd("reporter", m, p[m.end():m.end() + 150])
        # (trả lời) phỏng vấn (với|của) X
        for m in re.finditer(r"(?<!\w)phỏng vấn\s+(?:với\s+|của\s+|độc quyền\s+(?:với\s+)?)?", p):
            add_fwd("phong_van", m, p[m.end():m.end() + 150], allow_unknown=False)

        # byline in the last paragraph: "Minh Anh/VOV-Tây Bắc", "Nhóm PV - TTXVN"
        if idx == n - 1 and len(tu.words(p)) <= 12 and not re.search(r"[.!?…]\s*$", p):
            for s, e, tid in self.r.findall(p):
                pre = p[:s]
                if re.search(r"(?:^|[/\-–(]\s*)$", pre) or s == 0:
                    hits.append(("byline", tid, self.r.kind(tid), p.strip()))

        # Ảnh: X / Video: X / Clip: X / Đồ họa: X
        for m in re.finditer(r"(?<!\w)(?:Ảnh(?:\s+minh\s+họa)?|Video|Clip|Đồ họa|Infographic|Hình ảnh)\s*:\s*", p):
            for tid, kind, end, name in self.resolve_forward(p[m.end():m.end() + 80], loose=True):
                hits.append(("photo", tid, "photo", (m.group(0) + p[m.end():m.end() + end]).strip()))
        return hits

    def extract(self, art):
        """art: dict with url, outlet, title, body (and optionally lead/tail).
        Returns a list of credit dicts."""
        body = art.get("body") or ""
        if body.strip():
            paras = tu.strip_boilerplate(tu.paragraphs(body), title=art.get("title"))
            # `tail` may hold credit/byline lines that the precision body dropped (see DATA_CONTRACT):
            # scan those extra lines too, as the last paragraphs of the article.
            seen = {p.strip() for p in paras}
            paras += [p for p in tu.paragraphs(art.get("tail") or "") if p.strip() and p.strip() not in seen]
        else:
            paras = tu.paragraphs(art.get("lead") or "") + tu.paragraphs(art.get("tail") or "")
        n = len(paras)
        outlet = art.get("outlet")
        best = {}
        for idx, p in enumerate(paras):
            position = "lead" if idx < 2 else ("tail" if idx >= n - 2 else "body")
            for pattern, tid, kind, raw in self._para_hits(p, idx, n, outlet):
                if tid and tid == outlet:
                    continue                 # self-credit
                if kind == "unknown" and raw and outlet and self.r.prefix(raw)[0] == outlet:
                    continue
                key = (tid or (raw or "").lower(), kind, position)
                cand = {"url": art.get("url"), "raw": raw[:200], "target_id": tid, "target_kind": kind,
                        "position": position, "pattern": pattern}
                old = best.get(key)
                if old is None or _PRIO[pattern] < _PRIO[old["pattern"]]:
                    best[key] = cand
        return list(best.values())


# --------------------------------------------------------------------------- CLI
def run_db(db_path, aliases=ALIASES_PATH, register_external=False, batch=2000):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from db import connect
    db = connect(db_path)
    ex = Extractor(Resolver(aliases))
    t0 = time.time()
    db.execute("DELETE FROM credits")
    cur = db.execute("SELECT url, outlet, title, body, lead, tail FROM articles WHERE fetch_status='ok'")
    cols = [c[0] for c in cur.description]
    n_art = n_cred = 0
    buf = []
    stats = Counter()
    for row in cur.fetchall():
        art = dict(zip(cols, row))
        n_art += 1
        for c in ex.extract(art):
            buf.append((c["url"], c["raw"], c["target_id"], c["target_kind"], c["position"], c["pattern"]))
            stats[(c["target_kind"], c["target_id"])] += 1
        if len(buf) >= batch:
            db.executemany("INSERT INTO credits(url, raw, target_id, target_kind, position, pattern) "
                           "VALUES (?,?,?,?,?,?)", buf)
            n_cred += len(buf)
            buf = []
    if buf:
        db.executemany("INSERT INTO credits(url, raw, target_id, target_kind, position, pattern) "
                       "VALUES (?,?,?,?,?,?)", buf)
        n_cred += len(buf)
    if register_external:
        for tid, inf in ex.r.info.items():
            if inf["kind"] != "outlet":
                db.execute("INSERT OR IGNORE INTO outlets(outlet_id, name, domain, owner_group, kind) "
                           "VALUES (?,?,?,?,?)",
                           (tid, inf["name"], None, None,
                            {"wire": "wire", "gov": "gov", "foreign": "foreign"}.get(inf["group"], "other")))
    db.commit()
    n_with = db.execute("SELECT COUNT(DISTINCT url) FROM credits WHERE target_kind!='photo'").fetchone()[0]
    print(f"articles={n_art} credits={n_cred} articles_with_text_credit={n_with} "
          f"time={time.time() - t0:.1f}s")
    for (kind, tid), c in stats.most_common(30):
        print(f"  {kind:9s} {tid or '-':16s} {c}")
    return n_cred


def iter_jsonl(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", help="SQLite db (default: $NEWS_DB or data/news_v2.db)")
    ap.add_argument("--aliases", default=ALIASES_PATH)
    ap.add_argument("--jsonl", help="inspect credits of articles in a JSONL file (no db writes)")
    ap.add_argument("--show", action="store_true", help="print every credit found (with --jsonl)")
    ap.add_argument("--register-external", action="store_true",
                    help="INSERT OR IGNORE external sources from the alias file into `outlets`")
    a = ap.parse_args()
    if a.jsonl:
        ex = Extractor(Resolver(a.aliases))
        for art in iter_jsonl(a.jsonl):
            if art.get("fetch_status", "ok") != "ok":
                continue
            cs = ex.extract(art)
            if a.show:
                print(f"== {art['outlet']:11s} {art.get('title', '')[:70]}")
                for c in cs:
                    print(f"     {c['target_kind']:8s} {str(c['target_id']):14s} {c['position']:4s} "
                          f"{c['pattern']:14s} {c['raw'][:90]}")
        return
    from db import DB_PATH
    run_db(a.db or DB_PATH, a.aliases, a.register_external)


if __name__ == "__main__":
    main()
