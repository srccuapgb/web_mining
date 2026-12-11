"""Data access and rendering helpers for app/dashboard.py (no Streamlit imports here, so they are testable).

The database is opened READ-ONLY (sqlite URI mode=ro); nothing in the dashboard writes to it.
Edges mean TEXT PROPAGATION (docs/DECISIONS.md D9-D10): an uncredited edge A -> B means
"B's text propagated from A, directly or via an uncredited common source". It is not an accusation of copying.
"""
import html
import json
import math
import os
import re
import sqlite3
import sys
import unicodedata
import urllib.parse
from pathlib import Path

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR / "analysis") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "analysis"))

import textutils as tu  # noqa: E402  (analysis/textutils.py, pure functions)

VN_OFFSET = pd.Timedelta(hours=7)          # Vietnam time = UTC+7 (no DST)
MIN_SENT_WORDS = 8

# Categorical palette (fixed order, never cycled). 9 outlets > 8 slots, so the 9th (vov, smallest crawl)
# gets a neutral dark gray; every node also carries the outlet name as a text label, so identity is never color-only.
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
OUTLET_ORDER = ["tuoitre", "thanhnien", "vnexpress", "vietnamnet", "vietnamplus", "znews", "vtv", "dantri", "vov"]
OUTLET_COLORS = {o: SERIES[i] if i < len(SERIES) else "#555555" for i, o in enumerate(OUTLET_ORDER)}
EXT_COLOR = "#c8c8c8"
TEXT_COLOR = "#191919"
CREDITED_COLOR = "#257de0"
UNCREDITED_COLOR = "#f47230"


# --------------------------------------------------------------------------- paths
def resolve(path):
    p = Path(path)
    return p if p.is_absolute() else ROOT_DIR / p


def db_path():
    return resolve(os.environ.get("NEWS_DB", "data/news_v2.db"))


def results_dir():
    return resolve(os.environ.get("RESULTS_DIR", "data/results"))


def connect_ro(path=None):
    """Read-only connection (URI mode=ro). A new connection per call: cheap and thread-safe for Streamlit."""
    p = Path(path) if path else db_path()
    if not p.exists():
        raise FileNotFoundError(f"database not found: {p}")
    uri = "file:" + urllib.parse.quote(str(p)) + "?mode=ro"
    return sqlite3.connect(uri, uri=True, timeout=30)


def query(sql, params=(), path=None):
    db = connect_ro(path)
    try:
        return pd.read_sql_query(sql, db, params=params)
    finally:
        db.close()


def read_csv(name, rdir=None):
    """A results CSV, or None if it is missing/unreadable."""
    p = Path(rdir or results_dir()) / name
    if not p.exists():
        return None
    try:
        return pd.read_csv(p)
    except Exception:
        return None


def read_json(name, rdir=None):
    p = Path(rdir or results_dir()) / name
    if not p.exists():
        return None
    try:
        with open(p) as f:
            return json.loads(f.read().replace("NaN", "null"))
    except Exception:
        return None


# --------------------------------------------------------------------------- time / text helpers
def to_vn(series):
    """UTC ISO strings -> naive Vietnam-time timestamps (UTC+7)."""
    t = pd.to_datetime(series, utc=True, errors="coerce")
    return (t + VN_OFFSET).dt.tz_localize(None)


def fmt_vn(series):
    return to_vn(series).dt.strftime("%Y-%m-%d %H:%M")


def fold(s):
    """Lowercase and strip Vietnamese diacritics (đ -> d) for accent-insensitive search."""
    s = unicodedata.normalize("NFD", str(s or "").lower().replace("đ", "d"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def short(s, n=70):
    s = str(s or "")
    return s if len(s) <= n else s[: n - 1] + "…"


def safe(s):
    """Neutralise angle brackets in scraped text before it goes into the pyvis HTML/JS (no tag/script injection)."""
    return str(s if s is not None else "").replace("<", "‹").replace(">", "›")


def is_ext(node):
    return isinstance(node, str) and node.startswith("EXT:")


# --------------------------------------------------------------------------- overview
def overview_counts(path=None):
    per_outlet = query(
        """SELECT outlet,
                  SUM(fetch_status='ok') AS ok,
                  SUM(fetch_status='ok' AND is_dup=1) AS dup,
                  SUM(fetch_status='pending') AS pending,
                  SUM(fetch_status IN ('error','empty','blocked')) AS failed,
                  MIN(CASE WHEN fetch_status='ok' THEN published_at END) AS first_pub,
                  MAX(CASE WHEN fetch_status='ok' THEN published_at END) AS last_pub
           FROM articles GROUP BY outlet ORDER BY ok DESC""", path=path)
    totals = {}
    for key, sql in [
        ("articles_ok", "SELECT COUNT(*) FROM articles WHERE fetch_status='ok'"),
        ("pairs", "SELECT COUNT(*) FROM pairs"),
        ("pairs_p05", "SELECT COUNT(*) FROM pairs WHERE p_derived >= 0.5"),
        ("stories", "SELECT COUNT(DISTINCT story_id) FROM stories"),
        ("story_articles", "SELECT COUNT(*) FROM stories"),
        ("credits_text", "SELECT COUNT(*) FROM credits WHERE target_kind IN ('outlet','external','unknown')"),
    ]:
        totals[key] = int(query(sql, path=path).iloc[0, 0])
    edges = query("SELECT edge_type, credited, COUNT(*) AS n FROM edges GROUP BY edge_type, credited", path=path)
    return per_outlet, totals, edges


# --------------------------------------------------------------------------- stories
def story_index(path=None):
    """One row per story: size, outlets, first time, representative title (earliest article), all titles (folded)."""
    a = query("""SELECT s.story_id, a.url, a.outlet, a.title, a.published_at, a.section
                 FROM stories s JOIN articles a ON a.url = s.url""", path=path)
    if a.empty:
        return pd.DataFrame(columns=["story_id", "n_articles", "n_outlets", "outlets", "first_pub", "title",
                                     "titles_folded", "first_vn"])
    a = a.sort_values(["story_id", "published_at"])
    a["title_folded"] = [fold(t) for t in a["title"]]
    g = a.groupby("story_id")
    idx = pd.DataFrame({
        "n_articles": g.size(),
        "n_outlets": g["outlet"].nunique(),
        "outlets": g["outlet"].agg(lambda x: ",".join(sorted(set(x)))),
        "first_pub": g["published_at"].min(),
        "title": g["title"].first(),
        "titles_folded": g["title_folded"].agg(" || ".join),
    }).reset_index()
    idx["first_vn"] = to_vn(idx["first_pub"])
    return idx


def filter_stories(idx, keyword="", outlets=(), date_from=None, date_to=None):
    out = idx
    if keyword:
        for w in fold(keyword).split():
            out = out[out["titles_folded"].str.contains(re.escape(w), regex=True)]
    for o in outlets or ():
        out = out[out["outlets"].str.split(",").apply(lambda xs, o=o: o in xs)]
    if date_from is not None:
        out = out[out["first_vn"].dt.date >= date_from]
    if date_to is not None:
        out = out[out["first_vn"].dt.date <= date_to]
    return out


def story_articles(story_id, path=None, with_body=False):
    cols = "a.url, a.outlet, a.title, a.published_at, a.section" + (", a.body" if with_body else "")
    df = query(f"""SELECT {cols} FROM stories s JOIN articles a ON a.url = s.url
                   WHERE s.story_id = ? ORDER BY a.published_at""", (int(story_id),), path=path)
    df["time_vn"] = fmt_vn(df["published_at"])
    return df


def story_credits(urls, path=None):
    if not len(urls):
        return pd.DataFrame(columns=["url", "raw", "target_id", "target_kind", "position"])
    q = ",".join("?" * len(urls))
    return query(f"""SELECT url, raw, target_id, target_kind, position FROM credits
                     WHERE url IN ({q}) AND target_kind IN ('outlet','external','unknown')""",
                 tuple(urls), path=path)


def story_edges(story_id, path=None):
    return query("SELECT src_node, dst_node, score, edge_type, credited, p_derived FROM edges WHERE story_id = ?",
                 (int(story_id),), path=path)


def story_pairs(urls, path=None):
    """All candidate pairs whose two articles are in `urls` (uses the UNIQUE(src_url, dst_url) index)."""
    if len(urls) < 2:
        return pd.DataFrame()
    q = ",".join("?" * len(urls))
    return query(f"SELECT * FROM pairs WHERE src_url IN ({q}) AND dst_url IN ({q})",
                 tuple(urls) + tuple(urls), path=path)


def credit_summary(credits):
    """url -> 'TTXVN, Reuters' (target id if resolved, else raw text)."""
    if credits is None or credits.empty:
        return {}
    c = credits.copy()
    c["name"] = c["target_id"].fillna(c["raw"].str.slice(0, 40))
    return c.groupby("url")["name"].agg(lambda x: ", ".join(dict.fromkeys(x))).to_dict()


def node_label(node, arts_by_url):
    if node == "ROOT" or node is None or (isinstance(node, float) and math.isnan(node)):
        return "— (không có nguồn trong story / ROOT)"
    if is_ext(node):
        return node
    a = arts_by_url.get(node)
    if a is None:
        return node
    return f"{a['outlet']} {a['time_vn'][5:]} · {short(a['title'], 60)}"


def timeline(arts, credits, edges):
    """Timeline table of a story: time (VN), outlet, title, link, credits, predicted parent, p, credited."""
    by_url = arts.set_index("url").to_dict("index")
    for u, a in by_url.items():
        a.setdefault("time_vn", "")
    parents = edges.set_index("dst_node") if not edges.empty else pd.DataFrame()
    cs = credit_summary(credits)
    rows = []
    for a in arts.itertuples():
        e = parents.loc[a.url] if (not parents.empty and a.url in parents.index) else None
        if isinstance(e, pd.DataFrame):
            e = e.iloc[0]
        parent = e["src_node"] if e is not None else None
        rows.append({
            "Thời gian (UTC+7)": a.time_vn,
            "Tòa soạn (outlet)": a.outlet,
            "Tiêu đề (title)": a.title,
            "Link": a.url,
            "Ghi nguồn (credits)": cs.get(a.url, ""),
            "Nguồn dự đoán (predicted parent)": node_label(parent, by_url),
            "Loại cạnh (edge type)": e["edge_type"] if e is not None else "",
            "p (P edge)": (float(e["p_derived"]) if e is not None and pd.notna(e["p_derived"]) else None),
            "Có ghi nguồn (credited)": (bool(e["credited"]) if e is not None and e["edge_type"] != "root" else None),
        })
    return pd.DataFrame(rows)


def first_published(arts):
    if arts.empty:
        return None
    return arts.sort_values("published_at").iloc[0]


# --------------------------------------------------------------------------- pyvis
def _pyvis_html(net):
    try:
        return net.generate_html(notebook=False)
    except TypeError:
        return net.generate_html()


def tree_html(arts, edges, height=560):
    """Propagation tree of one story as pyvis HTML. ROOT is hidden; EXT nodes are gray boxes."""
    from pyvis.network import Network

    net = Network(height=f"{height}px", width="100%", directed=True, cdn_resources="in_line",
                  bgcolor="#ffffff", font_color=TEXT_COLOR)
    by_url = arts.set_index("url").to_dict("index")
    nodes = set(edges["src_node"]).union(edges["dst_node"]) - {"ROOT"} if not edges.empty else set(by_url)
    nodes |= set(by_url)
    for n in sorted(nodes, key=lambda x: (not is_ext(x), by_url.get(x, {}).get("published_at", ""))):
        if is_ext(n):
            net.add_node(safe(n), label=safe(n[4:].upper()), shape="box", color=EXT_COLOR, title=safe(f"{n} (nguồn ngoài / external)"),
                         font={"color": TEXT_COLOR})
        else:
            a = by_url.get(n, {"outlet": "?", "title": n, "time_vn": ""})
            net.add_node(safe(n), label=safe(f"{a['outlet']}\n{a.get('time_vn', '')[5:]}"), shape="dot", size=14,
                         color=OUTLET_COLORS.get(a["outlet"], "#555555"),
                         title=safe(f"{a['outlet']} · {a.get('time_vn', '')} (UTC+7)\n{a['title']}\n{n}"))
    for e in edges.itertuples():
        if e.src_node == "ROOT" or e.dst_node == "ROOT":
            continue
        if e.edge_type == "external":
            label, color, dashes = "credited", CREDITED_COLOR, False
        else:
            p = "" if pd.isna(e.p_derived) else f" p={e.p_derived:.2f}"
            label = ("credited" if e.credited else "uncredited") + p
            color = CREDITED_COLOR if e.credited else UNCREDITED_COLOR
            dashes = not e.credited
        net.add_edge(safe(e.src_node), safe(e.dst_node), label=label, color=color, dashes=dashes, width=2,
                     font={"size": 10, "color": "#666666", "strokeWidth": 3, "strokeColor": "#ffffff"},
                     arrows="to")
    net.set_options(json.dumps({
        "layout": {"hierarchical": {"enabled": True, "direction": "UD", "sortMethod": "directed",
                                    "levelSeparation": 110, "nodeSpacing": 150}},
        "physics": {"enabled": False},
        "interaction": {"hover": True, "navigationButtons": True},
        "edges": {"smooth": {"type": "cubicBezier", "forceDirection": "vertical"}},
    }))
    return _pyvis_html(net)


def outlet_network_html(ranking, edges, min_pr_ext=0.02, min_count=1, height=640):
    """Outlet-level propagation network. Node size = PageRank, color = Louvain community, width ~ edge count.
    Edge A -> B: text propagated from A to B (aggregated tree edges)."""
    from pyvis.network import Network

    rk = ranking.copy()
    rk["is_external"] = rk["node"].astype(str).str.startswith("EXT:")
    keep = rk[(~rk["is_external"]) | (rk["pagerank"] >= min_pr_ext)]
    names = set(keep["node"])
    comm_colors = {}
    net = Network(height=f"{height}px", width="100%", directed=True, cdn_resources="in_line",
                  bgcolor="#ffffff", font_color=TEXT_COLOR)
    prmax = max(keep["pagerank"].max(), 1e-9)
    for r in keep.itertuples():
        size = 10 + 40 * math.sqrt(r.pagerank / prmax)
        tip = f"{r.node}\nPageRank {r.pagerank:.3f}"
        if r.is_external:
            net.add_node(r.node, label=r.node[4:].upper(), shape="box", color=EXT_COLOR, title=tip + "\n(nguồn ngoài)",
                         font={"color": TEXT_COLOR})
            continue
        lv = getattr(r, "louvain", float("nan"))
        if pd.notna(lv):
            c = comm_colors.setdefault(int(lv), SERIES[len(comm_colors) % len(SERIES)])
            tip += f"\nLouvain community {int(lv)}"
        else:
            c = "#555555"
        net.add_node(r.node, label=str(r.node), shape="dot", size=size, color=c, title=tip)
    e = edges[edges["src_outlet"].isin(names) & edges["dst_outlet"].isin(names) & (edges["count"] >= min_count)]
    cmax = max(e["count"].max() if len(e) else 1, 1)
    for r in e.itertuples():
        net.add_edge(r.src_outlet, r.dst_outlet, value=None, width=1 + 11 * math.sqrt(r.count / cmax),
                     title=f"{r.src_outlet} → {r.dst_outlet}: {int(r.count)} cạnh "
                           f"(credited {int(r.credited)}, uncredited {int(r.uncredited)})",
                     color={"color": "#9c9c9c", "opacity": 0.7}, arrows="to")
    net.set_options(json.dumps({
        "physics": {"barnesHut": {"gravitationalConstant": -12000, "springLength": 220}, "stabilization": {"iterations": 300}},
        "interaction": {"hover": True, "navigationButtons": True},
        "edges": {"smooth": {"type": "curvedCW", "roundness": 0.15}},
    }))
    return _pyvis_html(net), comm_colors, len(keep), len(e)


# --------------------------------------------------------------------------- pair viewer
def sentence_key(s):
    w = tu.words(s)
    return " ".join(w) if len(w) >= MIN_SENT_WORDS else None


def clean_paragraphs(body, title=None):
    try:
        return tu.clean_paragraphs(body or "", title)
    except Exception:
        return tu.paragraphs(body or "")


def shared_sentence_keys(paras_a, paras_b):
    ka = {k for p in paras_a for s in tu.sentences(p) if (k := sentence_key(s))}
    kb = {k for p in paras_b for s in tu.sentences(p) if (k := sentence_key(s))}
    return ka & kb


def highlight_html(paras, shared, max_height=640):
    """Paragraphs as escaped HTML; sentences whose normalized key is in `shared` are wrapped in <mark>."""
    out = []
    for p in paras:
        parts = []
        for s in tu.sentences(p):
            esc = html.escape(s)
            parts.append(f"<mark>{esc}</mark>" if sentence_key(s) in shared else esc)
        out.append("<p>" + " ".join(parts) + "</p>")
    return (f'<div style="max-height:{max_height}px;overflow-y:auto;padding:0 .6rem;'
            f'border:1px solid #e0e0e0;border-radius:6px;line-height:1.55">' + "".join(out) + "</div>")


PAIR_FEATURES = [
    ("delay_hours", "Độ trễ (giờ) / delay"),
    ("cosine", "Cosine TF-IDF"),
    ("jaccard", "Jaccard 5-shingle"),
    ("cont_dst_in_src", "Containment B trong A (cont_dst_in_src)"),
    ("cont_src_in_dst", "Containment A trong B (cont_src_in_dst)"),
    ("shared_sents", "Số câu trùng ≥8 từ (shared_sents)"),
    ("title_sim", "Tương đồng tiêu đề (title_sim)"),
    ("num_overlap", "Trùng số liệu (num_overlap)"),
    ("quote_overlap", "Trùng trích dẫn (quote_overlap)"),
    ("credit_match", "B ghi nguồn A (credit_match)"),
    ("common_credit", "Cùng ghi nguồn ngoài (common_credit)"),
    ("p_derived", "P(edge) = P(same story) × P(text reuse)"),
]


def pair_feature_table(pair_row):
    rows = []
    for col, name in PAIR_FEATURES:
        v = pair_row.get(col) if pair_row is not None else None
        rows.append({"Đặc trưng (feature)": name, "Giá trị": "" if v is None or pd.isna(v) else
                     (f"{v:.3f}" if isinstance(v, float) else str(v))})
    return pd.DataFrame(rows)


def default_pair(edges, pairs):
    """(src_url, dst_url) of the highest-p derived tree edge, else of the highest-p candidate pair."""
    if edges is not None and not edges.empty:
        d = edges[(edges["edge_type"] == "derived") & edges["p_derived"].notna()]
        if len(d):
            r = d.sort_values("p_derived", ascending=False).iloc[0]
            return r["src_node"], r["dst_node"]
    if pairs is not None and not pairs.empty:
        r = pairs.sort_values("p_derived", ascending=False, na_position="last").iloc[0]
        return r["src_url"], r["dst_url"]
    return None, None


def find_pair(pairs, a, b):
    if pairs is None or pairs.empty:
        return None
    m = pairs[((pairs["src_url"] == a) & (pairs["dst_url"] == b)) | ((pairs["src_url"] == b) & (pairs["dst_url"] == a))]
    return None if m.empty else m.iloc[0].to_dict()
