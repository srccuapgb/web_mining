"""Small drawing layer over python-pptx for Group10_Slide.pptx (see build.py)."""
import re, math
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_THEME_COLOR as TC, MSO_LINE
from pptx.enum.shapes import MSO_SHAPE as SH, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN as AL, MSO_ANCHOR as AN
from pptx.enum.chart import XL_CHART_TYPE as CT, XL_LABEL_POSITION as LP, XL_TICK_LABEL_POSITION as TL, XL_TICK_MARK as TM, XL_MARKER_STYLE as MS
from pptx.chart.data import CategoryChartData, XyChartData
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from lxml import etree

FONT = "Avenir Next"
HEX = dict(dk1="2B3440", lt1="F5F3EE", dk2="5F6B76", lt2="E9E3D6", accent1="2F6F73", accent2="C9785D",
           accent3="4A6583", accent4="A3ACB4", accent5="D6E4E3", accent6="F4E1D9", hlink="2F6F73", folHlink="4A6583")
INK, BG, MUTE, SAND, TEAL, TERRA, SLATE, GREY, LTEAL, LTERRA = (TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2,
    TC.ACCENT_1, TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5, TC.ACCENT_6)
WHITE = RGBColor(255, 255, 255); LSLATE = RGBColor(0xDD, 0xE4, 0xEC); LINE = RGBColor(0xD9, 0xD5, 0xCC)
DEEP, DEEP2, DEEP3 = RGBColor(0x2E, 0x5B, 0x5F), RGBColor(0x3B, 0x69, 0x6D), RGBColor(0x4D, 0x7C, 0x80)
MIST = RGBColor(0xE4, 0xEC, 0xEA); PALE = RGBColor(0xCC, 0xDF, 0xDD); DTERRA = RGBColor(0xA8, 0x55, 0x3B)
A = "http://schemas.openxmlformats.org/drawingml/2006/main"

def setc(cf, c):
    if isinstance(c, RGBColor): cf.rgb = c
    else: cf.theme_color = c

def _clear_ph(sp, anchor=None):
    bp = sp._element.txBody.find(qn("a:bodyPr"))
    for a in ("lIns", "rIns", "tIns", "bIns"): bp.set(a, "0")
    for c in list(bp): bp.remove(c)
    if anchor: bp.set("anchor", anchor)

def _lvl(sp, xml):
    ls = sp._element.txBody.find(qn("a:lstStyle"))
    for c in list(ls): ls.remove(c)
    ls.append(etree.fromstring(f'<a:lvl1pPr xmlns:a="{A}" {xml}</a:lvl1pPr>'))

def new_prs():
    """Theme colours and font, and four layouts: Title, Content, Part opener, Closing."""
    prs = Presentation(); prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    m = prs.slide_master; th = m.part.part_related_by(RT.THEME); x = th.blob.decode("utf8")
    for k, v in HEX.items(): x = re.sub(rf"<a:{k}>.*?</a:{k}>", f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>', x, flags=re.S)
    x = re.sub(r'(<a:(?:major|minor)Font>\s*<a:latin typeface=")[^"]*', r"\g<1>" + FONT, x)
    x = re.sub(r'(<a:theme [^>]*name=")[^"]*', r"\g<1>Group 10", x); th._blob = x.encode("utf8")
    f = m.background.fill; f.solid(); f.fore_color.theme_color = BG
    lay = list(prs.slide_layouts); keep = (lay[0], lay[5], lay[1], lay[3])
    for l in lay:
        if l not in keep: prs.slide_layouts.remove(l)
    for l, n in zip(keep, ("Title", "Content", "Part opener", "Closing")): l._element.cSld.set("name", n)
    for l in keep[2:]:
        for sp in list(l.placeholders):
            if any(q in str(sp.placeholder_format.type) for q in ("OBJECT", "BODY")): sp._element.getparent().remove(sp._element)
    for l in (keep[0], keep[3]):
        f = l.background.fill; f.solid(); f.fore_color.rgb = DEEP
    for part in (m, *keep):
        for sp in list(part.placeholders):
            t = str(sp.placeholder_format.type)
            if t.split(" ")[0] in ("DATE", "FOOTER"): sp._element.getparent().remove(sp._element)
            elif t.startswith("SLIDE_NUMBER"):
                sp.left, sp.top, sp.width, sp.height = Inches(12.13), Inches(6.98), Inches(.6), Inches(.3)
                _clear_ph(sp); _lvl(sp, 'algn="r"><a:defRPr sz="1100"><a:solidFill><a:schemeClr val="tx2"/></a:solidFill></a:defRPr>')
            elif part is not keep[0] and "TITLE" in t:
                op = part is keep[2]
                sp.left, sp.top, sp.width, sp.height = Inches(3.45 if op else .6), Inches(.68), Inches(9.28 if op else 12.13), Inches(.62)
                _clear_ph(sp, "ctr")
                if part is keep[3]: _lvl(sp, 'algn="l"><a:defRPr sz="2600" b="1"><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:defRPr>')
            elif part is m and "BODY" in t:
                sp.left, sp.top, sp.width, sp.height = Inches(.6), Inches(1.5), Inches(12.13), Inches(5.3)
    ts = m._element.find(qn("p:txStyles")).find(qn("p:titleStyle")).find(qn("a:lvl1pPr")); ts.set("algn", "l")
    d = ts.find(qn("a:defRPr")); d.set("sz", "2600"); d.set("b", "1")
    ph = {str(p.placeholder_format.type).split(" ")[0]: p for p in keep[0].placeholders}
    t0, s0 = ph["CENTER_TITLE"], ph["SUBTITLE"]
    t0.left, t0.top, t0.width, t0.height = Inches(.8), Inches(1.75), Inches(6.6), Inches(1.5); _clear_ph(t0, "b")
    _lvl(t0, 'algn="l"><a:defRPr sz="4400" b="1"><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill></a:defRPr>')
    s0.left, s0.top, s0.width, s0.height = Inches(.8), Inches(3.45), Inches(6.4), Inches(1.0); _clear_ph(s0)
    _lvl(s0, 'marL="0" indent="0" algn="l"><a:buNone/><a:defRPr sz="1900"><a:solidFill><a:schemeClr val="accent5"/></a:solidFill></a:defRPr>')
    return prs, keep

class Sl:
    def __init__(s, prs, layout, title, notes, num=True):
        s.s = prs.slides.add_slide(layout); s.s.shapes.title.text_frame.text = title
        s.s.notes_slide.notes_text_frame.text = notes
        if num:
            for p in layout.placeholders:
                if "SLIDE_NUMBER" in str(p.placeholder_format.type):
                    s.s.shapes._spTree.append(etree.fromstring(
                        f'<p:sp xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="{A}"><p:nvSpPr><p:cNvPr id="90" name="Slide number"/>'
                        f'<p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldNum" sz="quarter" idx="{p.placeholder_format.idx}"/></p:nvPr></p:nvSpPr>'
                        f'<p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:fld id="{{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}}" type="slidenum"><a:rPr lang="en-US"/>'
                        f'<a:t>{len(prs.slides)}</a:t></a:fld></a:p></p:txBody></p:sp>'))
    def name(s, sh, n):
        if n: sh.name = n
        return sh
    def shadow(s, sh, blur=22, dist=3, alpha=11):
        sh._element.spPr.append(etree.fromstring(f'<a:effectLst xmlns:a="{A}"><a:outerShdw blurRad="{blur * 12700}" dist="{dist * 12700}" dir="5400000" algn="t" rotWithShape="0"><a:srgbClr val="1C2B33"><a:alpha val="{alpha}000"/></a:srgbClr></a:outerShdw></a:effectLst>'))
        return sh
    def shape(s, kind, x, y, w, h, fill=None, line=None, lw=1, dash=None, name=None, r=None):
        sh = s.s.shapes.add_shape(kind, Inches(x), Inches(y), Inches(w), Inches(h))
        st = sh._element.find(qn("p:style"))
        if st is not None: sh._element.remove(st)
        if fill is None: sh.fill.background()
        else: sh.fill.solid(); setc(sh.fill.fore_color, fill)
        if line is None: sh.line.fill.background()
        else:
            setc(sh.line.color, line); sh.line.width = Pt(lw)
            if dash: sh.line.dash_style = dash
        if r is not None: sh.adjustments[0] = min(.5, r / min(w, h))
        return s.name(sh, name)
    def pill(s, x, y, w, h, fill, name="pill", r=.18, lift=False):
        sh = s.shape(SH.ROUNDED_RECTANGLE, x, y, w, h, fill, name=name, r=r); return s.shadow(sh) if lift else sh
    def text(s, x, y, w, h, paras, size=16, color=INK, bold=False, align="l", anchor="t", name=None, sp=0, line=None, sh=None):
        """paras: str | list of (str | list of (text, dict))"""
        if sh is None: sh = s.s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = sh.text_frame; tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.vertical_anchor = dict(t=AN.TOP, m=AN.MIDDLE, b=AN.BOTTOM)[anchor]
        if isinstance(paras, str): paras = [paras]
        for i, p in enumerate(paras):
            P = tf.paragraphs[0] if i == 0 else tf.add_paragraph(); P.alignment = dict(l=AL.LEFT, c=AL.CENTER, r=AL.RIGHT)[align]
            if i and sp: P.space_before = Pt(sp)
            if line: P.line_spacing = line
            for r in ([(p, {})] if isinstance(p, str) else p):
                t, o = r if isinstance(r, tuple) else (r, {}); R = P.add_run(); R.text = t
                R.font.size = Pt(o.get("size", size)); R.font.bold = o.get("bold", bold); setc(R.font.color, o.get("color", color))
                if o.get("italic"): R.font.italic = True
        return s.name(sh, name)
    def head(s, x, y, w, t, size=13, color=TEAL, name=None):
        """small section label: grouping by type instead of a frame"""
        return s.text(x, y, w, .28, t.upper(), size, color, True, name=name or f"label {t}")
    def tshape(s, kind, x, y, w, h, paras, fill, size=14, color=INK, bold=False, line=None, lw=1, dash=None, r=None, name=None, align="c", anchor="m"):
        sh = s.shape(kind, x, y, w, h, fill, line, lw, dash, name, r); return s.text(x, y, w, h, paras, size, color, bold, align, anchor, name, sh=sh)
    def node(s, cx, cy, d, fill, label=None, size=13, below=True, color=INK, line=None, dash=None, lw=1.5, lw_txt=1.6, name=None, bold=True, dy=.04):
        s.shape(SH.OVAL, cx - d / 2, cy - d / 2, d, d, fill, line, lw, dash, name or f"node {label}")
        if label: s.text(cx - lw_txt / 2, cy + (d / 2 + dy if below else -d / 2 - .27), lw_txt, .25, label, size, color, bold, "c", name=f"label {label}")
    def line(s, x1, y1, x2, y2, color=GREY, w=1.5, arrow=True, dash=None, name="edge", size="med"):
        c = s.s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
        st = c._element.find(qn("p:style"))
        if st is not None: c._element.remove(st)
        setc(c.line.color, color); c.line.width = Pt(w)
        if dash: c.line.dash_style = dash
        if arrow:
            ln = c._element.spPr.find(qn("a:ln")); t = etree.SubElement(ln, qn("a:tailEnd")); t.set("type", "triangle"); t.set("w", size); t.set("len", size)
        return s.name(c, name)
    def rule(s, x1, y1, x2, y2, name="divider"): return s.line(x1, y1, x2, y2, LINE, 1, False, name=name)
    def edge(s, a, b, ra, rb, off=0, gap=.05, **k):
        (x1, y1), (x2, y2) = a, b; L = math.hypot(x2 - x1, y2 - y1); ux, uy = (x2 - x1) / L, (y2 - y1) / L; ox, oy = -uy * off, ux * off
        return s.line(x1 + ux * (ra + gap) + ox, y1 + uy * (ra + gap) + oy, x2 - ux * (rb + gap) + ox, y2 - uy * (rb + gap) + oy, **k)
    def pic(s, path, x, y, w=None, h=None, alt="", name=None, lift=False):
        p = s.s.shapes.add_picture(path, Inches(x), Inches(y), Inches(w) if w else None, Inches(h) if h else None)
        p._element.nvPicPr.cNvPr.set("descr", alt)
        if lift: p._element.spPr.append(etree.fromstring(f'<a:effectLst xmlns:a="{A}"><a:outerShdw blurRad="{22 * 12700}" dist="{3 * 12700}" dir="5400000" algn="t" rotWithShape="0"><a:srgbClr val="1C2B33"><a:alpha val="14000"/></a:srgbClr></a:outerShdw></a:effectLst>'))
        return s.name(p, name or alt[:30])
    def chart(s, kind, x, y, w, h, data, name, alt, size=12):
        g = s.s.shapes.add_chart(kind, Inches(x), Inches(y), Inches(w), Inches(h), data); g.name = name
        g._element.nvGraphicFramePr.cNvPr.set("descr", alt); c = g.chart; c.has_legend = False; c.has_title = False
        c.font.size = Pt(size); c.font.color.theme_color = MUTE
        rp = c._chartSpace.find(qn("c:txPr")).find(".//" + qn("a:defRPr")); etree.SubElement(rp, qn("a:latin")).set("typeface", "+mn-lt")
        return c

def quiet(ax, grid=False, line=True, labels=True):
    ax.has_major_gridlines = grid
    if grid: setc(ax.major_gridlines.format.line.color, LINE); ax.major_gridlines.format.line.width = Pt(.6)
    ax.major_tick_mark = TM.NONE; ax.minor_tick_mark = TM.NONE
    if line: setc(ax.format.line.color, LINE)
    else: ax.format.line.fill.background()
    if not labels: ax.tick_label_position = TL.NONE

def inner(chart, x, y, w, h):
    """fix the inner plot area (fractions of the chart frame) so overlays can be placed exactly"""
    pa = chart._chartSpace.find(".//" + qn("c:plotArea")); l = pa.find(qn("c:layout"))
    if l is None: l = etree.Element(qn("c:layout")); pa.insert(0, l)
    for c in list(l): l.remove(c)
    ml = etree.SubElement(l, qn("c:manualLayout"))
    for t, v in (("layoutTarget", "inner"), ("xMode", "edge"), ("yMode", "edge"), ("x", x), ("y", y), ("w", w), ("h", h)): etree.SubElement(ml, qn("c:" + t)).set("val", str(v))

def bars(c, colors, labels=True, fmt="0.0", size=14, bold=False):
    for q, col in zip(c.plots[0].series, colors):
        q.format.fill.solid(); q.format.fill.fore_color.theme_color = col
        if labels:
            l = q.data_labels; l.show_value = True; l.number_format = fmt; l.number_format_is_linked = False
            l.position = LP.OUTSIDE_END; l.font.size = Pt(size); l.font.bold = bold; l.font.color.theme_color = INK
