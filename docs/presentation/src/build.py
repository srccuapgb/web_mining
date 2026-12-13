"""Build Group10_Slide.pptx from the pipeline results.

    python docs/presentation/src/build.py docs/presentation/Group10_Slide.pptx

Needs python-pptx and the local results in data/ (not published). Images are in img/.
Layout rules: content sits on the open background between y = 1.5 and 6.85 in; groups are made with small labels,
white space and thin rules, not frames. Only the part opener panel and the screenshot windows are filled areas.
"""
import sys, os, json, csv
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from lib import *
NA, MD, TL_, GB = "Phạm Thị Ngọc Anh", "Trần Mai Dương", "Vũ Thuỳ Linh", "Phạm Gia Bảo"
from notes import NOTES
ROOT = os.path.abspath(os.path.join(HERE, "../../..")); R = ROOT + "/data/"; I = HERE + "/img/"
rows = lambda f: list(csv.DictReader(open(f)))
G = json.load(open(R + "results/gold_eval.json"))
N = {(r["method"], float(r["sigma_min"])): float(r["acc1"]) for r in rows(R + "results/noise_experiment.csv")}
Y = {(r["method"], float(r["sigma_min"])): float(r["acc1"]) for r in rows(ROOT + "/report/generated/synth_noise_experiment.csv")}
RK = {r["node"]: r for r in rows(R + "results/outlet_ranking.csv")}
E = {(r["src_outlet"], r["dst_outlet"]): (int(r["count"]), int(r["credited"])) for r in rows(R + "results/outlet_edges.csv")}
CA = {r["group"]: r for r in rows(R + "results/cascades_summary.csv") if r["group_by"] != "section"}
CO = {r["method"]: r for r in rows(R + "results/community_eval.csv")}
NM = dict(vietnamplus="VietnamPlus", dantri="Dân Trí", tuoitre="Tuổi Trẻ", thanhnien="Thanh Niên", vietnamnet="VietNamNet", vov="VOV", vtv="VTV",
          znews="Znews", vnexpress="VnExpress", **{"EXT:ttxvn": "TTXVN", "EXT:tienphong": "Tiền Phong", "EXT:vtc": "VTC News"})
DASH = MSO_LINE.DASH
prs, (L0, L1, LO, LC) = new_prs()
prs.core_properties.title = "The Fingerprints of News"; prs.core_properties.author = "Group 10"
prs.core_properties.subject = "IT4868E Web Mining"; prs.core_properties.last_modified_by = "Group 10"
TITLES = {4: "Four weeks of news from nine outlets", 12: "On synthetic data, time tolerance resists clock noise"}
PLAN = []

def new(k, lay=None, num=True):
    t, who, sec, notes = NOTES[k - 1]; t = TITLES.get(k, t); PLAN.append((t, who, sec, len(notes.split())))
    return Sl(prs, lay or L1, t, f"Presenter: {who}. Target: {sec} seconds.\n\n{notes}", num)

PARTS = [("The problem", ["The problem"], "Where did the text of a story start?", ["One real story", "Roadmap"]),
    ("Pages to pairs", ["From pages", "to pairs"], "Which articles share text?", ["Corpus and crawler", "Shingles", "MinHash and LSH"]),
    ("Pairs to trees", ["From pairs", "to trees"], "Did text propagate, and along which path?", ["Edge model", "Testing the model", "Arborescence"]),
    ("Trees to network", ["From trees", "to a network"], "Who supplies text, and who collects it?", ["Ranking and groups", "The real network"]),
    ("Results and demo", ["Results", "and demo"], "Can we trust the origin, and how do stories spread?", ["Timestamp noise", "Cascades", "Dashboard"])]
X0, W0, XR = 3.45, 9.28, 12.73
_panel = []

def opener(k, p):
    s = new(k, LO)
    if not _panel:     # the tinted panel lives on the layout, below everything else
        r = s.shape(SH.RECTANGLE, 0, 0, 3.0, 7.5, MIST, name="part panel"); LO.shapes._spTree.insert(2, r._element); _panel.append(1)
    n, lines, q, items = PARTS[p - 1]
    s.text(.5, .72, 2.2, .3, "PART", 13, MUTE, True, name="part word")
    s.text(.5, .95, 2.2, 1.15, str(p), 66, TEAL, True, anchor="m", name="part number")
    s.text(.5, 2.25, 2.3, .42 * len(lines), lines, 23, INK, True, name="part name")
    s.text(.5, 2.42 + .42 * len(lines), 2.2, 1.0, q, 16, MUTE, name="part question")
    y0 = 6.85 - .42 * len(items)
    s.line(.6, y0 + .2, .6, y0 + .2 + .42 * (len(items) - 1), PALE, 2, False, name="path")
    for j, t in enumerate(items):
        y = y0 + .2 + j * .42
        s.shape(SH.OVAL, .53, y - .07, .14, .14, TERRA if j == 0 else MIST, TERRA if j == 0 else GREY, 1.25, name=f"stop {t}")
        s.text(.8, y - .15, 2.0, .3, t, 13, INK if j == 0 else MUTE, j == 0, anchor="m", name=f"stop text {t}")
    return s

def page(k, p):
    s = new(k); w = 12.13 / 5
    for j, (n, *_) in enumerate(PARTS):
        on = j + 1 == p; x = .6 + j * w
        if on: s.pill(x + .2, .24, w - .4, .34, MIST, name="current part", r=.17)
        s.text(x, .24, w, .34, f"{j + 1}   {n}", 12, TEAL if on else MUTE, on, "c", "m", name=f"nav {n}")
    return s

# ------------------------------------------------------------------ 1 title
s = new(1, L0, False)
s.s.placeholders[1].text_frame.text = "Link analysis of text-propagation networks in Vietnamese online media"
s.shape(SH.OVAL, 6.95, .55, 6.2, 6.2, DEEP2, name="backdrop")
# the real tree of the example story: each card is an article, the orange line is the passage they share
def article(x, y, w, h, name, wire=False):
    s.shadow(s.pill(x, y, w, h, WHITE, name=f"article {name}", r=.1), 14, 3, 25)
    if wire: s.shape(SH.ROUNDED_RECTANGLE, x, y, w, .34, TERRA, name="wire header", r=.1); s.shape(SH.RECTANGLE, x, y + .2, w, .14, TERRA, name="wire header base")
    s.text(x + .14, y + .06, w - .2, .24, name, 12, WHITE if wire else TEAL, True, anchor="m", name=f"outlet {name}")
    for k, (f, c) in enumerate(((.85, LINE), (.72, TERRA), (.9, LINE), (.55, LINE))):
        yy = y + .48 + k * .14
        if yy + .06 < y + h - .08: s.shape(SH.ROUNDED_RECTANGLE, x + .14, yy, (w - .28) * f, .065, c, name="text line", r=.03)
C = {"ttx": (7.05, 3.05, 1.6, 1.15, "TTXVN"), "vnp": (9.05, 1.5, 1.55, 1.0, "VietnamPlus"), "vov": (9.05, 4.2, 1.55, 1.0, "VOV"),
     "vne": (11.5, 2.55, 1.45, 1.0, "VnExpress"), "vtv": (11.5, 3.85, 1.45, 1.0, "VTV"), "tn": (11.5, 5.15, 1.45, 1.0, "Thanh Niên")}
mid = lambda k, side: (C[k][0] + (C[k][2] if side == "r" else 0), C[k][1] + C[k][3] / 2)
for a, b, cr in (("ttx", "vnp", 1), ("ttx", "vov", 1), ("vov", "vne", 0), ("vov", "vtv", 0), ("vov", "tn", 0)):
    (x1, y1), (x2, y2) = mid(a, "r"), mid(b, "l"); s.line(x1 + .05, y1, x2 - .07, y2, TERRA if cr else PALE, 2 if cr else 1.5, dash=None if cr else DASH, name=f"{a} to {b}")
for k, (x, y, w, h, n) in C.items(): article(x, y, w, h, n, k == "ttx")
s.text(7.05, 6.45, 5.8, .3, [[("— ", dict(color=TERRA, bold=True)), ("the same passage travels from the wire to five outlets", {})]], 12, PALE, name="cover caption")
s.text(.8, 5.1, 6.4, .8, ["Phạm Thị Ngọc Anh,  Trần Mai Dương", "Vũ Thuỳ Linh,  Phạm Gia Bảo"], 17, WHITE, sp=4, name="team")
s.text(.8, 6.2, 6.4, .3, "Group 10   |   IT4868E Web Mining   |   HUST   |   December 2026", 14, PALE, name="course")

# ------------------------------------------------------------------ 2 problem
s = opener(2, 1)
s.text(X0, 1.45, W0, .4, "The same story reaches many outlets. Who took the text from whom?", 17, MUTE, anchor="m", name="lead")
steps = [("Source writes", "a wire report, or a release from a ministry, police or company", TEAL),
         ("Outlets reuse it", "word for word, cut, or rewritten, often within a few hours", TEAL),
         ("Trail is weak", "credits are often missing and publish times lie close together", TEAL),
         ("Our goal", "recover the propagation path from text, credits and time", TERRA)]
W, GP = 2.05, (W0 - 4 * 2.05) / 3; X = [X0 + i * (W + GP) for i in range(4)]
for i, (a, b, col_) in enumerate(steps):
    x = X[i]; s.tshape(SH.OVAL, x, 2.25, .62, .62, str(i + 1), col_ if i == 3 else MIST, 20, WHITE if i == 3 else TEAL, True, name=f"step {i + 1}")
    s.text(x, 3.1, W, .4, a, 18, DTERRA if i == 3 else INK, True, name=a); s.text(x, 3.58, W, 1.3, b, 15, MUTE, name=f"{a} text")
    if i < 3: s.line(x + .75, 2.56, X[i + 1] - .13, 2.56, GREY, 1.5, name="step arrow")
s.rule(X0, 5.0, XR, 5.0)
s.head(X0, 5.25, 4, "In one real story from our data")
for j, (v, b) in enumerate((("5", "outlets carry the same story"), ("2", "of them credit the wire, TTXVN"), ("1st", "publisher is not the source"))):
    x = X0 + j * 3.1; s.text(x, 5.6, 3.0, 1.0, [[(v, dict(bold=True, size=28, color=TEAL))], [(b, dict(size=15, color=MUTE))]], name=f"fact {j + 1}")

# ------------------------------------------------------------------ 3 roadmap
s = page(3, 1)
cwid = 12.13 / 6; cx = [.6 + (i + .5) * cwid for i in range(6)]; cy = 3.05; D = 1.2
for (a, b, lab) in ((0, 1, "2   Pages to pairs"), (2, 3, "3   Pairs to trees"), (4, 4, "4   Network"), (5, 5, "5   Results")):
    x1, x2 = cx[a] - cwid / 2 + .15, cx[b] + cwid / 2 - .15
    s.text(x1, 1.6, x2 - x1, .3, lab, 15, TEAL, True, "c", name=f"group {lab}"); s.line(x1, 2.02, x2, 2.02, PALE, 2.5, False, name="group line")
st = ["Crawl", "Similar pairs", "Edge model", "Story trees", "Link analysis", "Dashboard"]
for i in range(5): s.line(cx[i] + D / 2 + .1, cy, cx[i + 1] - D / 2 - .1, cy, GREY, 1.5, name="step arrow")
for i, (x, t) in enumerate(zip(cx, st)):
    s.shape(SH.OVAL, x - D / 2, cy - D / 2, D, D, LTEAL if i not in (2, 3, 4) else TEAL, name=f"step {t}"); s.text(x - 1, 3.8, 2, .32, t, 16, INK, True, "c", name=f"step label {t}")
x = cx[0]; s.shape(SH.FOLDED_CORNER, x - .23, cy - .32, .46, .64, WHITE, TEAL, 1.25, name="page"); [s.line(x - .13, cy - .16 + j * .13, x + .13, cy - .16 + j * .13, TEAL, 1.1, False, name="text line") for j in range(3)]
x = cx[1]; s.shape(SH.FOLDED_CORNER, x - .34, cy - .34, .4, .53, WHITE, TEAL, 1.25, name="page"); s.shape(SH.FOLDED_CORNER, x - .06, cy - .17, .4, .53, WHITE, TEAL, 1.25, name="page")
x = cx[2]; s.text(x - .6, cy - .3, 1.2, .6, [[("p", dict(italic=True))]], 32, WHITE, True, "c", "m", name="p")
def mini(x, y, pts, ed, c, d=.16):
    for a, b in ed: s.line(*[v for q in (pts[a], pts[b]) for v in (x + q[0], y + q[1])], c, 1.25, False, name="mini edge")
    for q in pts: s.shape(SH.OVAL, x + q[0] - d / 2, y + q[1] - d / 2, d, d, c, name="mini node")
mini(cx[3], cy, [(0, -.33), (-.22, 0), (.22, 0), (-.33, .3), (-.09, .3), (.28, .3)], [(0, 1), (0, 2), (1, 3), (1, 4), (2, 5)], WHITE)
mini(cx[4], cy, [(-.33, -.09), (0, -.35), (.33, -.09), (.2, .3), (-.2, .3)], [(0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (1, 3), (0, 2)], WHITE)
x = cx[5]; [s.shape(SH.RECTANGLE, x - .3 + j * .22, cy + .3 - h, .15, h, TEAL, name="bar") for j, h in enumerate((.28, .58, .42))]
for (a, b, q, t) in ((0, 1, "Scale", "51,508 articles give 40,566 candidate pairs and 4,351 stories."), (2, 2, "RQ1", "Is the text reused?"), (3, 3, "RQ2", "Can we find the origin?"),
                     (4, 4, "RQ3", "Which outlets form communities?"), (5, 5, "RQ4", "How far and how fast do stories spread?")):
    x1, x2 = cx[a] - cwid / 2 + .15, cx[b] + cwid / 2 - .15
    s.text(x1, 4.55, x2 - x1, 1.3, [[(q, dict(bold=True, color=TEAL if q != "Scale" else MUTE, size=16))], t], 15, sp=3, align="c", name=f"{q} text")
s.rule(.6, 6.0, XR, 6.0)
s.text(.6, 6.2, 12.13, .45, [[("An edge means ", {}), ("text propagation", dict(bold=True, color=TEAL)), (": directly or through a shared source. It is never a claim of copying.", {})]], 17, align="c", anchor="m", name="edge rule")

# ------------------------------------------------------------------ 4 data
s = opener(4, 2)
per = [("Thanh Niên", 7766), ("Tuổi Trẻ", 7681), ("Dân Trí", 7138), ("VietNamNet", 6014), ("VnExpress", 5404), ("VietnamPlus", 5279), ("Znews", 4339), ("VTV", 4017), ("VOV", 3870)]
assert sum(v for _, v in per) == 51508
s.text(X0, 1.5, 5.0, .5, [[("51,508", dict(bold=True, size=30, color=TEAL)), ("  articles, 9 Nov to 7 Dec", dict(size=16, color=MUTE))]], anchor="m", name="total")
d = CategoryChartData(); d.categories = [a for a, _ in per]; d.add_series("Articles", [v for _, v in per])
c = s.chart(CT.BAR_CLUSTERED, X0 - .1, 2.15, 5.1, 4.7, d, "Articles per outlet", "Bar chart: articles per outlet", 14)
c.category_axis.reverse_order = True; quiet(c.category_axis, line=False); quiet(c.value_axis, line=False, labels=False); c.value_axis.minimum_scale = 0; c.category_axis.tick_labels.font.color.theme_color = INK
pl = c.plots[0]; pl.gap_width = 55; bars(c, [TEAL], fmt="#,##0", size=13)
s.line(8.85, 1.6, 8.85, 6.8, LINE, 1, False, name="divider")
s.head(9.2, 1.6, 3.5, "How the crawler works")
fl = [("Sitemaps and listing pages", "find the article links", TEAL), ("robots.txt check", "1.5 s apart, VOV 20 s", TERRA), ("Article page", "one worker per site", TEAL), ("Clean text, time, credits", "10,937 articles name a source", TEAL)]
s.line(9.42, 2.45, 9.42, 2.45 + 3 * 1.2, PALE, 2, False, name="crawler path")
for j, (a, b, col) in enumerate(fl):
    y = 2.45 + j * 1.2; s.tshape(SH.OVAL, 9.22, y - .2, .4, .4, str(j + 1), col, 14, WHITE, True, name=f"step {j + 1}")
    s.text(9.85, y - .22, 2.9, .9, [[(a, dict(bold=True, size=16))], [(b, dict(size=14, color=MUTE))]], sp=1, name=a)

# ------------------------------------------------------------------ 5 shingles
s = page(5, 2)
wa = "Thủ tướng Cộng hòa Séc Andrej Babis tham quan phố cổ Hà Nội".split(); wb = "Andrej Babis tham quan phố cổ Hà Nội tối qua".split(); col = wa + ["tối", "qua"]
wd = [.122 * len(w) + .18 for w in col]; xs = []; x = 1.8
for i, w in enumerate(wd): xs.append(x); x += w + (.17 if i == 4 else .07)
for lab, y, i0, n in (("Text A", 1.6, 0, len(wa)), ("Text B", 2.6, 5, len(wb))):
    s.text(.6, y, 1.2, .48, lab, 17, INK, True, anchor="m", name=lab)
    for j in range(i0, i0 + n): s.tshape(SH.ROUNDED_RECTANGLE, xs[j], y, wd[j], .48, col[j], LTEAL if 5 <= j <= 12 else SAND, 15, r=.08, name=f"word {col[j]}")
s.shape(SH.ROUNDED_RECTANGLE, xs[0] - .06, 1.53, xs[4] + wd[4] - xs[0] + .12, .62, None, TERRA, 1.75, name="one shingle", r=.1)
s.text(xs[0] - .04, 2.2, 3.1, .3, "one shingle = 5 words", 15, DTERRA, True, name="shingle label")
s.rule(.6, 3.45, XR, 3.45)
s.shape(SH.OVAL, .9, 3.8, 2.6, 2.6, LSLATE, SLATE, 1.25, name="set A"); o = s.shape(SH.OVAL, 2.65, 4.0, 2.2, 2.2, LTEAL, TEAL, 1.25, name="set B")
o.fill.fore_color._xFill.find(qn("a:schemeClr")).append(etree.fromstring(f'<a:alpha xmlns:a="{A}" val="75000"/>'))
for x, t, b in ((1.72, "5", "only in A"), (3.15, "4", "shared"), (4.25, "2", "only in B")): s.text(x - .6, 4.68, 1.2, .8, [[(t, dict(size=26, bold=True))], [(b, dict(size=13))]], align="c", name=b)
s.text(.9, 6.5, 3.95, .3, "Shingles of A and B", 14, MUTE, align="c", name="venn caption")
for y, im, w, t, b in ((3.85, "jac", 3.25, "Jaccard", "How equal are the two sets?"), (5.4, "cont", 3.2, "Containment", "How much of B is in A? The reverse is only 0.44: a hint for the direction.")):
    s.pic(I + im + ".png", 5.6, y + .1, w, alt=f"{t} formula"); s.text(9.3, y, 3.43, 1.15, [[(t, dict(bold=True, size=18, color=TEAL))], b], 16, anchor="m", sp=2, name=f"{t} text")
s.rule(5.6, 5.12, XR, 5.12, name="formula divider")

# ------------------------------------------------------------------ 6 LSH
s = page(6, 2)
s.head(.6, 1.6, 5.7, "Signature: 128 MinHash values in 64 bands of 2")
sig = [[(12, 7), (3, 9), (5, 5), (8, 2), (6, 11)], [(4, 7), (3, 9), (8, 1), (10, 2), (6, 4)]]
for r, (lab, y) in enumerate((("A", 2.15), ("B", 3.4))):
    s.tshape(SH.OVAL, .6, y + .02, .56, .56, lab, SLATE, 18, WHITE, True, name=f"article {lab}")
    for j, (a, b) in enumerate(sig[r]):
        m = j == 1; s.tshape(SH.ROUNDED_RECTANGLE, 1.4 + j * .88, y, .8, .6, f"{a}  {b}", TEAL if m else SAND, 16, WHITE if m else INK, m, r=.1, name=f"band {j+1} {lab}")
    s.text(5.85, y, .4, .6, "...", 20, MUTE, True, anchor="m", name="more bands")
s.line(2.68, 2.82, 2.68, 3.35, TEAL, 2, False, name="match"); s.text(2.83, 2.86, 3.5, .45, "one equal band: candidate pair", 16, TEAL, True, anchor="m", name="match label")
s.text(.6, 4.3, 5.8, 1.0, ["Then check the exact containment, and add", "pairs with TF-IDF cosine of 0.35 or more.", "All pairs lie within 72 hours."], 16, INK, sp=1, name="verify")
d = XyChartData()
for nm, b, r in (("64 bands of 2", 64, 2), ("5 bands of 25", 5, 25)):
    q = d.add_series(nm); [q.add_data_point(i / 50, 1 - (1 - (i / 50) ** r) ** b) for i in range(51)]
CX, CY, CW, CH = 6.85, 1.95, 5.9, 3.45
s.pic(I + "lsh.png", 7.65, 1.55, 3.0, alt="Probability that a pair becomes a candidate: 1-(1-s^r)^b")
c = s.chart(CT.XY_SCATTER_LINES_NO_MARKERS, CX, CY, CW, CH, d, "LSH S-curves", "S-curves of the LSH candidate probability for 64 bands of 2 and 5 bands of 25", 12)
inner(c, .09, .05, .88, .75)
for ax, t, mj, f in ((c.category_axis, "Jaccard similarity s of the pair", .2, "0.0"), (c.value_axis, None, .25, "0%")):
    quiet(ax, grid=ax is c.value_axis); ax.minimum_scale, ax.maximum_scale, ax.major_unit = 0, 1, mj; ax.tick_labels.number_format = f; ax.tick_labels.number_format_is_linked = False
    if t: ax.has_title = True; ax.axis_title.text_frame.text = t; q = ax.axis_title.text_frame.paragraphs[0].runs[0].font; q.size = Pt(13); q.bold = False; q.color.theme_color = MUTE
for q, col_ in zip(c.plots[0].series, (TEAL, TERRA)): q.smooth = False; q.format.line.color.theme_color = col_; q.format.line.width = Pt(2.75)
px = lambda v: CX + CW * (.09 + .88 * v); py = lambda v: CY + CH * (.05 + .75 * (1 - v))
s.shape(SH.OVAL, px(.2) - .08, py(.927) - .08, .16, .16, TEAL, WHITE, 1.5, name="point 0.2"); s.text(px(.24), py(.80), 2.6, .5, [[("64 bands of 2", dict(bold=True, color=TEAL))], "finds similar articles"], 14, name="curve label 1")
s.text(px(.56), py(.42), 1.8, .5, [[("5 bands of 25", dict(bold=True, color=DTERRA))], "finds duplicates"], 14, name="curve label 2")
s.rule(.6, 5.6, XR, 5.6)
for j, (a, b, col_) in enumerate((("1.3 billion", "possible pairs", MUTE), ("40,566", "candidate pairs", TEAL), ("4,351", "multi-outlet stories", TEAL))):
    x = .6 + j * 4.215; s.text(x, 5.8, 3.7, 1.0, [[(a, dict(bold=True, size=28, color=col_))], [(b, dict(size=15, color=MUTE))]], align="c", name=b)
    if j < 2: s.line(x + 3.75, 6.2, x + 4.15, 6.2, GREY, 1.5, name="funnel arrow")

# ------------------------------------------------------------------ 7 edge model
pd_ = G["edge_model"]; auc = lambda t, f: pd_[t][f]["unweighted"]["auc"]
s = opener(7, 3)
s.head(X0, 1.6, 3.0, "Logistic regression"); s.pic(I + "sig.png", X0, 2.02, 2.6, alt="P(y=1|z) = 1/(1+exp(-(w z + b)))")
s.text(X0, 2.72, 3.0, .55, "z: standardised features of the pair", 13, MUTE, name="logistic note")
cxs = [6.75, 8.85, 10.95]; cw = [1.8, 1.8, 1.78]
for x, w, a, b, col_ in ((cxs[0], cw[0], "P(same story)", "cosine, title, delay, numbers, quotes, credits", TEAL), (cxs[1], cw[1], "P(text reuse)", "containment C(B,A) and shared sentences", TEAL), (cxs[2], cw[2], "p(edge)", "text propagated", DTERRA)):
    s.tshape(SH.ROUNDED_RECTANGLE, x, 1.55, w, .62, a, col_, 16, WHITE, True, r=.31, name=f"{a} pill"); s.text(x, 2.3, w, .95, b, 13, MUTE, align="c", name=f"{a} features")
for x, t in ((8.55, "×"), (10.65, "=")): s.text(x, 1.55, .3, .62, t, 24, INK, True, "c", "m", name=f"sign {t}")
ex = [("VOV, then VTV", ["Babis visits Hanoi's Old Quarter"], "1.00", "1.00", "1.00"), ("Same template, other guest", ["PM of Singapore will visit,", "PM of Czechia will visit"], "0.13", "0.99", "0.13"), ("Same event, own words", ["Magnitude 7.5 earthquake", "near Alaska"], "1.00", "0.10", "0.10")]
s.rule(X0, 3.45, XR, 3.45)
for j, (a, b, *v) in enumerate(ex):
    y = 3.55 + j * .85; s.text(X0, y, 3.2, .75, [[(a, dict(bold=True, size=15))], *[[(q, dict(size=12, color=MUTE))] for q in b]], anchor="m", name=f"example text {j+1}")
    for x, q, w in zip(cxs, v, cw): s.text(x, y, w, .75, q, 20, DTERRA if float(q) < .5 else TEAL, True, "c", "m", name="value")
    s.rule(X0, y + .8, XR, y + .8)
s.text(X0, 6.25, W0, .5, "One weak factor is enough to reject the edge.", 18, INK, True, anchor="m", name="message")

# ------------------------------------------------------------------ 8 testing
s = page(8, 3)
for j, (a, b) in enumerate((("300 labelled pairs", "sampled by overlap and topic"), ("5 grouped folds", "pairs sharing an article stay together"), ("Out-of-fold scores", "the model never saw the pair"))):
    x = .6 + j * 4.21; s.tshape(SH.OVAL, x, 1.62, .5, .5, str(j + 1), MIST, 16, TEAL, True, name=f"protocol {j+1}")
    s.text(x + .65, 1.55, 3.1, .7, [[(a, dict(bold=True, size=16))], [(b, dict(size=13, color=MUTE))]], anchor="m", name=a)
    if j < 2: s.line(x + 3.7, 1.87, x + 4.05, 1.87, GREY, 1.5, name="protocol arrow")
s.rule(.6, 2.6, XR, 2.6)
s.head(.6, 2.85, 6.5, "AUC with 95% bootstrap intervals")
ax0, ax1 = 2.65, 6.6; fx_ = lambda v: ax0 + (v - .7) / .3 * (ax1 - ax0)
for v in (.7, .8, .9, 1.0): s.line(fx_(v), 3.35, fx_(v), 6.45, LINE, .75, False, name="grid"); s.text(fx_(v) - .3, 6.5, .6, .25, f"{v:.1f}", 13, MUTE, align="c", name="tick")
for i, (tt, key) in enumerate((("Text propagation", "propagation"), ("Strict derivation", "derived"))):
    y = 3.35 + i * 1.55; s.text(.6, y, 3.0, .3, tt, 15, INK, True, name=f"target {tt}")
    for j, (lab, f, col_) in enumerate((("our model", "p_derived", TEAL), ("cosine", "cosine", GREY), ("containment", "cont_dst_in_src", TERRA))):
        u = pd_[key][f]["unweighted"]; yy = y + .5 + j * .36; lo, hi = u["auc_ci"]
        s.text(.8, yy - .15, 1.7, .3, lab, 14, INK if j == 0 else MUTE, j == 0, anchor="m", name=f"{tt} {lab}"); s.line(fx_(lo), yy, fx_(hi), yy, col_, 2.5, False, name="interval")
        s.shape(SH.OVAL, fx_(u["auc"]) - .09, yy - .09, .18, .18, col_, BG, 1, name="auc point"); s.text(6.8, yy - .15, .75, .3, f"{u['auc']:.2f}", 15, INK, j == 0, anchor="m", name="auc value")
s.line(7.85, 2.85, 7.85, 6.8, LINE, 1, False, name="divider")
sh = G["population_share"]; s.head(8.2, 2.85, 4.5, "What are the candidate pairs?")
for j, (t, f, col_) in enumerate((("same story", "same_story", LSLATE), ("propagation", "propagation", LTEAL), ("strictly derived", "derived", TERRA))):
    v = sh[f][0]; y = 3.4 + j * .7; s.shape(SH.ROUNDED_RECTANGLE, 8.2, y, 4.4 * v, .5, col_, r=.08, name=f"share {t}")
    s.text(8.2 + (.15 if v > .3 else 4.4 * v + .12), y, 3.6, .5, [[(f"{v:.0%}", dict(bold=True)), (f"  {t}", {})]], 16, anchor="m", name=f"share text {t}")
s.text(8.2, 5.65, 4.5, 1.0, ["Most shared text has a common source.", "Few articles are made from another one."], 16, sp=5, anchor="m", name="share reading")

# ------------------------------------------------------------------ 9 arborescence
s = page(9, 3)
s.head(.6, 1.72, 2.0, "Edge score"); s.pic(I + "score.png", 2.6, 1.68, 8.9, alt="Edge score: logit p + 4 (containment difference) + 2 credit - 0.5 ln(1+delay)")
s.rule(.6, 2.45, XR, 2.45)
s.head(.6, 2.75, 5.4, "Which parent fits the VTV article?")
d = CategoryChartData(); d.categories = ["VOV", "VietnamPlus", "VnExpress", "no parent"]; d.add_series("score", [4.53, 4.09, .65, 0])
c = s.chart(CT.BAR_CLUSTERED, .5, 3.1, 5.4, 2.2, d, "Candidate parents of VTV", "Scores of the candidate parents: VOV 4.53, VietnamPlus 4.09, VnExpress 0.65, no parent 0", 15)
c.category_axis.reverse_order = True; quiet(c.category_axis, line=False); quiet(c.value_axis, line=False, labels=False); c.value_axis.minimum_scale = 0; c.value_axis.maximum_scale = 5.4; c.category_axis.tick_labels.font.color.theme_color = INK
pl = c.plots[0]; pl.gap_width = 45; bars(c, [GREY], fmt="0.00", size=15); pt = pl.series[0].points[0]; pt.format.fill.solid(); pt.format.fill.fore_color.theme_color = TEAL
s.text(.6, 5.5, 5.4, 1.3, [[("One parent per node, highest total score.", dict(bold=True))], "Credited source: score 5. No parent: score 0.", "Cycles are solved by Chu-Liu/Edmonds."], 16, sp=3, name="rule")
s.line(6.3, 2.75, 6.3, 6.8, LINE, 1, False, name="divider")
s.head(6.65, 2.75, 3.0, "Tree of the story"); s.pic(I + "arb.png", 9.85, 2.72, 2.6, alt="Tree with the highest total score")
Q = dict(root=(7.0, 4.75), ttx=(8.3, 4.75), vnp=(9.95, 3.75), vov=(9.95, 5.35), vne=(11.95, 4.05), vtv=(11.95, 5.15), tn=(11.95, 6.2)); rd = .2
def ed(a, b, t, col_=TEAL, w=2.25, dash=None, f=.5, dx=0, dy=-.17):
    (x1, y1), (x2, y2) = Q[a], Q[b]; s.edge(Q[a], Q[b], .27 if a == "ttx" else rd, .27 if b == "ttx" else rd, color=col_, w=w, dash=dash, name=f"edge {a}-{b}")
    s.text(x1 + (x2 - x1) * f - .35 + dx, y1 + (y2 - y1) * f - .13 + dy, .7, .26, t, 13, MUTE if col_ == GREY else INK, False, "c", "m", name=f"score {a}-{b}")
ed("root", "ttx", "0.00"); ed("ttx", "vnp", "5.00", TERRA, dx=-.28); ed("ttx", "vov", "5.00", TERRA, dx=-.08, dy=.24); ed("vov", "vne", "5.08", dx=-.12, dy=-.17); ed("vov", "vtv", "4.53", dy=-.16, f=.58); ed("vov", "tn", "4.31", dx=-.05, dy=.2)
ed("vnp", "vov", "4.07", GREY, 1.25, DASH, f=.5, dx=-.3, dy=0)
s.node(*Q["root"], .4, SAND, "root", 13, line=GREY); s.node(*Q["ttx"], .54, TERRA, "TTXVN", 14)
for j, t in (("vnp", "VietnamPlus"), ("vov", "VOV"), ("vne", "VnExpress"), ("vtv", "VTV"), ("tn", "Thanh Niên")): s.node(*Q[j], .4, TEAL, t, 13, below=j not in ("vnp", "vne"))
s.line(6.7, 6.6, 7.15, 6.6, GREY, 1.25, True, DASH, name="legend rejected"); s.text(7.25, 6.46, 2.2, .28, "candidate, not chosen", 12, MUTE, anchor="m", name="legend text")

# ------------------------------------------------------------------ 10 link analysis
s = opener(10, 4)
s.text(X0, 1.45, W0, .4, "All trees merge into one graph. A link points from child to parent, like a citation.", 16, MUTE, anchor="m", name="lead")
MG = dict(t=(1.48, .42), v=(1.48, 1.35), a=(.48, 2.05), b=(.48, 1.0), d=(2.48, 1.0), e=(2.48, 2.05)); ML = [("v", "t"), ("a", "v"), ("b", "v"), ("d", "v"), ("a", "b"), ("d", "e"), ("e", "d")]
gp = .3; cw = (W0 - 2 * gp) / 3
def mg(x0, y0, size, colr, labs, hot=()):
    for a, b in ML:
        off = .07 if (a, b) in (("d", "e"), ("e", "d")) else 0
        s.edge((x0 + MG[a][0], y0 + MG[a][1]), (x0 + MG[b][0], y0 + MG[b][1]), size[a] / 2, size[b] / 2, color=TERRA if (a, b) in hot else GREY, w=2.5 if (a, b) in hot else 1.5, off=off, gap=.04, name="citation")
    for j, (x, y) in MG.items(): s.node(x0 + x, y0 + y, size[j], colr[j], name=f"mini {j}")
    for j, t, ox, oy, al in labs: s.text(x0 + MG[j][0] + ox, y0 + MG[j][1] + oy - .14, 1.3, .28, t, 13, INK, True, al, "m", name=f"mini label {t}")
base = dict(t="EXT:ttxvn", v="vietnamplus", a="vtv", b="vov", d="dantri", e="tuoitre"); psz = {j: 2.6 * float(RK[v]["pagerank"]) ** .5 for j, v in base.items()}; eq = {j: .38 for j in base}
for j, (t, im, w, rd_, sz, cl, lab, hot) in enumerate((
    ("PageRank", "pr", 2.75, "High when important nodes cite it: originality", psz, {q: TEAL for q in base}, [("t", "TTXVN", .42, 0, "l"), ("v", "VietnamPlus", -.65, .62, "c")], ()),
    ("HITS", "hits2", 1.35, ["Authority: good source", "Hub: collects from them"], dict(eq, t=.6, v=.6), dict({q: LSLATE for q in base}, t=TERRA, v=TEAL), [("t", "authority", .4, 0, "l"), ("v", "hub", -.65, .62, "c")], (("v", "t"),)),
    ("Louvain", "mod", 2.65, "More links inside a group than expected by chance", eq, dict(t=GREY, v=TEAL, a=TEAL, b=TEAL, d=SLATE, e=SLATE), [], ()))):
    x = X0 + j * (cw + gp); s.text(x, 2.05, 3, .35, t, 20, TEAL, True, name=f"{t} title")
    if j: s.line(x - gp / 2, 2.1, x - gp / 2, 6.75, LINE, 1, False, name="column divider")
    if t == "Louvain": s.shape(SH.ROUNDED_RECTANGLE, x + .15, 3.17, 1.65, 1.75, MIST, r=.3, name="community 1"); s.shape(SH.ROUNDED_RECTANGLE, x + 2.13, 3.17, .7, 1.75, LSLATE, r=.3, name="community 2")
    mg(x, 2.5, sz, cl, lab, hot); s.pic(I + im + ".png", x + (cw - w) / 2, 5.08 if t != "HITS" else 4.88, w, alt=f"{t} formula"); s.text(x, 6.05, cw, .75, rd_, 15, align="c", anchor="m", name=f"{t} reading")

# ------------------------------------------------------------------ 11 network
s = page(11, 4)
pos = {"EXT:ttxvn": (1.3, 2.15), "vietnamplus": (2.75, 3.75), "vtv": (1.2, 5.6), "vov": (3.4, 5.85), "thanhnien": (4.9, 4.05), "dantri": (6.1, 2.35), "tuoitre": (6.1, 5.75), "vietnamnet": (7.3, 4.05), "znews": (8.25, 2.95), "EXT:tienphong": (7.65, 1.95), "EXT:vtc": (8.8, 1.95), "vnexpress": (8.2, 5.75)}
pos = {j: (x * .955 + .1, y * .87 + .55) for j, (x, y) in pos.items()}
dia = {j: 4.0 * float(RK[j]["pagerank"]) ** .5 for j in pos}; fl = {j: v for j, v in E.items() if j[0] in pos and j[1] in pos and j[0] != j[1] and v[0] >= 120}
missing = [j for j, v in E.items() if v[0] >= 120 and j[0] != j[1] and j not in fl]; assert not missing, missing
for (a, b), (n, cr) in sorted(fl.items(), key=lambda t: t[1][0]):
    s.edge(pos[a], pos[b], dia[a] / 2, dia[b] / 2, off=.07 if (b, a) in fl else 0, gap=.04, color=TERRA if cr > n / 2 else GREY, w=1.0 + 6.0 * n / 1459, size="sm" if n > 1000 else "med", name=f"flow {a} to {b}: {n}")
for j, (x, y) in pos.items():
    ext = j.startswith("EXT"); s.node(x, y, dia[j], TERRA if ext else TEAL if RK[j]["louvain"].startswith("1") else SLATE, name=f"node {NM[j]}")
for j, dx, dy, al in (("EXT:ttxvn", .62, -.12, "l"), ("vietnamplus", -2.5, -.14, "r"), ("vtv", -.95, .4, "c"), ("vov", -.95, .42, "c"), ("thanhnien", -1.45, -.68, "c"), ("dantri", -.95, -.72, "c"), ("tuoitre", -.95, .45, "c"), ("vietnamnet", .45, -.14, "l"), ("znews", -.95, .36, "c"), ("EXT:tienphong", -.95, -.58, "c"), ("EXT:vtc", -.95, -.58, "c"), ("vnexpress", -.95, .34, "c")):
    s.text(pos[j][0] + dx, pos[j][1] + dy, 1.9, .28, NM[j], 14, INK, True, al, "m", name=f"label {NM[j]}")
for (a, b), x, y in ((("EXT:ttxvn", "vietnamplus"), 1.18, 3.22), (("vietnamplus", "vtv"), 1.2, 4.55), (("vietnamplus", "vov"), 3.08, 4.72)): s.text(x, y, .75, .28, f"{E[(a,b)][0]:,}", 14, DTERRA if a[0] == "E" else MUTE, True, "c", "m", name="flow count")
s.text(.6, 1.6, 5, .28, "Flows of at least 120 text edges; node size is PageRank", 13, MUTE, name="flow note")
for j, (t, col_) in enumerate((("external source", TERRA), ("state media", TEAL), ("newspapers", SLATE))):
    x = .6 + j * 1.75; s.shape(SH.OVAL, x, 6.6, .18, .18, col_, name=f"key {t}"); s.text(x + .27, 6.54, 1.7, .3, t, 13, MUTE, anchor="m", name=f"key text {t}")
s.line(5.85, 6.69, 6.3, 6.69, TERRA, 2.5, name="key credited"); s.text(6.4, 6.54, .9, .3, "credited", 13, MUTE, anchor="m", name="key credited text"); s.line(7.4, 6.69, 7.85, 6.69, GREY, 1.75, name="key uncredited"); s.text(7.95, 6.54, 1.0, .3, "no credit", 13, MUTE, anchor="m", name="key uncredited text")
s.line(9.4, 1.6, 9.4, 6.8, LINE, 1, False, name="divider")
s.head(9.75, 1.6, 3, "PageRank"); top = sorted((j for j in RK if not j.startswith("EXT") or j == "EXT:ttxvn"), key=lambda j: -float(RK[j]["pagerank"]))
d = CategoryChartData(); d.categories = [NM[j] for j in top]; d.add_series("PageRank", [round(float(RK[j]["pagerank"]), 3) for j in top])
c = s.chart(CT.BAR_CLUSTERED, 9.6, 1.9, 3.15, 3.05, d, "PageRank", "PageRank of TTXVN and the nine outlets", 13); c.category_axis.reverse_order = True; quiet(c.category_axis, line=False); quiet(c.value_axis, line=False, labels=False); c.value_axis.minimum_scale = 0; c.value_axis.maximum_scale = .075; c.category_axis.tick_labels.font.color.theme_color = INK
pl = c.plots[0]; pl.gap_width = 40; bars(c, [SLATE], fmt="0.000", size=12); q = pl.series[0]
for i, j in enumerate(top):
    pt = q.points[i]; pt.format.fill.solid(); pt.format.fill.fore_color.theme_color = TERRA if j[0] == "E" else TEAL if RK[j]["louvain"].startswith("1") else SLATE
lv = CO["louvain"]; s.rule(9.75, 5.1, XR, 5.1)
s.text(9.75, 5.25, 3.0, 1.55, [[("Louvain: ", dict(bold=True, color=TEAL)), ("two groups", {})], f"modularity {float(lv['modularity']):.3f}, a weak split", f"NMI {float(lv['nmi_owner_group']):.2f} with owner type",
    [("HITS: ", dict(bold=True, color=TEAL)), (f"authority TTXVN {float(RK['EXT:ttxvn']['authority']):.2f}", {})], f"hub VietnamPlus {float(RK['vietnamplus']['hub']):.2f}"], 14, sp=2, name="community text")

# ------------------------------------------------------------------ 12 noise
s = opener(12, 5)
s.head(X0, 1.6, 5.5, "Synthetic stories: 150, truth known"); s.text(X0, 1.9, 5.5, .28, "Share of stories with the right origin at rank 1 (Acc@1)", 13, MUTE, name="y label")
mt = [("arborescence_tol", "Tree, tolerant", TEAL, 3.25), ("top_credit", "Most credited source", TERRA, 2.25), ("arborescence", "Tree, strict", TEAL, 1.5), ("pagerank", "PageRank", SLATE, 2.0), ("first", "First published", GREY, 2.0)]; sg = [0, 5, 15, 30, 60]
d = XyChartData()
for m, t, _, _ in mt: q = d.add_series(t); [q.add_data_point(x, Y[(m, float(x))]) for x in sg]
CX, CY, CW, CH = X0 - .1, 2.3, 3.95, 4.5
c = s.chart(CT.XY_SCATTER_LINES, CX, CY, CW, CH, d, "Origin accuracy under noise", "Origin accuracy at rank 1 against timestamp noise, synthetic stories", 13); inner(c, .12, .03, .85, .81)
for ax, t, mx, mj, f in ((c.category_axis, "Timestamp noise, sigma in minutes", 60, 15, "0"), (c.value_axis, None, 1, .25, "0.00")):
    quiet(ax, grid=ax is c.value_axis); ax.minimum_scale, ax.maximum_scale, ax.major_unit = 0, mx, mj; ax.tick_labels.number_format = f; ax.tick_labels.number_format_is_linked = False
    if t: ax.has_title = True; ax.axis_title.text_frame.text = t; q = ax.axis_title.text_frame.paragraphs[0].runs[0].font; q.size = Pt(13); q.bold = False; q.color.theme_color = MUTE
for q, (_, _, col_, w) in zip(c.plots[0].series, mt):
    q.smooth = False; q.format.line.color.theme_color = col_; q.format.line.width = Pt(w); q.marker.style = MS.CIRCLE; q.marker.size = 8 if w > 3 else 6; q.marker.format.fill.solid(); q.marker.format.fill.fore_color.theme_color = col_; q.marker.format.line.color.theme_color = BG
py = lambda v: CY + CH * (.03 + .81 * (1 - v))
c.plots[0].series[2].format.line.dash_style = DASH
LB = {"arborescence_tol": "tree, tolerant", "top_credit": "most credited", "arborescence": "tree, strict", "pagerank": "PageRank", "first": "first published"}
for (m, t, col_, _), yy in zip(mt, (py(.806), py(.63) - .25, py(.63), py(.63) + .25, py(.388))):
    v = Y[(m, 60.)]; s.text(7.4, yy - .15, 1.85, .3, [[(f"{v:.2f}", dict(bold=True)), (" " + LB[m], {})]], 13, {TERRA: DTERRA, GREY: MUTE}.get(col_, col_), anchor="m", name=f"label {t}")
s.line(9.4, 1.6, 9.4, 6.8, LINE, 1, False, name="divider")
s.head(9.75, 1.6, 3, "Real stories: 43 labelled")
gm = [("arborescence_tol", "tree, tolerant"), ("top_credit", "most credited source"), ("pagerank", "PageRank"), ("arborescence", "tree, strict"), ("first", "first published")]
bx, bw = 9.75, 2.3 / .25; ce = G["story_gold"]["reachable"] / G["story_gold"]["usable"]
for j, (m, t) in enumerate(gm):
    v = N[(m, 0.)]; y = 2.55 + j * .6; s.text(bx, y, 2.6, .26, t, 14, anchor="m", name=f"gold {t}"); s.shape(SH.RECTANGLE, bx, y + .27, bw * v, .2, TEAL if m == "arborescence_tol" else GREY, name=f"gold bar {t}"); s.text(bx + bw * ce + .12, y + .22, .6, .3, f"{v:.2f}", 15, INK, True, anchor="m", name=f"gold value {t}")
s.line(bx + bw * ce, 2.45, bx + bw * ce, 5.55, TERRA, 1.75, False, DASH, name="ceiling"); s.text(bx + bw * ce - .75, 2.1, 1.5, .3, f"ceiling {ce:.2f}", 14, DTERRA, True, "c", name="ceiling label")
s.text(9.75, 5.75, 2.98, 1.05, ["Counting credits does as well.", "Only 9 of 43 origins are in the graph."], 13, sp=3, anchor="m", name="gold text")

# ------------------------------------------------------------------ 13 cascades
a, e_ = CA["article"], CA["external"]; f1 = lambda r, k: round(float(r[k]), 1)
s = page(13, 5)
s.head(.6, 1.6, 5.4, "How we measure a cascade")
cs = [("Take the story's tree", "the cascade is the part below its origin"), ("Size", "count the articles in the story"), ("Speed", "hours until the 2nd, 3rd and 5th outlet join"), ("Compare by origin", "external source, such as TTXVN, or an outlet article")]
s.line(.82, 2.45, .82, 2.45 + 3 * 1.1, PALE, 2, False, name="cascade path")
for j, (a_, b) in enumerate(cs):
    y = 2.45 + j * 1.1; s.tshape(SH.OVAL, .62, y - .2, .4, .4, str(j + 1), TEAL, 14, WHITE, True, name=f"cascade step {j + 1}")
    s.text(1.25, y - .22, 4.7, .9, [[(a_, dict(bold=True, size=16))], [(b, dict(size=14, color=MUTE))]], sp=1, name=a_)
s.line(6.25, 1.6, 6.25, 6.8, LINE, 1, False, name="divider")
for j, (t, col_) in enumerate((("external source", TERRA), ("outlet article", SLATE))): s.shape(SH.OVAL, 6.6 + j * 2.3, 1.66, .2, .2, col_, name=f"key {t}"); s.text(6.9 + j * 2.3, 1.6, 2.2, .32, t, 15, anchor="m", name=f"key text {t}")
s.text(6.6, 2.2, 2.4, .6, ["Mean story size,", "articles"], 15, MUTE, name="size title"); s.text(9.1, 2.2, 3.4, .6, ["Median hours until", "the k-th outlet"], 15, MUTE, name="speed title")
for nm, x, w, cats, ks in (("Story size", 6.45, 2.25, ["all stories"], ["mean_size"]), ("Hours to k-th outlet", 9.0, 3.75, ["2nd", "3rd", "5th"], ["median_t2_h", "median_t3_h", "median_t5_h"])):
    d = CategoryChartData(); d.categories = cats; d.add_series("external source", [f1(e_, k) for k in ks]); d.add_series("outlet article", [f1(a, k) for k in ks])
    c = s.chart(CT.COLUMN_CLUSTERED, x, 2.85, w, 3.4, d, nm, f"{nm}: external source against outlet article", 14); quiet(c.category_axis); quiet(c.value_axis, line=False, labels=False); c.value_axis.minimum_scale = 0; c.value_axis.maximum_scale = 6; c.category_axis.tick_labels.font.color.theme_color = INK; pl = c.plots[0]; pl.gap_width = 55; pl.overlap = -5
    bars(c, [TERRA, SLATE], size=16, bold=True)
s.text(6.6, 6.4, 6.1, .35, f"{int(e_['n_stories']):,} stories start at an external source, {int(a['n_stories']):,} at an outlet", 14, MUTE, name="n")

# ------------------------------------------------------------------ 14 dashboard
s = page(14, 5)
def window(x, y, w, h, imgs):
    s.pill(x, y, w, h, WHITE, name="screenshot window", r=.14, lift=True); yy = y + .2
    for p_, iw, alt in imgs:
        q = s.pic(I + p_, x + (w - iw) / 2, yy, iw, alt=alt); yy += q.height / 914400 + .08
s.head(.6, 1.6, 4, "Starts at the wire"); s.text(.6, 1.9, 5, .3, "Search “babis pho co”", 14, MUTE, name="search 1")
window(.6, 2.35, 6.1, 4.5, [("d_head25690.png", 5.6, "Dashboard: predicted origin TTXVN, first published VietnamPlus, cascade size 5"), ("d_tree25690.png", 4.5, "Dashboard tree: TTXVN to VietnamPlus and VOV (credited); VOV to VnExpress, VTV and Thanh Niên (uncredited)")])
s.head(7.1, 1.6, 4, "Starts at an outlet?"); s.text(7.1, 1.9, 5, .3, "Search “parabol than den”", 14, MUTE, name="search 2")
window(7.1, 2.35, 5.63, 2.8, [("d_tree2573.png", 5.3, "Dashboard tree: VnExpress to Tuổi Trẻ, then VietNamNet, Dân Trí and VTV; Dân Trí to VietnamPlus and Thanh Niên; no credits")])
s.text(7.1, 5.5, 5.6, 1.3, [[("Seven outlets, no credit.", dict(bold=True, size=17))], "The likely source is a university announcement that is not in our graph."], 16, sp=4, name="limit text")

# ------------------------------------------------------------------ 15 takeaways
s = new(15, LC, False)
an = [("Edge model", f"{auc('propagation','p_derived'):.2f}", "AUC for text propagation, like the best single feature"), ("Origin", f"{Y[('arborescence_tol',60.)]:.2f}", "with 60 min of noise, next best 0.65 (synthetic); a tie on real stories"),
      ("Network", "TTXVN", "is the top source; state media and newspapers split only weakly"), ("Spread", f"{f1(e_,'median_t3_h')} h", f"to the third outlet for external sources, {f1(a,'median_t3_h')} h for outlets")]
for j, (t, v, b) in enumerate(an):
    x = .6 + (j % 2) * 3.35; y = 1.6 + (j // 2) * 1.95
    s.text(x, y, 3.0, 1.8, [[(t.upper(), dict(size=12, bold=True, color=PALE))], [(v, dict(size=30, bold=True, color=WHITE))], [(b, dict(size=15, color=PALE))]], sp=2, name=f"finding {t}")
s.line(7.3, 1.6, 7.3, 5.3, DEEP3, 1, False, name="divider")
s.text(7.65, 1.6, 5, .3, "MAIN LIMIT: UNSEEN SOURCES", 12, PALE, True, name="limit title")
g = (8.75, 2.85); s.node(*g, .72, DEEP, name="ghost", line=TERRA, dash=DASH, lw=1.75); s.text(8.25, 2.6, 1.0, .5, "?", 24, TERRA, True, "c", "m", name="ghost mark"); s.text(7.6, 3.28, 2.3, .5, ["official release,", "not in the graph"], 13, PALE, align="c", name="ghost label")
for x, y in ((11.0, 2.3), (11.3, 2.95), (11.0, 3.6)): s.edge(g, (x, y), .36, .17, color=TERRA, w=1.75, dash=DASH, name="unseen edge"); s.node(x, y, .34, PALE, name="outlet")
s.text(7.65, 4.1, 5.1, 1.2, [[("34 of 43", dict(bold=True, size=20, color=WHITE)), ("  known origins are missing.", {})], "Next step: add the offices and companies that articles name as nodes."], 16, PALE, sp=3, name="limit text")
s.line(.6, 5.65, XR, 5.65, DEEP3, 1, False, name="bottom rule")
s.pic(I + "qr.png", .6, 5.85, .95, alt="QR code: github.com/srccuapgb/web_mining")
s.text(1.85, 5.85, 10.5, .95, [[("github.com/srccuapgb/web_mining", dict(bold=True, size=20, color=WHITE))], "Thank you. We are happy to take your questions."], 17, PALE, anchor="m", sp=3, name="link")
s.s.shapes[-1].click_action.hyperlink.address = "https://github.com/srccuapgb/web_mining"

out = sys.argv[1]; prs.save(out)
tot = {}
for i, (t, w, sec, nw) in enumerate(PLAN, 1): tot[w] = tot.get(w, 0) + sec; print(i, sec, nw, w, "|", t)
print(sum(tot.values()), tot)
