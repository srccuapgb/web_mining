"""Blind labelling app for article pairs and story origins (Phase B, eval agent).

    NEWS_DB=data/news_v2.db .venv/bin/streamlit run app/label_app.py
    (gold lists: data/gold/pairs_gold.csv and data/gold/stories_gold.csv from analysis/sample_gold.py;
     override with env GOLD_DIR)

Pair mode: article A (earlier, left) and B (later, right) with title, outlet, publish time and body.
No similarity scores are shown. One of 5 labels + "common source" checkbox + note -> table `labels`
(annotator 'human:<name>'). Re-labelling a pair replaces your previous label. Shared sentences can be
highlighted only for pairs you have already labelled.
Story mode: articles of a story sorted by time with detected credits; pick the origin article or an
EXT:<id> source -> table `story_origin`.
"""
import html
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
from analysis.db import connect  # noqa: E402
from analysis.agreement import LABELS, common_source_tag, parse_common_source  # noqa: E402

GOLD_DIR = os.environ.get("GOLD_DIR", os.path.join("data", "gold"))
VN_TZ = timezone(timedelta(hours=7))
LABEL_HELP = {
    "verbatim": "verbatim — chép nguyên văn phần lớn",
    "near": "near — bản sao có chỉnh sửa (nhiều câu trùng nguyên văn)",
    "rewrite": "rewrite — viết lại, theo sát nội dung/cấu trúc/chi tiết riêng của A",
    "same_event": "same_event — đưa tin độc lập cùng sự kiện (hoặc cùng nguồn chung)",
    "unrelated": "unrelated — khác sự kiện",
}
DEFAULT_EXT = ["EXT:ttxvn", "EXT:chinhphu", "EXT:reuters", "EXT:afp", "EXT:other"]


# ================================================================ data helpers (no Streamlit)
def db_path():
    return os.environ.get("NEWS_DB", os.path.join("data", "news_v2.db"))


def normalize_annotator(name):
    """'Ngoc Anh' -> 'human:ngoc_anh'. Rejects empty, agent: and legacy names."""
    name = (name or "").strip()
    if name.startswith("human:"):
        name = name[len("human:"):]
    name = re.sub(r"\s+", "_", name.strip().lower())
    name = re.sub(r"[^\w.\-]", "", name)
    if not name:
        raise ValueError("empty annotator name")
    if name.startswith("agent") or name == "legacy":
        raise ValueError("reserved annotator name")
    return "human:" + name


def fmt_time(iso):
    if not iso:
        return "không rõ"
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return t.astimezone(VN_TZ).strftime("%d/%m/%Y %H:%M") + " (giờ VN)"
    except ValueError:
        return str(iso)


def load_gold(path):
    if not os.path.exists(path):
        return None
    df = pd.read_csv(path)
    return df.sort_values("order") if "order" in df.columns else df


def queue_options(gold):
    opts = ["overlap", "all"]
    if gold is not None and "slot" in gold.columns:
        opts += [f"slot:{s}" for s in sorted(int(x) for x in gold.slot.unique() if int(x) > 0)]
    return opts


def queue_ids(gold, queue, id_col="pair_id"):
    if gold is None or gold.empty:
        return []
    if queue == "overlap" and "overlap" in gold.columns:
        sel = gold[gold.overlap == 1]
    elif queue.startswith("slot:") and "slot" in gold.columns:
        sel = gold[gold.slot == int(queue.split(":")[1])]
    else:
        sel = gold
    return sel[id_col].astype(int).tolist()


def labelled_pairs(db, annotator):
    return {r[0] for r in db.execute("SELECT DISTINCT pair_id FROM labels WHERE annotator=?", (annotator,))}


def next_item(ids, done, skipped=()):
    """First id in queue order that is neither done nor skipped this session."""
    for i in ids:
        if i not in done and i not in skipped:
            return i
    return None


def fetch_pair(db, pair_id):
    """Both articles of a pair, WITHOUT any similarity feature."""
    row = db.execute("SELECT src_url, dst_url FROM pairs WHERE pair_id=?", (int(pair_id),)).fetchone()
    if not row:
        return None
    out = {"pair_id": int(pair_id)}
    for side, url in zip(("a", "b"), row):
        r = db.execute("SELECT url, outlet, title, published_at, body FROM articles WHERE url=?", (url,)).fetchone()
        out[side] = dict(zip(["url", "outlet", "title", "published_at", "body"], r)) if r else \
            {"url": url, "outlet": "?", "title": "(không tìm thấy bài)", "published_at": None, "body": ""}
    return out


def my_label(db, pair_id, annotator):
    r = db.execute("""SELECT label, note FROM labels WHERE pair_id=? AND annotator=?
                      ORDER BY created_at DESC, rowid DESC LIMIT 1""", (int(pair_id), annotator)).fetchone()
    return (r[0], r[1]) if r else (None, None)


def save_label(db, pair_id, annotator, label, common_source=False, source_name="", note=""):
    if label not in LABELS:
        raise ValueError(f"invalid label {label!r}")
    if not annotator.startswith("human:"):
        raise ValueError("annotator must start with human:")
    full_note = " ".join(x for x in [common_source_tag(source_name) if common_source else "",
                                     (note or "").strip()] if x)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.execute("DELETE FROM labels WHERE pair_id=? AND annotator=?", (int(pair_id), annotator))
    db.execute("INSERT INTO labels(pair_id, annotator, label, created_at, note) VALUES (?,?,?,?,?)",
               (int(pair_id), annotator, label, now, full_note))
    db.commit()


_SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")


def split_sentences(text):
    return [s.strip() for s in _SENT_SPLIT.split(text or "") if s.strip()]


def _norm_sent(s):
    return re.sub(r"\W+", " ", s.lower()).strip()


def shared_sentences(a, b, min_words=8):
    """Normalized sentences (>= min_words words) present in both texts."""
    na = {_norm_sent(s) for s in split_sentences(a) if len(s.split()) >= min_words}
    nb = {_norm_sent(s) for s in split_sentences(b) if len(s.split()) >= min_words}
    return na & nb


def body_html(text, shared=frozenset()):
    """Escaped HTML of a body; sentences in `shared` are wrapped in <mark>."""
    paras = []
    for para in (text or "").split("\n"):
        if not para.strip():
            continue
        parts = []
        for s in re.split(r"(?<=[.!?…])\s+", para.strip()):
            e = html.escape(s)
            parts.append(f"<mark>{e}</mark>" if shared and _norm_sent(s) in shared else e)
        paras.append("<p>" + " ".join(parts) + "</p>")
    return "\n".join(paras)


# ---- story mode
def labelled_stories(db, annotator):
    return {r[0] for r in db.execute("SELECT DISTINCT story_id FROM story_origin WHERE annotator=?", (annotator,))}


def story_articles(db, story_id):
    return pd.read_sql_query(
        """SELECT a.url, a.outlet, a.title, a.published_at, a.lead, a.body
           FROM stories s JOIN articles a ON a.url = s.url
           WHERE s.story_id = ? ORDER BY a.published_at IS NULL, a.published_at""",
        db, params=(int(story_id),))


def story_credits(db, urls):
    if not urls:
        return pd.DataFrame(columns=["url", "raw", "target_id", "target_kind", "position"])
    q = f"""SELECT url, raw, target_id, target_kind, position FROM credits
            WHERE url IN ({','.join('?' * len(urls))})"""
    return pd.read_sql_query(q, db, params=list(urls))


def ext_options(db, credits):
    opts = []
    for t, k in zip(credits.get("target_id", []), credits.get("target_kind", [])):
        if t and k != "outlet":
            opts.append(f"EXT:{t}")
    try:
        opts += [f"EXT:{r[0]}" for r in db.execute("SELECT outlet_id FROM outlets WHERE kind != 'outlet'")]
    except Exception:
        pass
    seen, out = set(), []
    for o in opts + DEFAULT_EXT:
        if o not in seen:
            seen.add(o)
            out.append(o)
    return out


def save_origin(db, story_id, annotator, origin, note=""):
    if not annotator.startswith("human:"):
        raise ValueError("annotator must start with human:")
    if not origin or not (origin.startswith("http") or origin.startswith("EXT:") or origin == "unclear"):
        raise ValueError(f"invalid origin {origin!r}")
    db.execute("DELETE FROM story_origin WHERE story_id=? AND annotator=?", (int(story_id), annotator))
    db.execute("INSERT INTO story_origin(story_id, annotator, origin, note) VALUES (?,?,?,?)",
               (int(story_id), annotator, origin, (note or "").strip()))
    db.commit()


# ================================================================ UI
CSS = """<style>
.article-body {max-height: 560px; overflow-y: auto; padding: 0.5rem 0.8rem;
               border: 1px solid rgba(128,128,128,0.35); border-radius: 6px; line-height: 1.55;}
.article-body mark {background: #ffe08a; color: inherit;}
</style>"""


def _article_panel(st, art, tag, shared=frozenset()):
    st.markdown(f"**{tag} · {html.escape(str(art['outlet']))}** · {fmt_time(art['published_at'])}")
    st.markdown(f"#### {html.escape(art['title'] or '')}")
    st.caption(art["url"])
    st.markdown(f"<div class='article-body'>{body_html(art['body'], shared)}</div>", unsafe_allow_html=True)


def pair_mode(st, db, annotator):
    gold = load_gold(os.path.join(GOLD_DIR, "pairs_gold.csv"))
    if gold is None:
        st.warning(f"Chưa có {GOLD_DIR}/pairs_gold.csv. Chạy: python analysis/sample_gold.py")
        return
    queue = st.sidebar.selectbox("Hàng đợi", queue_options(gold),
                                 help="overlap: mọi người cùng gán (tính đồng thuận); slot:k: phần riêng")
    ids = queue_ids(gold, queue)
    done = labelled_pairs(db, annotator)
    n_done = sum(1 for i in ids if i in done)
    st.sidebar.progress(n_done / len(ids) if ids else 0.0, text=f"{n_done}/{len(ids)} cặp đã gán")
    skipped = st.session_state.setdefault("skipped_pairs", set())

    mine = [i for i in ids if i in done]
    reopen = st.sidebar.selectbox("Mở lại cặp đã gán", ["—"] + [str(i) for i in mine])
    last = st.session_state.get("last_pair")
    if last is not None and reopen == "—":
        with st.expander(f"Kiểm tra cặp vừa gán #{last}", expanded=False):
            p = fetch_pair(db, last)
            lab, note = my_label(db, last, annotator)
            st.write(f"Nhãn của bạn: **{lab}** {note or ''}")
            if p and st.toggle("Hiện câu trùng (chỉ sau khi đã gán)", key=f"hl_last_{last}"):
                sh = shared_sentences(p["a"]["body"], p["b"]["body"])
                st.caption(f"{len(sh)} câu dài trùng nguyên văn")
                c1, c2 = st.columns(2)
                with c1:
                    _article_panel(st, p["a"], "A", sh)
                with c2:
                    _article_panel(st, p["b"], "B", sh)

    pid = int(reopen) if reopen != "—" else next_item(ids, done, skipped)
    if pid is None:
        st.success("Đã gán hết hàng đợi này. Cảm ơn!" + (" (còn cặp đã bỏ qua)" if skipped else ""))
        if skipped and st.button("Xem lại các cặp đã bỏ qua"):
            skipped.clear()
            st.rerun()
        return
    pair = fetch_pair(db, pid)
    if pair is None:
        st.error(f"pair_id {pid} không có trong bảng pairs")
        return
    prev_label, prev_note = my_label(db, pid, annotator)
    st.subheader(f"Cặp #{pid}" + (f" — đã gán: {prev_label}" if prev_label else ""))
    shared = frozenset()
    if prev_label and st.toggle("Hiện câu trùng", key=f"hl_{pid}"):
        shared = shared_sentences(pair["a"]["body"], pair["b"]["body"])
    c1, c2 = st.columns(2)
    with c1:
        _article_panel(st, pair["a"], "A (đăng trước)", shared)
    with c2:
        _article_panel(st, pair["b"], "B (đăng sau)", shared)

    cs_prev, cs_name_prev = parse_common_source(prev_note)
    with st.form(key=f"form_{pid}", clear_on_submit=True):
        label = st.radio("B so với A là:", LABELS, format_func=LABEL_HELP.get,
                         index=LABELS.index(prev_label) if prev_label in LABELS else None)
        cc1, cc2 = st.columns([1, 2])
        cs = cc1.checkbox("Nguồn chung (common source)", value=cs_prev)
        cs_name = cc2.text_input("Tên nguồn chung (ttxvn, chinhphu, bo-y-te...)", value=cs_name_prev or "")
        note = st.text_input("Ghi chú (tùy chọn; ví dụ: reverse, unsure)")
        b1, b2 = st.columns(2)
        submitted = b1.form_submit_button("Lưu nhãn", type="primary")
        skip = b2.form_submit_button("Bỏ qua")
    if submitted:
        if label is None:
            st.error("Chọn một nhãn trước khi lưu.")
        else:
            save_label(db, pid, annotator, label, cs, cs_name, note)
            st.session_state["last_pair"] = pid
            st.rerun()
    elif skip:
        skipped.add(pid)
        st.rerun()


def story_mode(st, db, annotator):
    gold = load_gold(os.path.join(GOLD_DIR, "stories_gold.csv"))
    if gold is None:
        st.warning(f"Chưa có {GOLD_DIR}/stories_gold.csv. Chạy: python analysis/sample_gold.py")
        return
    queue = st.sidebar.selectbox("Hàng đợi", queue_options(gold), key="story_queue")
    ids = queue_ids(gold, queue, "story_id")
    done = labelled_stories(db, annotator)
    n_done = sum(1 for i in ids if i in done)
    st.sidebar.progress(n_done / len(ids) if ids else 0.0, text=f"{n_done}/{len(ids)} câu chuyện đã gán")
    skipped = st.session_state.setdefault("skipped_stories", set())
    sid = next_item(ids, done, skipped)
    if sid is None:
        st.success("Đã gán hết hàng đợi này.")
        if skipped and st.button("Xem lại các câu chuyện đã bỏ qua"):
            skipped.clear()
            st.rerun()
        return
    arts = story_articles(db, sid)
    cred = story_credits(db, arts.url.tolist())
    st.subheader(f"Câu chuyện #{sid} — {len(arts)} bài, {arts.outlet.nunique()} tòa soạn")
    st.caption("Các bài xếp theo thời gian đăng. Chọn bài gốc (có tác nghiệp gốc) hoặc nguồn ngoài EXT:<id>.")
    options, labels = [], {}
    for k, a in enumerate(arts.itertuples(index=False), 1):
        cr = cred[cred.url == a.url]
        cr_txt = "; ".join(f"“{r.raw}” → {r.target_id or '?'}" for r in cr.itertuples()) or "không phát hiện"
        with st.expander(f"#{k} · {fmt_time(a.published_at)} · {a.outlet} · {a.title}", expanded=k <= 3):
            st.markdown(f"**Ghi nguồn phát hiện:** {html.escape(cr_txt)}")
            st.caption(a.url)
            st.markdown(f"<div class='article-body'>{body_html(a.body or a.lead or '')}</div>",
                        unsafe_allow_html=True)
        options.append(a.url)
        labels[a.url] = f"#{k} {a.outlet} · {fmt_time(a.published_at)} · {(a.title or '')[:80]}"
    ext = ext_options(db, cred)
    for e in ext + ["unclear"]:
        options.append(e)
        labels[e] = e + (" (không xác định được / đưa tin độc lập)" if e == "unclear" else "")
    with st.form(key=f"story_{sid}", clear_on_submit=True):
        origin = st.radio("Nguồn gốc của câu chuyện", options, format_func=labels.get, index=None)
        other = st.text_input("Nguồn EXT khác (ví dụ EXT:bocongan) — ghi đè lựa chọn trên nếu điền")
        note = st.text_input("Lý do ngắn (ghi nguồn, chi tiết độc quyền, thời gian)")
        b1, b2 = st.columns(2)
        submitted = b1.form_submit_button("Lưu", type="primary")
        skip = b2.form_submit_button("Bỏ qua")
    if submitted:
        choice = other.strip() if other.strip() else origin
        if choice and not choice.startswith(("http", "EXT:", "unclear")):
            choice = "EXT:" + choice
        if not choice:
            st.error("Chọn một nguồn gốc.")
        else:
            save_origin(db, sid, annotator, choice, note)
            st.rerun()
    elif skip:
        skipped.add(sid)
        st.rerun()


def main():
    import streamlit as st
    st.set_page_config(page_title="Gán nhãn — Fingerprints of News", layout="wide")
    st.markdown(CSS, unsafe_allow_html=True)
    st.sidebar.title("Gán nhãn")
    st.sidebar.caption(f"DB: {db_path()}")
    raw = st.sidebar.text_input("Tên người gán", value=st.session_state.get("annotator_raw", ""),
                                help="Tự thêm tiền tố human:")
    st.session_state["annotator_raw"] = raw
    mode = st.sidebar.radio("Chế độ", ["Cặp bài (pair)", "Nguồn gốc câu chuyện (story)"])
    st.sidebar.markdown("[Hướng dẫn gán nhãn](docs/annotation_guideline.md) — `docs/annotation_guideline.md`")
    if not raw.strip():
        st.info("Nhập tên của bạn ở thanh bên để bắt đầu. Đọc docs/annotation_guideline.md trước khi gán.")
        return
    try:
        annotator = normalize_annotator(raw)
    except ValueError as e:
        st.sidebar.error(str(e))
        return
    st.sidebar.write(f"Annotator: `{annotator}`")
    if not os.path.exists(db_path()):
        st.error(f"Không tìm thấy cơ sở dữ liệu {db_path()} (đặt biến môi trường NEWS_DB).")
        return
    db = connect(db_path())
    if mode.startswith("Cặp"):
        pair_mode(st, db, annotator)
    else:
        story_mode(st, db, annotator)


if __name__ == "__main__":
    main()
