"""Gold labelling in a spreadsheet: Excel files out, labelling databases back in.

The Streamlit app (app/label_app.py) needs Python on every annotator's machine. This module gives each
annotator one .xlsx file instead (opens in Excel, Google Sheets, Numbers or LibreOffice) plus an HTML file
to read the articles comfortably. Returned spreadsheets are converted into a copy of the labelling
package, which label_package.py import then merges into the main database as before.

    # 1. one workbook + one reading file per annotator (slot k = overlap items + slot-k items)
    python analysis/label_sheet.py make --package data/gold/label_package.db --gold-dir data/gold \
        --out-dir data/gold/to_send --annotator 1=ngoc_anh 2=mai_duong 3=thuy_linh 4=gia_bao
    #    (optional full name: '1=ngoc_anh:Phạm Thị Ngọc Anh')
    # 2. annotators fill the yellow columns and send the .xlsx back
    # 3. python analysis/label_sheet.py check data/gold/returned/*.xlsx     (copied overlap answers?)
    #    spreadsheet -> labelling database (prints what is missing or invalid)
    python analysis/label_sheet.py to-db --package data/gold/label_package.db \
        data/gold/returned/nhan_gold_ngoc_anh.xlsx --out data/gold/returned/ngoc_anh.db
    python analysis/label_package.py import data/gold/returned/*.db

No similarity score is shown anywhere (blind labelling). The files contain article texts: share them only
inside the team, never publish them.
"""
import argparse
import html
import os
import re
import shutil
import sqlite3
import sys
import unicodedata
from datetime import datetime, timezone

import pandas as pd
import yaml
from openpyxl import Workbook, load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from analysis.agreement import LABELS, common_source_tag  # noqa: E402
from app.label_app import (ext_options, fetch_pair, fmt_time, normalize_annotator,  # noqa: E402
                           story_articles, story_credits)

PAIR_SHEET, STORY_SHEET, INFO_SHEET = "Cap bai", "Story", "Huong dan"
PAIR_COLS = ["STT", "NHÃN", "Nguồn chung", "Tên nguồn chung", "Ghi chú", "Bài A (đăng trước)",
             "Bài B (đăng sau)", "Link A", "Link B", "pair_id"]
STORY_COLS = ["Story", "NGUỒN GỐC", "EXT khác", "Lý do", "Bài số", "Báo · thời gian", "Tiêu đề",
              "Ghi nguồn phát hiện", "Nội dung", "Link", "story_id"]
YES = "có"
YELLOW = PatternFill("solid", fgColor="FFF2B3")
GREY = PatternFill("solid", fgColor="E8E8E8")
BLUE = PatternFill("solid", fgColor="D9E7F5")
HEAD = PatternFill("solid", fgColor="3B4A5A")
WRAP_TOP = Alignment(wrap_text=True, vertical="top")
LABEL_TEXT = [
    ("verbatim", "B chép nguyên văn phần lớn A (có thể thêm/bớt vài câu)."),
    ("near", "B là bản sao có chỉnh sửa: nhiều câu trùng nguyên văn với A, có sửa/cắt/thêm."),
    ("rewrite", "B viết lại A: ít câu trùng nguyên văn nhưng theo sát nội dung, cấu trúc hoặc chi tiết riêng của A."),
    ("same_event", "Hai bài đưa tin độc lập về cùng một sự kiện (hoặc cùng lấy từ một nguồn chung)."),
    ("unrelated", "Hai bài nói về hai sự kiện khác nhau."),
]
assert [k for k, _ in LABEL_TEXT] == LABELS


def _order(gold, slot):
    sel = gold[(gold.overlap == 1) | (gold.slot == slot)].copy()
    sel["grp"] = (sel.overlap != 1).astype(int)
    return sel.sort_values(["grp", "order"])


def _article_cell(a):
    head = f"{a['outlet']} · {fmt_time(a['published_at'])}\n"
    title = (a["title"] or "") + "\n\n"
    return CellRichText(TextBlock(InlineFont(i=True, sz=9, color="555555"), head),
                        TextBlock(InlineFont(b=True, sz=11), title), (a["body"] or "")[:32000])


def _header(ws, cols, widths):
    for j, (c, w) in enumerate(zip(cols, widths), 1):
        cell = ws.cell(row=1, column=j, value=c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEAD
        cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.column_dimensions[cell.column_letter].width = w
    ws.row_dimensions[1].height = 32


def _info_sheet(ws, annotator, name, n_pairs, n_stories):
    rows = [
        ("GÁN NHÃN GOLD — Nhóm 10, The Fingerprints of News", None),
        ("Người gán (không sửa ô B2)", annotator),
        ("Họ tên", name),
        ("Số cặp bài / số story", f"{n_pairs} cặp, {n_stories} story"),
        (None, None),
        ("CÁCH LÀM", None),
        ("1", "Chỉ điền các ô màu VÀNG. Không sửa, không xoá, không sắp xếp lại các cột khác (đặc biệt cột pair_id, story_id, Link)."),
        ("2", "Đọc bài: mở file doc_bai_<tên>.html bằng trình duyệt (dễ đọc hơn), hoặc đọc trong ô, hoặc bấm Link để mở bài gốc."),
        ("3", "Sheet 'Cap bai': chọn NHÃN cho từng cặp — B (đăng sau) so với A (đăng trước). Nếu hai bài rõ ràng cùng lấy từ một nguồn "
              "chung (TTXVN, Chính phủ, Bộ...), chọn 'có' ở cột Nguồn chung và ghi tên nguồn."),
        ("4", "Sheet 'Story': với mỗi story (dòng màu xanh), chọn NGUỒN GỐC = số thứ tự bài đăng gốc (bài có tác nghiệp gốc), "
              "hoặc EXT:<nguồn> nếu tất cả lấy từ nguồn ngoài, hoặc 'unclear' nếu các báo đưa tin độc lập/không xác định được. "
              "Nguồn ngoài không có trong danh sách: ghi vào cột EXT khác (ví dụ EXT:bocongan)."),
        ("5", "Phân vân giữa rewrite và same_event → chọn same_event. Không bàn đáp án với nhau. Có thể làm nhiều buổi."),
        ("6", "Làm xong: gửi lại chính file .xlsx này (giữ tên file). Nếu dùng Google Sheets: File → Tải xuống → Microsoft Excel (.xlsx)."),
        ("7", "File chứa nội dung bài báo: không đưa lên GitHub, không chia sẻ ra ngoài nhóm."),
        (None, None),
        ("NHÃN CẶP BÀI", None),
    ] + LABEL_TEXT + [
        (None, None),
        ("Ghi chú", "Tuỳ chọn: unsure (không chắc), reverse (B có vẻ là nguồn của A)..."),
        ("Hướng dẫn đầy đủ", "docs/annotation_guideline.md và docs/LABELLING.md trong repo."),
    ]
    for i, (a, b) in enumerate(rows, 1):
        ws.cell(row=i, column=1, value=a)
        ws.cell(row=i, column=2, value=b)
        ws.cell(row=i, column=2).alignment = WRAP_TOP
        ws.cell(row=i, column=1).alignment = Alignment(vertical="top", wrap_text=i > 1)
        if a and b is None:
            ws.cell(row=i, column=1).font = Font(bold=True, size=13 if i == 1 else 11)
        elif a in LABELS:
            ws.cell(row=i, column=1).font = Font(bold=True)
    ws["B2"].font = Font(bold=True)
    ws["B2"].fill = GREY
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 110


def _pair_sheet(ws, pkg, pairs):
    _header(ws, PAIR_COLS, [5, 13, 10, 14, 16, 70, 70, 22, 22, 9])
    dv_label = DataValidation(type="list", formula1='"' + ",".join(LABELS) + '"', allow_blank=True,
                              showErrorMessage=True, errorTitle="Nhãn không hợp lệ",
                              error="Chọn một trong: " + ", ".join(LABELS))
    dv_cs = DataValidation(type="list", formula1=f'"{YES}"', allow_blank=True)
    ws.add_data_validation(dv_label)
    ws.add_data_validation(dv_cs)
    reading = []
    for k, pid in enumerate(pairs, 1):
        p = fetch_pair(pkg, pid)
        r = k + 1
        vals = [k, None, None, None, None, _article_cell(p["a"]), _article_cell(p["b"]),
                p["a"]["url"], p["b"]["url"], int(pid)]
        for j, v in enumerate(vals, 1):
            c = ws.cell(row=r, column=j, value=v)
            c.alignment = WRAP_TOP
        for j in (2, 3, 4, 5):
            ws.cell(row=r, column=j).fill = YELLOW
        for j, side in ((8, "a"), (9, "b")):
            ws.cell(row=r, column=j).hyperlink = p[side]["url"]
            ws.cell(row=r, column=j).font = Font(color="1F5FAD", underline="single", size=9)
        ws.cell(row=r, column=10).fill = GREY
        ws.row_dimensions[r].height = 300
        dv_label.add(f"B{r}")
        dv_cs.add(f"C{r}")
        reading.append((k, p))
    ws.freeze_panes = "F2"
    return reading


def _story_sheet(ws, pkg, stories):
    _header(ws, STORY_COLS, [7, 14, 14, 22, 6, 20, 40, 26, 80, 22, 9])
    ws.freeze_panes = "E2"
    r = 2
    reading = []
    for k, sid in enumerate(stories, 1):
        arts = story_articles(pkg, sid)
        cred = story_credits(pkg, arts.url.tolist())
        exts = ext_options(pkg, cred)
        nums = [str(i) for i in range(1, len(arts) + 1)]
        opts = nums + exts + ["unclear"]
        while len(",".join(opts)) > 250 and exts:          # Excel list limit; EXT khác covers the rest
            exts.pop()
            opts = nums + exts + ["unclear"]
        dv = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True,
                            showErrorMessage=False)
        ws.add_data_validation(dv)
        label = f"S{k}"
        head = [label, None, None, None, None,
                f"Story {label}: {len(arts)} bài, {arts.outlet.nunique()} báo — chọn NGUỒN GỐC ở cột B", None,
                "Gợi ý EXT: " + ", ".join(exts), None, None, int(sid)]
        for j, v in enumerate(head, 1):
            c = ws.cell(row=r, column=j, value=v)
            c.fill = BLUE
            c.font = Font(bold=True)
            c.alignment = Alignment(vertical="center", wrap_text=j in (6, 8))
        for j in (2, 3, 4):
            ws.cell(row=r, column=j).fill = YELLOW
        ws.merge_cells(start_row=r, start_column=6, end_row=r, end_column=7)
        ws.row_dimensions[r].height = 30
        dv.add(f"B{r}")
        r += 1
        rows = []
        for i, a in enumerate(arts.itertuples(index=False), 1):
            cr = cred[cred.url == a.url]
            cr_txt = "; ".join(f"“{x.raw}” → {x.target_id or '?'}" for x in cr.itertuples()) or "không phát hiện"
            vals = [label, None, None, None, i, f"{a.outlet}\n{fmt_time(a.published_at)}", a.title, cr_txt,
                    (a.body or a.lead or "")[:32000], a.url, int(sid)]
            for j, v in enumerate(vals, 1):
                ws.cell(row=r, column=j, value=v).alignment = WRAP_TOP
            for j in (1, 2, 3, 4, 11):
                ws.cell(row=r, column=j).fill = GREY
            ws.cell(row=r, column=5).font = Font(bold=True, size=12)
            ws.cell(row=r, column=10).hyperlink = a.url
            ws.cell(row=r, column=10).font = Font(color="1F5FAD", underline="single", size=9)
            ws.row_dimensions[r].height = 150
            rows.append((i, a, cr_txt))
            r += 1
        reading.append((label, sid, rows))
    return reading


def _body(text):
    return "".join(f"<p>{html.escape(p.strip())}</p>" for p in (text or "").split("\n") if p.strip())


def _reading_html(name, pairs, stories):
    css = """body{font-family:-apple-system,Segoe UI,Arial,sans-serif;max-width:1400px;margin:auto;padding:1rem;line-height:1.55}
    .pair{display:grid;grid-template-columns:1fr 1fr;gap:1.2rem;border-top:3px solid #3b4a5a;padding-top:.6rem;margin:2rem 0}
    .meta{color:#666;font-size:.85rem}.art{background:#fafafa;padding:.4rem .9rem;border-radius:6px}
    h2{margin:.2rem 0}h3{margin:.3rem 0}.story{border-top:3px solid #3b4a5a;margin:2rem 0}
    details{margin:.4rem 0;background:#fafafa;border-radius:6px;padding:.3rem .8rem}summary{cursor:pointer}
    nav a{margin-right:.4rem}"""
    out = [f"<!DOCTYPE html><html lang='vi'><head><meta charset='utf-8'><title>Đọc bài — {html.escape(name)}</title>"
           f"<style>{css}</style></head><body><h1>Đọc bài để gán nhãn — {html.escape(name)}</h1>"
           "<p>Chỉ để đọc. Điền nhãn vào file Excel, cùng số STT / Story. "
           "<a href='#pairs'>Cặp bài</a> · <a href='#stories'>Story</a></p>",
           "<h1 id='pairs'>Cặp bài</h1><nav>" + "".join(f"<a href='#p{k}'>{k}</a>" for k, _ in pairs) + "</nav>"]
    for k, p in pairs:
        out.append(f"<h2 id='p{k}'>Cặp STT {k}</h2><div class='pair'>")
        for tag, side in (("A (đăng trước)", "a"), ("B (đăng sau)", "b")):
            a = p[side]
            out.append(f"<div class='art'><div class='meta'><b>{tag}</b> · {html.escape(str(a['outlet']))} · "
                       f"{fmt_time(a['published_at'])}</div><h3>{html.escape(a['title'] or '')}</h3>"
                       f"<div class='meta'><a href='{html.escape(a['url'])}' target='_blank'>{html.escape(a['url'])}</a></div>"
                       f"{_body(a['body'])}</div>")
        out.append("</div>")
    out.append("<h1 id='stories'>Story</h1><nav>" + "".join(f"<a href='#{l}'>{l}</a>" for l, _, _ in stories) + "</nav>")
    for label, _sid, rows in stories:
        out.append(f"<div class='story'><h2 id='{label}'>Story {label} — {len(rows)} bài (xếp theo thời gian đăng)</h2>")
        for i, a, cr_txt in rows:
            out.append(f"<details {'open' if i <= 3 else ''}><summary><b>Bài {i}</b> · {html.escape(str(a.outlet))} · "
                       f"{fmt_time(a.published_at)} · {html.escape(a.title or '')}</summary>"
                       f"<div class='meta'>Ghi nguồn phát hiện: {html.escape(cr_txt)} · "
                       f"<a href='{html.escape(a.url)}' target='_blank'>link</a></div>{_body(a.body or a.lead)}</details>")
        out.append("</div>")
    out.append("</body></html>")
    return "\n".join(out)


def make_sheets(package, gold_dir, out_dir, annotators, names=None):
    """annotators: {slot: short_name}. Writes nhan_gold_<name>.xlsx and doc_bai_<name>.html per slot."""
    gp = pd.read_csv(os.path.join(gold_dir, "pairs_gold.csv"))
    gs = pd.read_csv(os.path.join(gold_dir, "stories_gold.csv"))
    pkg = sqlite3.connect(f"file:{package}?mode=ro", uri=True)
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for slot, short in sorted(annotators.items()):
        annotator = normalize_annotator(short)
        pairs = _order(gp, slot).pair_id.astype(int).tolist()
        stories = _order(gs, slot).story_id.astype(int).tolist()
        wb = Workbook()
        _info_sheet(wb.active, annotator, (names or {}).get(slot, short), len(pairs), len(stories))
        wb.active.title = INFO_SHEET
        rp = _pair_sheet(wb.create_sheet(PAIR_SHEET), pkg, pairs)
        rs = _story_sheet(wb.create_sheet(STORY_SHEET), pkg, stories)
        xlsx = os.path.join(out_dir, f"nhan_gold_{short}.xlsx")
        wb.save(xlsx)
        page = os.path.join(out_dir, f"doc_bai_{short}.html")
        with open(page, "w", encoding="utf-8") as f:
            f.write(_reading_html((names or {}).get(slot, short), rp, rs))
        print(f"slot {slot}: {xlsx} ({len(pairs)} pairs, {len(stories)} stories), {page}")
        written.append(xlsx)
    pkg.close()
    return written


def origin_slug(name):
    """'UBND tỉnh Cà Mau (Quyết định 1)' -> 'ubndtinhcamau'."""
    name = re.sub(r"\(.*?\)", "", name).lower().replace("đ", "d")
    name = unicodedata.normalize("NFKD", name)
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in name if not unicodedata.combining(c)))


def load_origin_aliases(path=os.path.join(ROOT, "config", "origin_aliases.yaml")):
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        return {a: k for k, v in (yaml.safe_load(f) or {}).items() for a in v}


def _s(v):
    if v is None or (isinstance(v, float) and v != v):     # empty cell or pandas NaN
        return ""
    return str(v).strip()


def read_sheet(path):
    """Parse a filled workbook -> (annotator, pair rows, story rows, problems)."""
    wb = load_workbook(path, data_only=True)
    annotator = normalize_annotator(_s(wb[INFO_SHEET]["B2"].value))
    aliases = load_origin_aliases()
    problems = []

    def frame(ws, cols):
        rows = list(ws.iter_rows(values_only=True))
        head = [_s(h) for h in rows[0]]
        missing = [c for c in cols if c not in head]
        if missing:
            raise SystemExit(f"{path}: sheet '{ws.title}' lacks columns {missing} (columns were renamed or deleted)")
        return pd.DataFrame([dict(zip(head, r)) for r in rows[1:] if any(v is not None for v in r)])

    pf = frame(wb[PAIR_SHEET], PAIR_COLS)
    pairs = []
    for r in pf.itertuples(index=False):
        d = dict(zip(pf.columns, r))
        lab = _s(d["NHÃN"]).lower()
        if not lab:
            problems.append(f"cặp STT {d['STT']}: chưa có nhãn")
            continue
        if lab not in LABELS:
            problems.append(f"cặp STT {d['STT']}: nhãn không hợp lệ {lab!r}")
            continue
        cs = _s(d["Nguồn chung"]).lower() in (YES, "co", "x", "yes", "y", "1", "true")
        cs_name = _s(d["Tên nguồn chung"])
        note = " ".join(x for x in [common_source_tag(cs_name) if (cs or cs_name) else "", _s(d["Ghi chú"])] if x)
        pairs.append(dict(pair_id=int(d["pair_id"]), label=lab, note=note,
                          src_url=_s(d["Link A"]), dst_url=_s(d["Link B"])))

    sf = frame(wb[STORY_SHEET], STORY_COLS)
    stories = []
    for sid, g in sf.groupby("story_id", sort=False):
        head = g[g["Bài số"].isna()]
        arts = g[g["Bài số"].notna()]
        label = _s(g["Story"].iloc[0])
        if head.empty:
            problems.append(f"story {label}: mất dòng tiêu đề")
            continue
        h = head.iloc[0]
        choice = _s(h["EXT khác"]) or _s(h["NGUỒN GỐC"])
        if choice.endswith(".0"):                           # a number typed into a numeric cell
            choice = choice[:-2]
        if not choice:
            problems.append(f"story {label}: chưa chọn nguồn gốc")
            continue
        num = {str(int(n)): _s(u) for n, u in zip(arts["Bài số"], arts["Link"])}
        low = choice.lower()
        if choice in num:
            origin = num[choice]
        elif low == "unclear":
            origin = "unclear"
        elif choice.startswith("http"):
            origin = choice
        else:                                               # EXT:<id> or the free-text name of a source
            slug = origin_slug(choice[4:] if low.startswith("ext:") else choice)
            if not slug:
                problems.append(f"story {label}: nguồn gốc không hợp lệ {choice!r}")
                continue
            origin = "EXT:" + aliases.get(slug, slug)
        stories.append(dict(story_id=int(sid), origin=origin, note=_s(h["Lý do"]),
                            members=[_s(u) for u in arts["Link"]]))
    return annotator, pairs, stories, problems


def _overlap_ids(gold_dir):
    gp = pd.read_csv(os.path.join(gold_dir, "pairs_gold.csv"))
    gs = pd.read_csv(os.path.join(gold_dir, "stories_gold.csv"))
    return set(gp[gp.overlap == 1].pair_id.astype(int)), set(gs[gs.overlap == 1].story_id.astype(int))


def check_independence(paths, gold_dir, warn_at=0.95):
    """Compare the overlap answers of every two workbooks. Independent annotators do not write the same notes:
    identical labels AND identical notes mean one file was copied from the other. Returns one row per file pair."""
    op, os_ = _overlap_ids(gold_dir)
    data = {}
    for p in paths:
        _, pairs, stories, _ = read_sheet(p)
        data[os.path.basename(p)] = ({x["pair_id"]: (x["label"], x["note"]) for x in pairs if x["pair_id"] in op},
                                     {x["story_id"]: (x["origin"], x["note"]) for x in stories if x["story_id"] in os_})
    rows = []
    names = sorted(data)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            (pa, sa), (pb, sb) = data[a], data[b]
            kp, ks = set(pa) & set(pb), set(sa) & set(sb)
            noted = [k for k in kp if pa[k][1] or pb[k][1]] + [k for k in ks if sa[k][1] or sb[k][1]]
            same_note = sum(pa[k][1] == pb[k][1] for k in kp if pa[k][1] or pb[k][1]) + \
                sum(sa[k][1] == sb[k][1] for k in ks if sa[k][1] or sb[k][1])
            r = dict(file_1=a, file_2=b, pairs=len(kp), same_label=sum(pa[k][0] == pb[k][0] for k in kp),
                     stories=len(ks), same_origin=sum(sa[k][0] == sb[k][0] for k in ks),
                     notes=len(noted), same_note=same_note)
            r["not_independent"] = bool(noted) and same_note / len(noted) >= warn_at \
                and r["same_label"] >= warn_at * len(kp)
            rows.append(r)
    return pd.DataFrame(rows)


def sheet_to_db(xlsx, package, out, force=False, annotator=None, slot_only_gold=None):
    """Copy of the labelling package with the workbook's labels, ready for label_package.py import.

    annotator: use this name instead of the one in the workbook. slot_only_gold: gold directory; if given,
    the overlap items are left out (for a file whose overlap part duplicates another annotator's)."""
    if os.path.exists(out) and not force:
        raise SystemExit(f"{out} exists; use --force to overwrite")
    name, pairs, stories, problems = read_sheet(xlsx)
    annotator = normalize_annotator(annotator) if annotator else name
    if slot_only_gold:
        op, os_ = _overlap_ids(slot_only_gold)
        pairs = [x for x in pairs if x["pair_id"] not in op]
        stories = [x for x in stories if x["story_id"] not in os_]
    shutil.copyfile(package, out)
    db = sqlite3.connect(out)
    have = {r[0]: (r[1], r[2]) for r in db.execute("SELECT pair_id, src_url, dst_url FROM pairs")}
    members = {}
    for sid, url in db.execute("SELECT story_id, url FROM stories"):
        members.setdefault(sid, set()).add(url)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.execute("DELETE FROM labels WHERE annotator=?", (annotator,))
    db.execute("DELETE FROM story_origin WHERE annotator=?", (annotator,))
    n_p = n_s = 0
    for p in pairs:
        if have.get(p["pair_id"]) != (p["src_url"], p["dst_url"]):
            problems.append(f"pair_id {p['pair_id']}: không khớp gói nhãn (cột Link/pair_id bị sửa?)")
            continue
        db.execute("INSERT INTO labels(pair_id, annotator, label, created_at, note, src_url, dst_url) "
                   "VALUES (?,?,?,?,?,?,?)",
                   (p["pair_id"], annotator, p["label"], now, p["note"], p["src_url"], p["dst_url"]))
        n_p += 1
    for s in stories:
        m = members.get(s["story_id"], set())
        if not m or not set(s["members"]) <= m or (s["origin"].startswith("http") and s["origin"] not in m):
            problems.append(f"story_id {s['story_id']}: không khớp gói nhãn")
            continue
        db.execute("INSERT INTO story_origin(story_id, annotator, origin, note, created_at) VALUES (?,?,?,?,?)",
                   (s["story_id"], annotator, s["origin"], s["note"], now))
        n_s += 1
    db.commit()
    db.close()
    print(f"{xlsx} -> {out}: {annotator}, {n_p} pair labels, {n_s} story labels, {len(problems)} problems")
    for msg in problems:
        print("  -", msg)
    return dict(annotator=annotator, pairs=n_p, stories=n_s, problems=problems)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--package", default=os.path.join("data", "gold", "label_package.db"))
    m.add_argument("--gold-dir", default=os.path.join("data", "gold"))
    m.add_argument("--out-dir", default=os.path.join("data", "gold", "to_send"))
    m.add_argument("--annotator", nargs="+", required=True,
                   help="slot=short_name[:Full name], e.g. '1=ngoc_anh:Phạm Thị Ngọc Anh'")
    t = sub.add_parser("to-db")
    t.add_argument("--package", default=os.path.join("data", "gold", "label_package.db"))
    t.add_argument("--out", help="default: <xlsx without extension>.db")
    t.add_argument("--force", action="store_true")
    t.add_argument("--annotator", help="short name to use instead of cell B2 of the workbook")
    t.add_argument("--slot-only", action="store_true", help="leave out the overlap items (see `check`)")
    t.add_argument("--gold-dir", default=os.path.join("data", "gold"))
    t.add_argument("xlsx")
    c = sub.add_parser("check", help="are the overlap answers of the returned workbooks independent?")
    c.add_argument("--gold-dir", default=os.path.join("data", "gold"))
    c.add_argument("xlsx", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "make":
        ann, names = {}, {}
        for x in a.annotator:
            slot, rest = x.split("=", 1)
            short, _, full = rest.partition(":")
            ann[int(slot)], names[int(slot)] = short, full or short
        make_sheets(a.package, a.gold_dir, a.out_dir, ann, names)
    elif a.cmd == "check":
        print(check_independence(a.xlsx, a.gold_dir).to_string(index=False))
    else:
        sheet_to_db(a.xlsx, a.package, a.out or os.path.splitext(a.xlsx)[0] + ".db", a.force, a.annotator,
                    a.gold_dir if a.slot_only else None)


if __name__ == "__main__":
    main()
