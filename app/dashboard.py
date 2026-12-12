"""The Fingerprints of News — dashboard (Streamlit).

    streamlit run app/dashboard.py
    NEWS_DB=data/news_v2.db RESULTS_DIR=data/results streamlit run app/dashboard.py

Reads data/news_v2.db READ-ONLY and the CSV/PNG/JSON outputs in data/results (see scripts/run_pipeline.sh).
Edges mean TEXT PROPAGATION (docs/DECISIONS.md D9-D10), never an accusation of copying.
"""
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard_utils as U  # noqa: E402

st.set_page_config(page_title="The Fingerprints of News", layout="wide")

EDGE_NOTE = (
    "**Ý nghĩa của cạnh (edge meaning).** Một cạnh A → B nghĩa là *văn bản của B lan truyền từ A, trực tiếp hoặc "
    "qua một nguồn chung không được ghi* (text propagation: \"B's text propagated from A, directly or via an "
    "uncredited common source\"). Đây **không** phải là cáo buộc đạo văn/sao chép. Cạnh *credited* = B ghi nguồn A; "
    "*uncredited* = không ghi nguồn. Nguồn ngoài được ghi (TTXVN, Reuters, …) là nút `EXT:<id>`."
)
LIMIT_NOTE = (
    "**Giới hạn (limitation).** Các thông cáo chính thức (bộ, ngành, công an, thời tiết…) không được ghi nguồn "
    "thì không nhìn thấy được: khi hai tòa soạn cùng dùng một thông cáo như vậy, mạng lưới sẽ hiện cạnh giữa bài "
    "đăng sớm hơn và bài đăng muộn hơn. Theo nhãn của các agent, ~89% cặp có độ chứa (containment) cao được đánh "
    "giá là *nguồn chung* (common source). Nhãn hiện tại do agent LLM gán (tạm thời), chưa phải nhãn người."
)

PAGES = ["Tổng quan", "Câu chuyện", "So sánh cặp bài", "Hồ sơ tòa soạn", "Mạng lưới", "Kết quả"]


# --------------------------------------------------------------------------- cached loaders
@st.cache_data(ttl=3600, show_spinner=False)
def c_overview():
    return U.overview_counts()


@st.cache_data(ttl=3600, show_spinner="Đang tải danh sách câu chuyện…")
def c_story_index():
    return U.story_index()


@st.cache_data(ttl=3600, show_spinner=False)
def c_story(story_id, with_body=False):
    arts = U.story_articles(story_id, with_body=with_body)
    urls = arts["url"].tolist()
    return arts, U.story_edges(story_id), U.story_credits(urls), U.story_pairs(urls)


@st.cache_data(ttl=3600, show_spinner=False)
def c_csv(name):
    return U.read_csv(name)


@st.cache_data(ttl=3600, show_spinner=False)
def c_json(name):
    return U.read_json(name)


@st.cache_data(ttl=3600, show_spinner=False)
def c_outlet_names():
    try:
        df = U.query("SELECT outlet_id, name, kind FROM outlets")
        return dict(zip(df["outlet_id"], df["name"]))
    except Exception:
        return {}


def missing(name):
    st.info(f"Chưa có file kết quả `{name}` trong `{U.results_dir()}` — hãy chạy pipeline (scripts/run_pipeline.sh).")


def hbar(df, x, y, title=None, fmt=".3f", color=U.SERIES[0], height=None):
    """Horizontal bar chart, sorted by value, with tooltip (single series -> no legend)."""
    h = height or max(160, 26 * len(df))
    return (alt.Chart(df).mark_bar(color=color, cornerRadiusEnd=4, height={"band": 0.75})
            .encode(x=alt.X(f"{x}:Q", title=title or x),
                    y=alt.Y(f"{y}:N", sort="-x", title=None),
                    tooltip=[alt.Tooltip(f"{y}:N"), alt.Tooltip(f"{x}:Q", format=fmt)])
            .properties(height=h))


def stacked_credit_bar(df, y):
    """Credited vs uncredited counts per row of `df` (columns y, credited, uncredited)."""
    m = df.melt(id_vars=[y], value_vars=["credited", "uncredited"], var_name="loại", value_name="số cạnh")
    order = df.sort_values("count", ascending=False)[y].tolist()
    return (alt.Chart(m).mark_bar(height={"band": 0.75}, stroke="#ffffff", strokeWidth=2)
            .encode(x=alt.X("số cạnh:Q", stack="zero", title="số cạnh trong cây (tree edges)"),
                    y=alt.Y(f"{y}:N", sort=order, title=None),
                    color=alt.Color("loại:N", scale=alt.Scale(domain=["credited", "uncredited"],
                                                             range=[U.CREDITED_COLOR, U.UNCREDITED_COLOR]),
                                    legend=alt.Legend(orient="top", title=None)),
                    tooltip=[f"{y}:N", "loại:N", "số cạnh:Q"])
            .properties(height=max(140, 26 * len(df))))


def story_label(idx_row):
    return (f"#{idx_row.story_id} · {idx_row.first_vn:%Y-%m-%d} · {idx_row.n_articles} bài/{idx_row.n_outlets} tòa soạn · "
            f"{U.short(idx_row.title, 90)}")


def default_story(idx):
    if "story_id" in st.session_state and st.session_state["story_id"] in set(idx["story_id"]):
        return st.session_state["story_id"]
    return int(idx.sort_values(["n_outlets", "n_articles"], ascending=False).iloc[0]["story_id"])


# --------------------------------------------------------------------------- pages
def page_overview():
    st.title("The Fingerprints of News — Tổng quan (overview)")
    st.caption("Mạng lan truyền văn bản (text-propagation network) giữa 9 báo điện tử Việt Nam, 09/11–07/12/2026.")
    st.markdown(EDGE_NOTE)
    st.warning(LIMIT_NOTE)

    per_outlet, totals, edges = c_overview()
    c = st.columns(6)
    c[0].metric("Bài viết OK (articles)", f"{totals['articles_ok']:,}")
    c[1].metric("Câu chuyện (stories)", f"{totals['stories']:,}", help="Thành phần liên thông ≥ 2 tòa soạn")
    c[2].metric("Bài trong câu chuyện", f"{totals['story_articles']:,}")
    c[3].metric("Cặp ứng viên (pairs)", f"{totals['pairs']:,}")
    c[4].metric("Cặp p ≥ 0.5", f"{totals['pairs_p05']:,}")
    c[5].metric("Ghi nguồn (text credits)", f"{totals['credits_text']:,}")

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Dữ liệu theo tòa soạn (per outlet)")
        t = per_outlet.copy()
        t["Từ (UTC+7)"] = U.to_vn(t["first_pub"]).dt.strftime("%Y-%m-%d")
        t["Đến (UTC+7)"] = U.to_vn(t["last_pub"]).dt.strftime("%Y-%m-%d")
        t = t.rename(columns={"outlet": "Tòa soạn", "ok": "OK", "dup": "Trùng lặp (dup)", "pending": "Chưa tải (pending)",
                              "failed": "Lỗi/rỗng"}).drop(columns=["first_pub", "last_pub"])
        st.dataframe(t, hide_index=True, width="stretch")
        part = per_outlet[per_outlet["pending"] > 0]["outlet"].tolist()
        if part:
            st.caption("Thu thập chưa xong (partial crawl): " + ", ".join(part) +
                       " — xem D6 (VOV, Crawl-delay 20 s) và D8 (Dân Trí bị giới hạn tốc độ).")
    with right:
        st.subheader("Số bài OK")
        st.altair_chart(hbar(per_outlet, "ok", "outlet", "bài viết OK", fmt=","), width="stretch")

    st.subheader("Cạnh trong cây lan truyền (tree edges)")
    if edges.empty:
        st.info("Bảng `edges` trống — chạy build_trees.py run.")
    else:
        e = edges.copy()
        e["loại"] = e.apply(lambda r: {"derived": "bài → bài (derived)", "external": "EXT → bài (external)",
                                       "root": "ROOT → nút (không có nguồn)"}[r.edge_type] +
                            ("" if r.edge_type == "root" else (" · credited" if r.credited else " · uncredited")), axis=1)
        st.dataframe(e[["loại", "n"]].rename(columns={"n": "số cạnh"}), hide_index=True)

    st.subheader("Mô hình xác suất cạnh (edge model, D10)")
    m = c_json("edge_model.json")
    if not m:
        missing("edge_model.json")
        return
    st.markdown(f"P(edge) = **{m.get('chosen', 'P(same story) × P(text reuse)')}**")
    k = st.columns(4)
    ss, tr = m.get("same_story_cv", {}), m.get("text_reuse_cv_on_human_legacy", {})
    k[0].metric("P(same story) — CV AUC", f"{ss.get('auc', float('nan')):.3f}", help=f"n = {ss.get('n')} (agent labels)")
    k[1].metric("P(text reuse) — CV AUC", f"{tr.get('auc', float('nan')):.3f}",
                help=f"n = {tr.get('n')} human:legacy (không mù — annotators saw overlap5)")
    k[2].metric("Cặp p ≥ 0.5", f"{m.get('pairs_p_ge_0.5', 0):,}")
    k[3].metric("Nhãn huấn luyện (agent)", f"{m.get('n_train', '?')} cặp")
    rows = []
    for name, d in (m.get("baselines") or {}).items():
        rows.append({"mô hình": f"baseline: {name}", **d})
    for name, d in (m.get("reuse_v1_cv") or {}).items():
        rows.append({"mô hình": f"reuse_v1 (D9) {name}", **d})
    for key in ["same_story_cv", "text_reuse_cv_on_human_legacy", "product_vs_agent_reuse_v1",
                "legacy_human_derived_cont_alone"]:
        if key in m:
            rows.append({"mô hình": key, **m[key]})
    if rows:
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    with st.expander("Hệ số (coefficients) và phân phối p"):
        st.json({k: m[k] for k in ["story_coef", "reuse_coef", "p_distribution_all_pairs"] if k in m})


def page_story():
    st.title("Câu chuyện (story explorer)")
    idx = c_story_index()
    if idx.empty:
        st.info("Chưa có câu chuyện nào (bảng `stories` trống).")
        return
    f1, f2, f3, f4 = st.columns([3, 3, 2, 2])
    kw = f1.text_input("Từ khóa trong tiêu đề (không dấu cũng được)", key="kw")
    outs = f2.multiselect("Có tòa soạn (outlet)", U.OUTLET_ORDER, key="story_outlets")
    dmin, dmax = idx["first_vn"].min().date(), idx["first_vn"].max().date()
    dr = f3.date_input("Ngày đăng đầu tiên (UTC+7)", value=(dmin, dmax), min_value=dmin, max_value=dmax, key="dr")
    sort = f4.selectbox("Sắp xếp", ["Nhiều tòa soạn nhất", "Nhiều bài nhất", "Mới nhất", "Cũ nhất"], key="sort")
    d_from, d_to = (dr[0], dr[1]) if isinstance(dr, (tuple, list)) and len(dr) == 2 else (None, None)
    res = U.filter_stories(idx, kw, outs, d_from, d_to)
    by = {"Nhiều tòa soạn nhất": (["n_outlets", "n_articles"], False), "Nhiều bài nhất": (["n_articles"], False),
          "Mới nhất": (["first_pub"], False), "Cũ nhất": (["first_pub"], True)}[sort]
    res = res.sort_values(by[0], ascending=by[1])
    st.caption(f"{len(res):,} câu chuyện khớp (hiển thị tối đa 500).")
    if res.empty:
        st.info("Không có câu chuyện nào khớp bộ lọc.")
        return
    res = res.head(500)
    ids = res["story_id"].tolist()
    cur = st.session_state.get("story_id")
    labels = {r.story_id: story_label(r) for r in res.itertuples()}
    sid = st.selectbox("Chọn câu chuyện", ids, index=ids.index(cur) if cur in ids else 0,
                       format_func=lambda i: labels[i], key="story_pick")
    st.session_state["story_id"] = int(sid)
    render_story(int(sid))


def render_story(sid):
    arts, edges, credits, pairs = c_story(sid)
    tl = U.timeline(arts, credits, edges)

    st.subheader("(c) Nguồn gốc dự đoán (predicted origin) vs. bài đăng đầu tiên (first published)")
    first = U.first_published(arts)
    origins = c_csv("story_origins_pred.csv")
    by_url = arts.set_index("url").to_dict("index")
    o1, o2, o3 = st.columns([2, 2, 1])
    o2.markdown(f"**Đăng đầu tiên:** {first['outlet']} · {first['time_vn']} (UTC+7)  \n[{first['title']}]({first['url']})")
    if origins is None:
        o1.info("Thiếu story_origins_pred.csv")
    else:
        row = origins[origins["story_id"] == sid]
        if row.empty:
            o1.info("Không có dự đoán nguồn gốc cho câu chuyện này (story id có thể đã đổi, D11).")
        else:
            r = row.iloc[0]
            if U.is_ext(r["origin"]):
                o1.markdown(f"**Nguồn gốc dự đoán:** `{r['origin']}` (nguồn ngoài được ghi nguồn)  \n"
                            f"cây con (subtree): {int(r['origin_subtree'])} bài / {int(r['n_articles'])}")
            else:
                a = by_url.get(r["origin"], {})
                o1.markdown(f"**Nguồn gốc dự đoán:** {r['origin_outlet']} · {a.get('time_vn', '')}  \n"
                            f"[{a.get('title', r['origin'])}]({r['origin']})  \n"
                            f"cây con (subtree): {int(r['origin_subtree'])} bài / {int(r['n_articles'])}")
            same = r["origin"] == first["url"]
            o3.metric("Trùng với bài đầu tiên?", "Có" if same else "Không")
    cas = c_csv("cascades.csv")
    if cas is not None:
        cr = cas[cas["story_id"] == sid]
        if len(cr):
            r = cr.iloc[0]
            k = st.columns(5)
            k[0].metric("Cascade size", int(r["cascade_size"]))
            k[1].metric("Độ sâu (depth)", int(r["depth"]))
            k[2].metric("Structural virality", "—" if pd.isna(r["structural_virality"]) else f"{r['structural_virality']:.2f}")
            k[3].metric("Đến tòa soạn thứ 3 (t3, giờ)", "—" if pd.isna(r["t3_h"]) else f"{r['t3_h']:.1f}")
            k[4].metric("Tỉ lệ ghi nguồn", "—" if pd.isna(r["share_credited"]) else f"{r['share_credited']:.0%}")

    st.subheader("(a) Dòng thời gian (timeline)")
    st.dataframe(tl, hide_index=True, width="stretch",
                 column_config={"Link": st.column_config.LinkColumn("Link", display_text="mở bài ↗"),
                                "p (P edge)": st.column_config.NumberColumn(format="%.3f")})

    st.subheader("(b) Cây lan truyền (propagation tree)")
    st.caption("Màu nút = tòa soạn; hộp xám = nguồn ngoài (EXT); ROOT ẩn (các nút trên cùng không có nguồn trong "
               "câu chuyện). Cạnh xanh liền = credited, cạnh cam nét đứt = uncredited; p = P(edge). Di chuột để xem tiêu đề.")
    legend = " ".join(f'<span style="display:inline-block;width:10px;height:10px;border-radius:50%;background:{c};'
                      f'margin:0 4px 0 10px"></span>{o}' for o, c in U.OUTLET_COLORS.items() if o in set(arts["outlet"]))
    st.markdown(legend, unsafe_allow_html=True)
    height = min(900, 260 + 40 * len(arts))
    st.iframe(U.tree_html(arts, edges, height=height), height=height + 20)


def page_pairs():
    st.title("So sánh cặp bài (pair viewer)")
    st.caption("Câu trùng = câu giống hệt sau chuẩn hóa (chữ thường, bỏ dấu câu) và có ≥ 8 từ, được tô sáng. "
               "Văn bản đã loại bỏ phần thừa (boilerplate).")
    idx = c_story_index()
    if idx.empty:
        st.info("Chưa có câu chuyện nào.")
        return
    ids = idx.sort_values(["n_outlets", "n_articles"], ascending=False)["story_id"].tolist()
    sid0 = default_story(idx)
    labels = {r.story_id: story_label(r) for r in idx.itertuples()}
    sid = st.selectbox("Câu chuyện (chọn ở trang Câu chuyện hoặc tại đây)", ids, index=ids.index(sid0),
                       format_func=lambda i: labels[i], key="pair_story")
    sid = int(sid)
    st.session_state["story_id"] = sid
    arts, edges, credits, pairs = c_story(sid, with_body=True)
    if len(arts) < 2:
        st.info("Câu chuyện có ít hơn 2 bài.")
        return
    urls = arts["url"].tolist()
    a0, b0 = U.default_pair(edges, pairs)
    by_url = arts.set_index("url").to_dict("index")
    fmt = lambda u: f"{by_url[u]['outlet']} · {by_url[u]['time_vn']} · {U.short(by_url[u]['title'], 70)}"  # noqa: E731
    c1, c2 = st.columns(2)
    ua = c1.selectbox("Bài A", urls, index=urls.index(a0) if a0 in urls else 0, format_func=fmt, key=f"pa_{sid}")
    ub = c2.selectbox("Bài B", urls, index=urls.index(b0) if b0 in urls else 1, format_func=fmt, key=f"pb_{sid}")
    if ua == ub:
        st.warning("Hãy chọn hai bài khác nhau.")
        return
    A, B = by_url[ua], by_url[ub]
    pa, pb = U.clean_paragraphs(A["body"], A["title"]), U.clean_paragraphs(B["body"], B["title"])
    shared = U.shared_sentence_keys(pa, pb)
    pr = U.find_pair(pairs, ua, ub)
    e = edges[((edges["src_node"] == ua) & (edges["dst_node"] == ub)) | ((edges["src_node"] == ub) & (edges["dst_node"] == ua))]
    k = st.columns(4)
    k[0].metric("Câu trùng (shared sentences)", len(shared))
    k[1].metric("P(edge)", "—" if pr is None or pd.isna(pr.get("p_derived")) else f"{pr['p_derived']:.3f}")
    k[2].metric("Cạnh trong cây?", "Có" if len(e) else "Không")
    if len(e):
        r = e.iloc[0]
        k[3].metric("Chiều / ghi nguồn", f"{by_url[r['src_node']]['outlet']} → {by_url[r['dst_node']]['outlet']}",
                    "credited" if r["credited"] else "uncredited", delta_color="off")
    cs = U.credit_summary(credits)
    l, r = st.columns(2)
    for col, u, art, paras in [(l, ua, A, pa), (r, ub, B, pb)]:
        with col:
            st.markdown(f"**{art['outlet']}** · {art['time_vn']} (UTC+7) · [link]({u})  \n### {art['title']}")
            if cs.get(u):
                st.caption("Ghi nguồn (credits): " + cs[u])
            st.markdown(U.highlight_html(paras, shared), unsafe_allow_html=True)
    st.subheader("Đặc trưng của cặp (pair features)")
    if pr is None:
        st.info("Hai bài này không phải là cặp ứng viên (không có trong bảng `pairs`).")
    else:
        st.caption(f"pair_id {int(pr['pair_id'])}: A (src, đăng trước) = {pr['src_outlet']}, B (dst) = {pr['dst_outlet']}")
        st.dataframe(U.pair_feature_table(pr), hide_index=True)
    with st.expander("Tất cả cặp ứng viên trong câu chuyện"):
        if pairs.empty:
            st.write("—")
        else:
            show = pairs[["pair_id", "src_outlet", "dst_outlet", "delay_hours", "cosine", "cont_dst_in_src",
                          "shared_sents", "p_derived"]].sort_values("p_derived", ascending=False)
            st.dataframe(show, hide_index=True, width="stretch")


RANK_COLS = {
    "node": "Tòa soạn / nguồn", "pagerank": "PageRank (originality)", "authority": "HITS authority",
    "hub": "HITS hub", "betweenness": "Betweenness", "first_share": "Tỉ lệ đăng đầu (first_share)",
    "borda": "Borda", "credit_rate": "Tỉ lệ ghi nguồn (credit_rate)", "cdi": "Credit Deficit Index",
    "n_stories": "Số câu chuyện", "out_w": "Cạnh lan đi (out_w)", "in_w": "Cạnh nhận (in_w)",
    "louvain": "Community (Louvain)", "owner_group": "Cơ quan chủ quản",
}


def page_outlets():
    st.title("Hồ sơ tòa soạn (outlet profiles)")
    rk = c_csv("outlet_ranking.csv")
    if rk is None:
        missing("outlet_ranking.csv")
        return
    show_ext = st.toggle("Hiện cả nguồn ngoài (EXT)", value=False)
    t = rk if show_ext else rk[~rk["node"].astype(str).str.startswith("EXT:")]
    cols = [c for c in RANK_COLS if c in t.columns]
    st.dataframe(t[cols].rename(columns=RANK_COLS).sort_values("PageRank (originality)", ascending=False),
                 hide_index=True, width="stretch",
                 column_config={v: st.column_config.NumberColumn(format="%.3f") for k, v in RANK_COLS.items()
                                if k not in ("node", "owner_group", "louvain", "n_stories", "out_w", "in_w")})
    st.caption("PageRank/HITS trên đồ thị trích dẫn (citation graph) B → A = \"văn bản của B lan truyền từ A\". "
               "first_share và Borda là baseline theo thứ tự đăng. credit_rate: tỉ lệ cạnh mà tòa soạn (bên nhận) ghi nguồn.")
    metric_opts = [c for c in ["pagerank", "authority", "hub", "betweenness", "first_share", "borda", "credit_rate", "cdi"]
                   if c in t.columns]
    mcol = st.selectbox("Biểu đồ theo chỉ số", metric_opts, format_func=lambda c: RANK_COLS.get(c, c), key="rank_metric")
    st.altair_chart(hbar(t[["node", mcol]].dropna(), mcol, "node", RANK_COLS.get(mcol, mcol)), width="stretch")

    st.subheader("Hồ sơ một tòa soạn")
    oe = c_csv("outlet_edges.csv")
    outlets = [o for o in U.OUTLET_ORDER if o in set(rk["node"])] or rk["node"].tolist()
    o = st.selectbox("Tòa soạn", outlets, key="profile_outlet")
    r = rk[rk["node"] == o].iloc[0]
    k = st.columns(6)
    for i, (c, f) in enumerate([("pagerank", ".3f"), ("authority", ".3f"), ("hub", ".3f"), ("first_share", ".0%"),
                                ("credit_rate", ".0%"), ("n_stories", ",.0f")]):
        if c in r and pd.notna(r[c]):
            k[i].metric(RANK_COLS.get(c, c), format(float(r[c]), f))
    if pd.notna(r.get("owner_group")):
        st.caption(f"Cơ quan chủ quản (owner group): {r['owner_group']} · {c_outlet_names().get(o, '')}")
    acc = c_csv("outlet_accelerator.csv")
    if acc is not None and o in set(acc["outlet"]):
        a = acc[acc["outlet"] == o].iloc[0]
        st.caption(f"Accelerator: {a['accel']:.2f}× (median D2 {a['median_d2_h']:.1f} h vs baseline "
                   f"{a['baseline_median_d2_h']:.1f} h) — mô tả, không phải quan hệ nhân quả.")
    if oe is None:
        missing("outlet_edges.csv")
        return
    src = oe[oe["dst_outlet"] == o].sort_values("count", ascending=False).head(12)
    dst = oe[oe["src_outlet"] == o].sort_values("count", ascending=False).head(12)
    l, rr = st.columns(2)
    with l:
        st.markdown(f"**Nguồn văn bản mà {o} nhận (text propagated from → {o})**")
        if src.empty:
            st.write("—")
        else:
            st.altair_chart(stacked_credit_bar(src, "src_outlet"), width="stretch")
            st.caption(f"Tổng: {int(src['credited'].sum())} credited / {int(src['uncredited'].sum())} uncredited (top 12)")
    with rr:
        st.markdown(f"**Văn bản của {o} lan đến (text propagates {o} → …)**")
        if dst.empty:
            st.write("—")
        else:
            st.altair_chart(stacked_credit_bar(dst, "dst_outlet"), width="stretch")
            st.caption(f"Tổng: {int(dst['credited'].sum())} credited / {int(dst['uncredited'].sum())} uncredited (top 12)")
    tin = oe[oe["dst_outlet"] == o][["credited", "uncredited"]].sum()
    st.caption(f"Toàn bộ cạnh {o} nhận: {int(tin['credited'])} credited, {int(tin['uncredited'])} uncredited. "
               "Uncredited = văn bản lan truyền từ nguồn trực tiếp hoặc qua nguồn chung không được ghi (D9).")


def page_network():
    st.title("Mạng lưới tòa soạn (outlet network)")
    rk, oe = c_csv("outlet_ranking.csv"), c_csv("outlet_edges.csv")
    if rk is None or oe is None:
        missing("outlet_ranking.csv / outlet_edges.csv")
        return
    ext_pr = rk[rk["node"].astype(str).str.startswith("EXT:")]["pagerank"]
    c1, c2 = st.columns(2)
    thr = c1.slider("Hiện nút EXT có PageRank ≥", 0.0, float(max(ext_pr.max() if len(ext_pr) else 0.1, 0.02)), 0.02,
                    step=0.005, format="%.3f", key="ext_thr")
    min_count = c2.slider("Chỉ hiện cạnh có số lượng ≥", 1, int(max(oe["count"].max(), 2)), 5, key="min_count")
    html, comm, n_nodes, n_edges = U.outlet_network_html(rk, oe, thr, min_count)
    st.caption(f"{n_nodes} nút, {n_edges} cạnh. Cỡ nút = PageRank; màu = cộng đồng Louvain; hộp xám = nguồn ngoài; "
               "độ dày cạnh = số cạnh cây (A → B: văn bản lan từ A sang B). Kéo/zoom để xem; di chuột lên cạnh để xem "
               "credited/uncredited.")
    cm = c_csv("communities.csv")
    if comm:
        parts = []
        for cid, color in comm.items():
            members = ", ".join(cm[cm["louvain"] == cid]["outlet"]) if cm is not None else ""
            parts.append(f'<span style="display:inline-block;width:10px;height:10px;border-radius:50%;'
                         f'background:{color};margin:0 4px 0 12px"></span>Community {cid}: {members}')
        st.markdown(" ".join(parts), unsafe_allow_html=True)
    st.iframe(html, height=660)
    st.subheader("Cộng đồng (communities)")
    l, r = st.columns([3, 2])
    with l:
        if cm is None:
            missing("communities.csv")
        else:
            st.dataframe(cm, hide_index=True, width="stretch")
    with r:
        ce = c_csv("community_eval.csv")
        if ce is None:
            missing("community_eval.csv")
        else:
            st.dataframe(ce, hide_index=True, width="stretch")
            st.caption("NMI/ARI so với cơ quan chủ quản (owner_group). Modularity thấp: mạng gần như đầy đủ.")
    png = U.results_dir() / "outlet_network.png"
    if png.exists():
        with st.expander("Hình tĩnh (outlet_network.png)"):
            st.image(str(png))


METHOD_ORDER = ["arborescence", "pagerank", "first_credit", "hits", "borda", "first"]


def page_results():
    st.title("Kết quả (results)")
    st.subheader("Thí nghiệm nhiễu thời gian (publish-time noise experiment)")
    ne = c_csv("noise_experiment.csv")
    if ne is None:
        missing("noise_experiment.csv")
    else:
        n = int(ne["n_stories"].max()) if "n_stories" in ne else None
        st.info(f"Đánh giá trên n = {n} câu chuyện có nhãn nguồn gốc trong bộ gold của nhóm (bỏ các câu chuyện "
                "'unclear'). Nhiều nguồn gốc là thông cáo không được ghi nguồn nên không có trong đồ thị: không phương "
                "pháp nào đạt được Acc@1 = 1. Khoảng tin cậy rộng, chỉ nên đọc như xu hướng.")
        metric = st.radio("Chỉ số", ["acc1", "mrr"], horizontal=True, key="noise_metric",
                          format_func=lambda m: {"acc1": "Acc@1", "mrr": "MRR"}[m])
        methods = [m for m in METHOD_ORDER if m in set(ne["method"])] + \
                  sorted(set(ne["method"]) - set(METHOD_ORDER))
        lo, hi = f"{metric}_lo", f"{metric}_hi"
        tips = ["method:N", "sigma_min:Q", alt.Tooltip(f"{metric}:Q", format=".3f")]
        if lo in ne and hi in ne:
            tips += [alt.Tooltip(f"{lo}:Q", format=".3f", title="95% CI lo"),
                     alt.Tooltip(f"{hi}:Q", format=".3f", title="95% CI hi")]
        color = alt.Color("method:N", scale=alt.Scale(domain=methods, range=U.SERIES[:len(methods)]),
                          legend=alt.Legend(title="Phương pháp", orient="right"))
        base = alt.Chart(ne).encode(x=alt.X("sigma_min:Q", title="σ nhiễu thời gian (phút)"),
                                    y=alt.Y(f"{metric}:Q", title=metric, scale=alt.Scale(domain=[0, 1])),
                                    color=color, tooltip=tips)
        chart = base.mark_line(strokeWidth=2) + base.mark_point(size=60, filled=True, stroke="#ffffff", strokeWidth=1)
        st.altair_chart(chart.properties(height=360), width="stretch")
        with st.expander("Bảng số liệu (table view)"):
            st.dataframe(ne, hide_index=True, width="stretch")

    st.subheader("Cascade (cây lan truyền)")
    cs = c_csv("cascades_summary.csv")
    if cs is None:
        missing("cascades_summary.csv")
    else:
        top = cs[cs["group_by"].isin(["all", "origin_type"])]
        st.dataframe(top, hide_index=True, width="stretch")
        sec = cs[cs["group_by"] == "section"].sort_values("n_stories", ascending=False)
        min_n = st.slider("Chuyên mục (section) có ít nhất n câu chuyện", 1, int(max(sec["n_stories"].max(), 1)) if len(sec) else 1,
                          min(20, int(sec["n_stories"].max())) if len(sec) else 1, key="sec_min")
        st.dataframe(sec[sec["n_stories"] >= min_n], hide_index=True, width="stretch")
    imgs = [("cascade_size_ccdf.png", "CCDF kích thước cascade"), ("time_to_k.png", "Thời gian đến tòa soạn thứ k")]
    cols = st.columns(2)
    for col, (f, cap) in zip(cols, imgs):
        p = U.results_dir() / f
        with col:
            if p.exists():
                st.image(str(p), caption=cap)
            else:
                missing(f)
    acc = c_csv("outlet_accelerator.csv")
    if acc is not None:
        st.markdown("**Outlet accelerator** (accel > 1: sau khi tòa soạn này đăng, hai tòa soạn tiếp theo đến nhanh hơn "
                    "bình thường; mô tả, không phải nhân quả)")
        st.dataframe(acc, hide_index=True, width="stretch")

    st.subheader("Tương quan thứ hạng (rank correlations)")
    rc = c_csv("rank_correlations.csv")
    if rc is None:
        missing("rank_correlations.csv")
    else:
        stat = st.radio("Hệ số", ["kendall_tau", "spearman_rho"], horizontal=True, key="rc_stat")
        names = list(dict.fromkeys(rc["a"].tolist() + rc["b"].tolist()))
        mat = pd.DataFrame(index=names, columns=names, dtype=float)
        for r in rc.itertuples():
            v = getattr(r, stat)
            mat.loc[r.a, r.b] = v
            mat.loc[r.b, r.a] = v
        for nm in names:
            mat.loc[nm, nm] = 1.0
        try:
            st.dataframe(mat.style.background_gradient(cmap="RdBu", vmin=-1, vmax=1).format("{:.2f}", na_rep="—"),
                         width="stretch")
        except Exception:
            st.dataframe(mat.round(2), width="stretch")
        st.caption(f"Chỉ tính trên các tòa soạn (n = {int(rc['n'].max())}); ô trống = không xác định (hằng số).")
        with st.expander("Bảng đầy đủ (với p-value)"):
            st.dataframe(rc, hide_index=True, width="stretch")


# --------------------------------------------------------------------------- main
def main():
    st.sidebar.title("Fingerprints of News")
    page = st.sidebar.radio("Trang", PAGES, key="page")
    st.sidebar.caption(f"DB (read-only): `{U.db_path()}`  \nKết quả: `{U.results_dir()}`")
    if st.sidebar.button("Tải lại dữ liệu (clear cache)"):
        st.cache_data.clear()
    st.sidebar.markdown("---")
    st.sidebar.caption("Cạnh = lan truyền văn bản (text propagation, D9), không phải cáo buộc sao chép.")
    if not U.db_path().exists():
        st.error(f"Không tìm thấy cơ sở dữ liệu `{U.db_path()}`. Đặt biến môi trường NEWS_DB.")
        return
    {"Tổng quan": page_overview, "Câu chuyện": page_story, "So sánh cặp bài": page_pairs,
     "Hồ sơ tòa soạn": page_outlets, "Mạng lưới": page_network, "Kết quả": page_results}[page]()


main()
