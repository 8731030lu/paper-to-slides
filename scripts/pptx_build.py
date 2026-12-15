#!/usr/bin/env python3
"""Build an editable academic PPTX deck from a deck plan, against a template.

Keeps the template's masters, layouts, theme colors and footers untouched;
only slide-level content is written. Content is laid out with font-metric
checks (PIL) so long titles/bullets auto-shrink within template bounds.

Usage:
  python pptx_build.py --template T.pptx --plan work/plan.json \
      --work work/ --deck work/deck.pptx [--deploy /app/output/]

Required plan fields: case_id, slide_limit, pages[].
page: purpose, title, claim, points[{text, level}], figures[{ref, paper_page,
      caption_verbatim, display, role}], notes[], sources[],
      layout{name, edit_existing_slide, placeholders[{idx, role, font_size}]}.

Writes work/build_report.json and appends work/CHANGE_LOG.md.
Exit codes: 0 ok (warnings allowed), 2 blocking (slide count over limit,
missing layout, plan unreadable).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import text_metrics as tm  # noqa: E402

try:
    from pptx import Presentation
    from pptx.util import Inches, Pt, Emu
    from pptx.dml.color import RGBColor
    from pptx.enum.text import PP_ALIGN
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.oxml.ns import qn
except ImportError:
    sys.stderr.write("python-pptx missing; run: pip install python-pptx\n")
    sys.exit(3)

HAS_PIL = tm.HAS_PIL

MIN_TITLE = 22.0
MIN_BODY = 14.0
MIN_CAPTION = 9.0
DEFAULT_TITLE = 30.0
DEFAULT_BODY = 16.0
TITLE_PURPOSES = {"title": 36.0, "section": 34.0, "thanks": 32.0}


def set_run_font(run, latin, ea, size=None, bold=None, color=None, italic=None):
    f = run.font
    if latin:
        f.name = latin
    if ea:
        rPr = run._r.get_or_add_rPr()
        ea_el = rPr.find(qn("a:ea"))
        if ea_el is None:
            ea_el = rPr.makeelement(qn("a:ea"), {})
            rPr.append(ea_el)
        ea_el.set("typeface", ea)
    if size is not None:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if italic is not None:
        f.italic = italic
    if color is not None:
        f.color.rgb = RGBColor.from_string(color.lstrip("#"))


def add_bullet(p, level=0):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(228600 * (level + 1)))
    pPr.set("indent", str(-228600))
    buClr = pPr.find(qn("a:buClr"))
    if buClr is None:
        buClr = pPr.makeelement(qn("a:buClr"), {})
        pPr.append(buClr)
    buFont = pPr.find(qn("a:buFont"))
    if buFont is None:
        buFont = pPr.makeelement(qn("a:buFont"), {})
        pPr.append(buFont)
    buFont.set("typeface", "Arial")
    buChar = pPr.find(qn("a:buChar"))
    if buChar is None:
        buChar = pPr.makeelement(qn("a:buChar"), {})
        pPr.append(buChar)
    buChar.set("char", "•" if level == 0 else "–")


def ph_font_size(ph):
    try:
        for p in ph.text_frame.paragraphs:
            for r in p.runs:
                if r.font.size:
                    return r.font.size.pt
    except Exception:
        pass
    return None


def ph_font_name(ph):
    try:
        for p in ph.text_frame.paragraphs:
            for r in p.runs:
                if r.font.name:
                    return r.font.name
    except Exception:
        pass
    return None


def get_theme_fonts(plan):
    meta = plan.get("meta") or {}
    tf = meta.get("theme_fonts") or {}
    maj = tf.get("major") or {}
    minr = tf.get("minor") or {}
    return (maj.get("latin") or "Calibri", maj.get("ea") or "Microsoft YaHei",
            minr.get("latin") or "Calibri", minr.get("ea") or "Microsoft YaHei")


def find_layout(masters, spec):
    name = (spec or {}).get("name")
    idx = (spec or {}).get("index")
    cands = []
    for master in masters:
        for li, layout in enumerate(master.slide_layouts):
            cands.append((layout, master, li))
    if idx is not None:
        try:
            return cands[int(idx)][0]
        except (IndexError, ValueError):
            pass
    if name:
        for layout, _m, _i in cands:
            if name.lower() in layout.name.lower() or layout.name.lower() in name.lower():
                return layout
    return None


def pick_layout_for_purpose(masters, purpose):
    want = {"title": ["title slide", "title"],
            "section": ["section header", "section"],
            "thanks": ["closing", "thank", "end"],
            "outline": ["title and content", "content", "section"],
            "context": ["title and content", "content", "section"],
            "question": ["title and content", "content", "section"],
            "method": ["title and content", "content", "two content"],
            "result": ["title and content", "content", "two content", "picture"],
            "discussion": ["title and content", "content"],
            "limitation": ["title and content", "content"],
            "takeaway": ["title and content", "content", "closing"]}.get(purpose, ["title and content", "content"])
    for key in want:
        for master in masters:
            for layout in master.slide_layouts:
                if key in layout.name.lower():
                    return layout
    for master in masters:
        for layout in master.slide_layouts:
            if layout.placeholders:
                return layout
    return masters[0].slide_layouts[0]


def find_ph(slide, ptype):
    for ph in slide.placeholders:
        if ph.placeholder_format.type == ptype:
            return ph
    return None


def find_ph_by_idx(slide, idx):
    for ph in slide.placeholders:
        if str(ph.placeholder_format.idx) == str(idx):
            return ph
    return None


def set_tf(tf, size, latin, ea, color=None):
    tf.word_wrap = True
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    for p in tf.paragraphs:
        for r in p.runs:
            set_run_font(r, latin, ea, size=size, color=color)


def set_shape_geometry(shape, w_in=None, h_in=None):
    """Write width/height to spPr xfrm ext (python-pptx setters can reset the
    other dimension on placeholders). Missing dimensions are read back from
    the shape with a sane fallback so ext always carries both attributes."""
    if w_in is None:
        try:
            w_in = shape.width / 914400.0
        except Exception:
            w_in = 4.0
    if h_in is None:
        try:
            h_in = shape.height / 914400.0
        except Exception:
            h_in = 3.0
    spPr = shape._element.find(qn("p:spPr"))
    if spPr is None:
        return
    xfrm = spPr.find(qn("a:xfrm"))
    if xfrm is None:
        xfrm = spPr.makeelement(qn("a:xfrm"), {})
        spPr.append(xfrm)
    ext = xfrm.find(qn("a:ext"))
    if ext is None:
        ext = xfrm.makeelement(qn("a:ext"), {})
        xfrm.append(ext)
    ext.set("cx", str(int(Inches(w_in))))
    ext.set("cy", str(int(Inches(h_in))))


def fit_title(text, latin, ea, size, w_in, h_in):
    size = max(MIN_TITLE, min(size, 44.0))
    font = ea if tm.has_cjk(text) else latin
    while size > MIN_TITLE:
        res = tm.fit_check(text, font, size, w_in, h_in)
        if res["fits"]:
            return size, res
        size -= 2
    res = tm.fit_check(text, font, size, w_in, h_in)
    return size, res


def fit_body(points, latin, ea, size, w_in, h_in):
    size = max(MIN_BODY, min(size, 24.0))
    while True:
        total_h = 0.0
        ok = True
        for pt in points:
            font = ea if tm.has_cjk(pt["text"]) else latin
            res = tm.fit_check(pt["text"], font, size, w_in - 0.25, h_in,
                               indent_first_in=0.0, indent_in=0.25,
                               para_spacing_pt=6, n_paras=1)
            total_h += res["needed_h"] + 6 / 72.0
            if total_h > h_in + 0.001:
                ok = False
                break
        if ok or size <= MIN_BODY:
            return size, total_h, ok
        size -= 1


def image_native_size(path):
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.width, im.height
    except Exception:
        return 960, 720


def fit_box(img_w, img_h, box_w, box_h):
    scale = min(box_w / img_w, box_h / img_h)
    return img_w * scale, img_h * scale


class Builder:
    def __init__(self, template, plan, work, deck_path, deploy=None):
        self.prs = Presentation(str(template)) if template else None
        self.plan = plan
        self.work = Path(work)
        self.deck_path = Path(deck_path)
        self.deploy = Path(deploy) if deploy else None
        self.report = {"pages": [], "warnings": [], "changes": []}
        self.change_log = []
        self.maj_l, self.maj_ea, self.min_l, self.min_ea = get_theme_fonts(plan)
        self.figures_index = self.load_figures()
        if self.prs is None:
            self.prs = Presentation()
            self.prs.slide_width = Inches(13.333)
            self.prs.slide_height = Inches(7.5)
        self.W = self.prs.slide_width / 914400.0
        self.H = self.prs.slide_height / 914400.0
        self.slide_limit = int(plan.get("slide_limit") or 0)
        self.footer_text = ((plan.get("meta") or {}).get("footer") or "").strip()
        if not self.footer_text:
            self.footer_text = f"{plan.get('case_id', '')} · paper to slides"

    def load_figures(self):
        self.figures_base = self.work
        fig_json = None
        for cand in (self.work / "figures.json", self.work / "paper" / "figures.json"):
            if cand.exists():
                fig_json = cand
                break
        if fig_json is None:
            return {}
        self.figures_base = fig_json.parent
        try:
            recs = json.loads(fig_json.read_text(encoding="utf-8"))
        except Exception:
            return {}
        index = {}
        for r in recs:
            key = (r.get("ref") or "", int(r.get("page") or 0))
            index[key] = r
        return index

    def resolve_figure(self, f):
        ref = (f.get("ref") or "").strip()
        page = int(f.get("paper_page") or 0)
        rec = self.figures_index.get((ref, page)) or self.figures_index.get((ref, 0))
        if not rec:
            for (r2, p2), rec2 in self.figures_index.items():
                if r2 == ref:
                    rec = rec2
                    break
        if not rec:
            return None, "no record in figures.json"
        if rec.get("display") == "omit" or not rec.get("file"):
            return None, rec.get("reason") or "no image extracted"
        path = self.figures_base / rec["file"]
        if not path.exists():
            return None, f"file missing: {rec['file']}"
        return path, rec

    def fill_title(self, slide, text, ph, page):
        size0 = ph_font_size(ph) or TITLE_PURPOSES.get(page.get("purpose"), DEFAULT_TITLE)
        try:
            w_in = (ph.width / 914400.0) - 0.12
        except Exception:
            w_in = 8.0
        try:
            h_in = (ph.height / 914400.0) - 0.04
        except Exception:
            h_in = 1.0
        size, res = fit_title(text or "", self.maj_l, self.maj_ea, size0, w_in, h_in)
        tf = ph.text_frame
        tf.clear()
        p = tf.paragraphs[0]
        p.text = text or ""
        set_run_font(p.runs[0] if p.runs else p.add_run(), self.maj_l, self.maj_ea, size=size)
        if not res["fits"]:
            self.report["warnings"].append(f"title overflow remains: {text[:60]}...")
        self.report["pages"][-1]["title_size"] = size
        return ph

    def fill_body(self, slide, points, ph, page):
        size0 = ph_font_size(ph) or DEFAULT_BODY
        pts = [p for p in points if (p.get("text") or "").strip()]
        if not pts:
            return
        try:
            w_in = (ph.width / 914400.0) - 0.12
        except Exception:
            w_in = 4.5
        try:
            h_in = (ph.height / 914400.0) - 0.04
        except Exception:
            h_in = 5.0
        size, total_h, ok = fit_body(pts, self.min_l, self.min_ea, size0, w_in, h_in)
        dropped = []
        while not ok and len(pts) > 1:
            dropped.append(pts.pop())
            size, total_h, ok = fit_body(pts, self.min_l, self.min_ea, size0, w_in, h_in)
        tf = ph.text_frame
        tf.clear()
        for i, pt in enumerate(pts):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.text = pt["text"]
            p.level = int(pt.get("level") or 0)
            add_bullet(p, p.level)
            for r in p.runs:
                set_run_font(r, self.min_l, self.min_ea, size=size)
            p.space_after = Pt(6)
        if dropped:
            names = [d.get("text", "")[:50] for d in dropped]
            self.report["warnings"].append(f"dropped {len(dropped)} bullet(s) to fit: {names}")
            self.change_log.append(f"page '{page.get('title','')[:40]}': dropped bullet(s): {names}")
        self.report["pages"][-1]["body_size"] = size
        self.report["pages"][-1]["body_points"] = len(pts)
        return ph

    def place_figures(self, slide, figures, page, title_ph, body_ph):
        items = []
        for f in figures:
            path, reason = self.resolve_figure(f)
            items.append({"spec": f, "path": path, "reason": reason})
        has_imgs = [it for it in items if it["path"]]
        n = len(items)
        if n == 0:
            return
        left = 0.5
        right = self.W - 0.5
        top = ((title_ph.top + title_ph.height) / 914400.0 + 0.15) if title_ph is not None else 1.2
        bottom = self.H - 0.45
        content_w = right - left
        area = (left + content_w * 0.42, top, right, bottom)
        cols = max(1, n)
        col_w = (area[2] - area[0]) / cols
        for i, it in enumerate(items):
            x0 = area[0] + i * col_w + 0.05
            box_w = col_w - 0.10
            caption = self.figure_caption(it["spec"], page)
            cap_font = self.min_ea if tm.has_cjk(caption) else self.min_l
            cap_res = tm.fit_check(caption, cap_font, MIN_CAPTION, box_w, 0.6)
            cap_h = min(0.55, max(0.24, cap_res["needed_h"] + 0.06))
            box_h = area[3] - area[1] - cap_h - 0.05
            if it["path"]:
                img_w, img_h = image_native_size(str(it["path"]))
                w, h = fit_box(img_w, img_h, box_w, box_h)
                pic = slide.shapes.add_picture(str(it["path"]), Inches(x0), Inches(area[1]),
                                               Inches(w), Inches(h))
                cap_y = area[1] + h + 0.05
                self.report["pages"][-1].setdefault("figures", []).append(
                    {"ref": it["spec"].get("ref"), "file": str(it["path"]), "ok": True})
            else:
                box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x0), Inches(area[1]),
                                             Inches(box_w), Inches(min(box_h, 2.2)))
                box.fill.solid()
                box.fill.fore_color.rgb = RGBColor(0xF2, 0xF2, 0xF2)
                box.line.color.rgb = RGBColor(0x99, 0x99, 0x99)
                tf = box.text_frame
                tf.word_wrap = True
                tf.text = f"{it['spec'].get('ref')} unavailable: {it['reason']}"
                cap_y = area[1] + min(box_h, 2.2) + 0.05
                self.report["pages"][-1].setdefault("figures", []).append(
                    {"ref": it["spec"].get("ref"), "ok": False, "reason": it["reason"]})
                self.report["warnings"].append(
                    f"figure {it['spec'].get('ref')} not shown: {it['reason']}")
            cap = slide.shapes.add_textbox(Inches(x0), Inches(cap_y), Inches(box_w), Inches(cap_h))
            ctf = cap.text_frame
            ctf.word_wrap = True
            ctf.text = caption
            set_tf(ctf, MIN_CAPTION, self.min_l, self.min_ea, color="595959")
            for p in ctf.paragraphs:
                for r in p.runs:
                    r.font.italic = True

    def figure_caption(self, spec, page):
        ref = spec.get("ref") or ""
        pnum = spec.get("paper_page") or ""
        short = (spec.get("caption_verbatim") or "").strip()[:140]
        role = spec.get("role") or ""
        tag = ""
        if role in ("schematic", "unknown") and "schematic" not in short.lower():
            tag = " [schematic]" if role == "schematic" else ""
        return f"{ref} (paper p.{pnum}){tag}: {short}"

    def reorder_to_plan(self):
        """Match deck slide order to plan order; untouched template slides are
        kept at the end so nothing silently disappears."""
        try:
            sldIdLst = self.prs.slides._sldIdLst
            el2id = {}
            for sldId in list(sldIdLst):
                rId = sldId.get(qn("r:id"))
                part = self.prs.part.related_part(rId)
                el2id[part.slide._element] = sldId
            planned = {id(s._element) for s in self.order}
            leftovers = [el2id[el] for el in el2id if id(el) not in planned]
            for sldId in list(sldIdLst):
                sldIdLst.remove(sldId)
            for slide in self.order:
                sldIdLst.append(el2id[slide._element])
            for sldId in leftovers:
                sldIdLst.append(sldId)
        except Exception as e:
            self.report["warnings"].append(f"slide reorder failed: {e}")
            self.change_log.append(f"slide reorder failed: {e}")

    def add_notes(self, slide, page):
        notes = page.get("notes") or []
        if not notes:
            return
        try:
            slide.notes_slide.notes_text_frame.text = "\n".join(notes)
        except Exception as e:
            self.report["warnings"].append(f"notes failed: {e}")

    def fill_footer(self, slide, page):
        text = self.footer_text or (page.get("layout") or {}).get("footer") or ""
        if not text:
            return
        try:
            ph = find_ph(slide, 13)  # FOOTER
            if ph is not None:
                ph.text_frame.text = text
        except Exception:
            pass

    def fill_page(self, page, index):
        self.report["pages"].append({"index": index, "title": (page.get("title") or "")[:60]})
        masters = list(self.prs.slide_masters)
        layout_spec = page.get("layout") or {}
        layout = find_layout(masters, layout_spec) or pick_layout_for_purpose(masters, page.get("purpose"))
        self.report["pages"][-1]["layout"] = layout.name
        edit_idx = layout_spec.get("edit_existing_slide")
        if isinstance(edit_idx, int) and 0 <= edit_idx - 1 < len(self.prs.slides):
            slide = list(self.prs.slides)[edit_idx - 1]
            if layout_spec.get("clear_existing"):
                for sp in list(slide.shapes):
                    if not sp.is_placeholder:
                        sp._element.getparent().remove(sp._element)
        else:
            slide = self.prs.slides.add_slide(layout)
        # placeholders by explicit mapping or auto
        mapping = layout_spec.get("placeholders") or []
        by_role = {}
        for m in mapping:
            ph = find_ph_by_idx(slide, m.get("idx"))
            if ph is not None:
                by_role[m.get("role")] = ph
        title_ph = by_role.get("title") or self.find_type(slide, {"title", "centered-title", "subtitle"})
        body_ph = by_role.get("body") or self.find_type(slide, {"body"})
        pic_ph = by_role.get("figure1") or self.find_type(slide, {"picture"})
        sub_ph = by_role.get("subtitle")
        title_text = page.get("title") or page.get("claim") or page.get("purpose", "")
        if title_ph is not None and title_text:
            self.fill_title(slide, title_text, title_ph, page)
        if sub_ph is not None and page.get("subtitle"):
            tf = sub_ph.text_frame
            tf.clear()
            p = tf.paragraphs[0]
            p.text = page["subtitle"]
            for r in p.runs:
                set_run_font(r, self.maj_l, self.maj_ea, size=min(ph_font_size(sub_ph) or 18, 18))
        points = page.get("points") or []
        figures = page.get("figures") or []
        # repair degenerate placeholder geometry (some templates give 0-sized body ph)
        if body_ph is not None:
            try:
                degenerate = body_ph.height < Inches(0.5) or body_ph.width < Inches(0.5)
            except Exception:
                degenerate = True
            if degenerate:
                body_ph.left = Inches(0.5)
                body_ph.top = Inches(1.6)
                set_shape_geometry(body_ph, (self.W - 1.0) * (0.42 if figures else 1.0), 5.2)
                self.change_log.append(
                    f"page '{page.get('title', '')[:40]}': repaired 0-sized body placeholder geometry")
        # shrink the bullets column BEFORE filling text when figures will share the slide
        if figures and body_ph is not None:
            new_w = (self.W - 1.0) * 0.40 - 0.05
            if new_w > 0.5:
                set_shape_geometry(body_ph, new_w, None)
        if body_ph is not None and points:
            self.fill_body(slide, points, body_ph, page)
        elif points:
            # no body placeholder: draw a textbox in the content area
            width = (self.W - 1.0) * (0.42 if figures else 1.0) - 0.1
            tbox = slide.shapes.add_textbox(Inches(0.6), Inches(1.5), Inches(width), Inches(self.H - 2.2))
            self.fill_body(slide, points, tbox, page)
            self.change_log.append(f"page '{title_text[:40]}': no body placeholder; added textbox")
        if pic_ph is not None and figures:
            self.place_figures_picph(slide, figures, page, pic_ph)
        else:
            self.place_figures(slide, figures, page, title_ph, body_ph)
        self.add_notes(slide, page)
        self.fill_footer(slide, page)
        return slide

    def find_type(self, slide, types):
        from pptx.enum.shapes import PP_PLACEHOLDER
        type_map = {
            "title": PP_PLACEHOLDER.TITLE, "centered-title": PP_PLACEHOLDER.CENTER_TITLE,
            "subtitle": PP_PLACEHOLDER.SUBTITLE, "body": PP_PLACEHOLDER.BODY,
            "picture": PP_PLACEHOLDER.PICTURE, "footer": PP_PLACEHOLDER.FOOTER,
        }
        for t in types:
            try:
                ph = find_ph(slide, type_map[t])
                if ph is not None:
                    return ph
            except KeyError:
                continue
        # fallback: placeholder whose XML type attribute is missing
        # (idx 0 -> title, idx 1 -> body) - some templates omit type on layouts
        want_idx = {0 if "title" in types or "centered-title" in types else None,
                    1 if "body" in types else None} - {None}
        cands = []
        for ph in slide.placeholders:
            try:
                if ph.placeholder_format.idx not in want_idx:
                    continue
            except Exception:
                continue
            nv = ph._element.find(qn("p:nvSpPr"))
            typed = False
            if nv is not None:
                npr = nv.find(qn("p:nvPr"))
                if npr is not None:
                    phe = npr.find(qn("p:ph"))
                    typed = phe is not None and phe.get("type") is not None
            if not typed:
                cands.append(ph)
        if cands:
            return max(cands, key=lambda ph: ph.height)
        return None

    def place_figures_picph(self, slide, figures, page, pic_ph):
        # use picture placeholders when the layout provides them
        items = []
        for f in figures:
            path, reason = self.resolve_figure(f)
            items.append({"spec": f, "path": path, "reason": reason})
        for it in items:
            if it["path"]:
                img_w, img_h = image_native_size(str(it["path"]))
                w, h = fit_box(img_w, img_h, pic_ph.width / 914400.0, pic_ph.height / 914400.0)
                try:
                    pic = pic_ph.insert_picture(str(it["path"]))
                    pic.width = Inches(w)
                    pic.height = Inches(h)
                    self.report["pages"][-1].setdefault("figures", []).append(
                        {"ref": it["spec"].get("ref"), "file": str(it["path"]), "ok": True})
                except Exception as e:
                    self.report["warnings"].append(f"picture placeholder insert failed: {e}")
            else:
                self.report["warnings"].append(
                    f"figure {it['spec'].get('ref')} not shown: {it['reason']}")

    def build(self):
        pages = self.plan.get("pages") or []
        if self.slide_limit and len(pages) > self.slide_limit:
            sys.stderr.write(
                f"BLOCKING: plan has {len(pages)} pages > slide_limit {self.slide_limit}; trim plan\n")
            return 2
        self.order = []
        for i, page in enumerate(pages, 1):
            try:
                slide = self.fill_page(page, i)
                if slide is not None:
                    self.order.append(slide)
            except Exception as e:
                self.report["warnings"].append(f"page {i} failed: {e}")
                self.change_log.append(f"page {i} build error: {e}")
        self.reorder_to_plan()
        self.deck_path.parent.mkdir(parents=True, exist_ok=True)
        self.prs.save(str(self.deck_path))
        if self.deploy:
            self.deploy.mkdir(parents=True, exist_ok=True)
            self.prs.save(str(self.deploy / self.deck_path.name))
        self.report["deck"] = str(self.deck_path)
        self.report["slide_count"] = len(self.prs.slides)
        self.report["warnings_count"] = len(self.report["warnings"])
        (self.work / "build_report.json").write_text(
            json.dumps(self.report, ensure_ascii=False, indent=1), encoding="utf-8")
        log_path = self.work / "CHANGE_LOG.md"
        old = log_path.read_text(encoding="utf-8") if log_path.exists() else ""
        entry = "\n".join(f"- {c}" for c in self.change_log)
        if entry:
            log_path.write_text(old + ("" if old.endswith("\n") else "\n") + entry + "\n",
                                encoding="utf-8")
        if self.report["warnings"]:
            print("warnings:", *self.report["warnings"], sep="\n  - ")
        print(f"built {self.report['slide_count']} slides -> {self.deck_path}")
        return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--template", default=None, help="PPTX template; omit for built-in default")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--deck", required=True)
    ap.add_argument("--deploy", default=None)
    args = ap.parse_args()
    try:
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    except Exception as e:
        sys.stderr.write(f"cannot read plan: {e}\n")
        return 3
    template = args.template if args.template and Path(args.template).exists() else None
    if args.template and template is None:
        print(f"template missing at {args.template}; using built-in default (recorded as change)")
    b = Builder(template, plan, args.work, args.deck, args.deploy)
    if args.template and template is None:
        b.change_log.append(f"template missing ({args.template}); built deck with built-in default layouts")
    return b.build()


if __name__ == "__main__":
    sys.exit(main())
