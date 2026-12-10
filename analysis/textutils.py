"""Text utilities for Vietnamese news text (Phase B, text agent).

Everything here is pure Python / numpy and works on single strings, so it can be reused by
clean_dedup.py, extract_credits.py, pair_features.py and make_pairs_v2.py.

Main entry points
-----------------
normalize(t)            NFC + html.unescape + whitespace cleanup
words(t)                lowercase word tokens (regex \\w+, keeps Vietnamese letters)
shingles(tokens, k=5)   set of k-word shingles (strings)
shingle_hashes(...)     sorted unique uint32 hashes of k-shingles (compact, stable across runs)
sentences(t)            sentence split
long_sentence_hashes    hashes of normalized sentences with >= 8 words
numbers(t)              normalized numbers ("1.200" -> "1200", "1,2" -> "1.2", "9/12" date -> "d9/12")
quotes(t)               quoted spans (“...”, "...", «...»)
paragraphs(t)           paragraph split on newlines
strip_boilerplate(...)  remove "Xem thêm", "TIN LIÊN QUAN", promo blocks, related-link tails, ...
clean_body(body, title) normalize + strip_boilerplate, returns text with "\\n" between paragraphs
"""
import html
import re
import unicodedata
import zlib

import numpy as np

K = 5
MIN_SENT_WORDS = 8

_WORD = re.compile(r"\w+", re.UNICODE)
_ODD_WS = re.compile("[\t\u00a0\u2009\u202f\u2002\u2003]")
_ZW = re.compile("[\u200b\u200c\u200d\ufeff]")
_MULTI_SPACE = re.compile(" {2,}")


# --------------------------------------------------------------------------- normalization
def normalize(t):
    """NFC-normalize, unescape HTML entities (twice, for '&amp;apos;'), collapse spaces."""
    if not t:
        return ""
    t = str(t)
    if "&" in t:
        t = html.unescape(html.unescape(t))
    if not unicodedata.is_normalized("NFC", t):
        t = unicodedata.normalize("NFC", t)
    if "\r" in t:
        t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = _MULTI_SPACE.sub(" ", _ZW.sub("", _ODD_WS.sub(" ", t)))
    return "\n".join(line.strip() for line in t.split("\n"))


def words(t, normalized=False):
    """Lowercase word tokens. Vietnamese syllables are kept as separate tokens.
    Pass normalized=True if t is already the output of normalize() (faster)."""
    return _WORD.findall((t if normalized else normalize(t)).lower())


def shingles(tokens, k=K):
    """Set of k-word shingles (space-joined). Texts shorter than k give one shingle."""
    if isinstance(tokens, str):
        tokens = words(tokens)
    if not tokens:
        return set()
    if len(tokens) < k:
        return {" ".join(tokens)}
    return {" ".join(tokens[i:i + k]) for i in range(len(tokens) - k + 1)}


def stable_hash(s):
    """32-bit stable hash (crc32) of a string; identical across processes and machines."""
    return zlib.crc32(s.encode("utf-8"))


_TOK_CACHE = {}
_MIX = np.uint64(1000003)


def _tok_hash(t):
    h = _TOK_CACHE.get(t)
    if h is None:
        h = zlib.crc32(t.encode("utf-8")) | (zlib.crc32(t[::-1].encode("utf-8")) << 32)
        if len(_TOK_CACHE) < 2_000_000:
            _TOK_CACHE[t] = h
    return h


def shingle_hashes(tokens, k=K):
    """Sorted unique np.uint32 array of hashed k-shingles (memory-friendly shingle set).

    Each token gets a stable 64-bit hash (crc32-based, cached); a shingle hash is a polynomial
    combination of its k token hashes folded to 32 bits. Stable across processes and machines.
    Texts shorter than k tokens give one shingle (like shingles())."""
    if isinstance(tokens, str):
        tokens = words(tokens)
    if not tokens:
        return np.zeros(0, dtype=np.uint32)
    th = np.fromiter((_tok_hash(t) for t in tokens), dtype=np.uint64, count=len(tokens))
    kk = min(k, len(th))
    n = len(th) - kk + 1
    acc = np.zeros(n, dtype=np.uint64)
    with np.errstate(over="ignore"):
        for j in range(kk):
            acc = acc * _MIX ^ th[j:j + n]
    folded = (acc ^ (acc >> np.uint64(32))) & np.uint64(0xFFFFFFFF)
    return np.unique(folded.astype(np.uint32))


# --------------------------------------------------------------------------- sentences, paragraphs
_SENT_SPLIT = re.compile(r"(?<=[.!?…])[\"”’)]*\s+(?=[\"“‘(]*[A-ZÀ-ỸĐ0-9])|\n+")


def paragraphs(t):
    return [p.strip() for p in normalize(t).split("\n") if p.strip()]


def sentences(t):
    """Split into sentences on . ! ? … followed by an uppercase/digit start, and on newlines.

    Decimal points and thousands separators ("1.200", "2,5") are not split because the next
    character is not a space."""
    out = []
    for s in _SENT_SPLIT.split(normalize(t)):
        s = s.strip()
        if s:
            out.append(s)
    return out


def long_sentence_keys(t, min_words=MIN_SENT_WORDS):
    """Set of normalized sentences (lowercase tokens joined) with >= min_words words."""
    out = set()
    for s in sentences(t):
        w = words(s, normalized=True)
        if len(w) >= min_words:
            out.add(" ".join(w))
    return out


def long_sentence_hashes(t, min_words=MIN_SENT_WORDS):
    return {stable_hash(s) for s in long_sentence_keys(t, min_words)}


# --------------------------------------------------------------------------- numbers
# A number token: digits with optional thousands groups (. or space or ,) and decimal part.
_NUM = re.compile(r"(?<![\w.,/])(\d+(?:[.,]\d+)*)(?:\s*(%))?(?![\w])")
_DATE = re.compile(r"(?<![\w.,/])(\d{1,2})[/.\-](\d{1,2})(?:[/.\-](\d{4}))?(?![\w/])")


def _norm_number(s):
    """'1.200' -> '1200', '1.200.000' -> '1200000', '1,2' -> '1.2', '93.159,64' -> '93159.64',
    '2,5' -> '2.5', '1,200' (English style) -> '1200'."""
    if "." in s and "," in s:
        # Vietnamese style: '.' thousands, ',' decimal (or the reverse in English style)
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "." in s:
        parts = s.split(".")
        if all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)           # thousands separators
        # else: keep '.' as decimal point (rare in Vietnamese, common in English text)
    elif "," in s:
        parts = s.split(",")
        if len(parts) > 2 and all(len(p) == 3 for p in parts[1:]):
            s = "".join(parts)           # 1,200,000 English thousands
        else:
            s = s.replace(",", ".")      # Vietnamese decimal comma
    if "." in s:
        s = s.rstrip("0").rstrip(".") if re.fullmatch(r"\d+\.\d+", s) else s
    s = s.lstrip("0") or "0"
    if s.startswith("."):
        s = "0" + s
    return s


def numbers(t, with_dates=True):
    """Return the set of normalized numbers in text.

    Dates like '9/12', '8.12', '9-12', '9/12/2026' are returned as 'd9/12' (day/month) and the
    year separately, so that '8.12' (Thanh Nien style) and '8/12' match. Plain small numbers
    are kept; percentages are kept with a trailing '%'."""
    t = normalize(t)
    out = set()
    spans = []
    if with_dates:
        for m in _DATE.finditer(t):
            d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
            sep = t[m.start(1) + len(m.group(1))]
            # '8.12' could also be a decimal in English text; accept as date only if valid d/m
            if 1 <= d <= 31 and 1 <= mo <= 12 and not (sep == "." and len(m.group(2)) == 3):
                out.add(f"d{d}/{mo}")
                if y:
                    out.add(y)
                spans.append((m.start(), m.end()))
    for m in _NUM.finditer(t):
        if any(a <= m.start() < b for a, b in spans):
            continue
        v = _norm_number(m.group(1))
        out.add(v + ("%" if m.group(2) else ""))
    return out


# --------------------------------------------------------------------------- quotes
_QUOTE_PATTERNS = [
    re.compile(r"“([^“”]{3,600})”"),
    re.compile(r"\"([^\"\n]{3,600})\""),
    re.compile(r"«([^«»]{3,600})»"),
]


def quotes(t, min_words=5):
    """Quoted spans with at least min_words words (short scare quotes are ignored)."""
    t = normalize(t)
    out = []
    for p in _QUOTE_PATTERNS:
        for m in p.finditer(t):
            q = m.group(1).strip()
            if len(words(q, normalized=True)) >= min_words:
                out.append(q)
    return out


# --------------------------------------------------------------------------- boilerplate
_BOILER_LINE = re.compile(
    r"^\s*(?:>>+|»\s|xem thêm\b|tin liên quan\b|đọc thêm\b|xem tiếp\b|xem chi tiết\b|xem video\b|"
    r"bài liên quan\b|tin cùng chuyên mục\b|tin mới nhất\b|mời (?:quý )?(?:bạn đọc|độc giả)\b|"
    r"bạn đọc (?:có thể )?(?:gửi|đóng góp|xem)\b|độc giả (?:có thể )?(?:gửi|xem)\b|"
    r"tủ sách\b|tri thức - znews\b|đọc sách không chỉ\b|"
    r"copyright\b|©|bản quyền\b|ghi rõ nguồn\b|không được sao chép\b|"
    r"theo dõi .{0,40}(?:trên|tại) (?:google news|facebook|zalo|youtube|tiktok)\b|"
    r"liên hệ quảng cáo\b|hotline\b|email:|tags?:|từ khóa:|chia sẻ bài viết\b|"
    r"video đang được xem nhiều\b|xem nhiều nhất\b|đường dây nóng\b)",
    re.IGNORECASE)
_BOILER_ANY = re.compile(
    r"(?:Tủ sách .{0,40}giới thiệu|giới thiệu độc giả Tủ sách|Tri Thức - Znews|"
    r"Mời quý độc giả|Bạn đọc có thể gửi|bấm (?:vào )?đây để|click (?:vào )?đây)",
    re.IGNORECASE)
_CREDIT_CUE = re.compile(r"^(?:theo\b|nguồn\b|\(|ảnh\b)|\(theo\b|ttxvn|\bvna\b", re.IGNORECASE)
_END_PUNCT = re.compile(r"[.!?…:;\"”’)\]»]\s*$")
_VNP_END = re.compile(r"\./\.\s*$")       # TTXVN/VietnamPlus end-of-article marker "./."


def _same_as_title(p, title):
    if not title:
        return False
    a, b = words(p), words(title)
    if not a or not b:
        return False
    if a == b:
        return True
    sa, sb = set(a), set(b)
    return len(a) <= len(b) + 3 and len(sa & sb) / max(len(sa | sb), 1) >= 0.85


def strip_boilerplate(paras, title=None, keep_credit_lines=True):
    """Remove boilerplate paragraphs. `paras` is a list of paragraph strings (or a text).

    Rules (all conservative):
    - drop a first paragraph that repeats the title (Dan Tri, VOV, VnExpress do this);
    - drop lines starting with 'Xem thêm', 'TIN LIÊN QUAN', 'Đọc thêm', '>>', copyright, promo
      blocks ('Tủ sách ...' of Znews), 'Theo dõi ... trên Google News', ...;
    - cut everything after the first paragraph ending with './.' (TTXVN/VietnamPlus end marker;
      what follows is usually related news) unless it is the last paragraph;
    - drop up to 3 trailing short lines without end punctuation and without commas (related-link
      titles, bare bylines), except lines that look like a source credit ('Theo ...', '(TTXVN)').
    """
    if isinstance(paras, str):
        paras = paragraphs(paras)
    out = []
    for i, p in enumerate(paras):
        if i == 0 and _same_as_title(p, title):
            continue
        if _BOILER_LINE.match(p) or _BOILER_ANY.search(p):
            continue
        out.append(p)
    for i, p in enumerate(out[:-1]):
        if _VNP_END.search(p) and i >= len(out) // 2:
            out = out[:i + 1]
            break
    dropped = 0
    while out and dropped < 3:
        p = out[-1]
        n = len(words(p))
        is_credit = bool(_CREDIT_CUE.search(p))
        if n <= 14 and "," not in p and not _END_PUNCT.search(p) and not (keep_credit_lines and is_credit):
            out.pop()
            dropped += 1
        else:
            break
    return out


def clean_paragraphs(body, title=None):
    return strip_boilerplate(paragraphs(body), title=title)


def clean_body(body, title=None):
    """Normalized body without boilerplate, paragraphs joined by '\\n'."""
    return "\n".join(clean_paragraphs(body, title))


def lead_tail(paras, n=2):
    """(lead, tail) = first n and last n paragraphs (tail excludes lead paragraphs)."""
    lead = paras[:n]
    tail = paras[max(n, len(paras) - n):]
    return "\n".join(lead), "\n".join(tail)
