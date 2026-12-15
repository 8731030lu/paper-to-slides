#!/usr/bin/env python3
"""Inventory a PPTX template: slide size, masters, layouts, placeholders,
theme colors/fonts, and existing slides. The model reads this JSON to plan
the layout mapping before pptx_build.py runs.

Usage:
  python pptx_inspect.py <template.pptx> -o work/template.json
"""
import argparse
import json
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}

PH_TYPE_NAMES = {
    "ctrTitle": "centered-title", "subTitle": "subtitle", "title": "title",
    "body": "body", "pic": "picture", "tbl": "table", "obj": "object",
    "ftr": "footer", "sldNum": "slide-number", "dt": "date",
}

EMU_IN = 914400.0


def emu(v):
    try:
        return round(float(v) / EMU_IN, 3)
    except (TypeError, ValueError):
        return None


def theme_info(path):
    try:
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n.startswith("ppt/theme/theme") and n.endswith(".xml")]
            if not names:
                return None
            root = ET.fromstring(z.read(names[0]))
            out = {}
            for el in root.iter(f"{{{NS['a']}}}clrScheme"):
                for child in el:
                    tag = child.tag.split("}")[1]
                    vals = [c.get("val") or c.get("lastClr") for c in child.iter()
                            if c.tag.endswith("}srgbClr") or c.tag.endswith("}sysClr")]
                    out[tag] = vals[0] if vals else None
            fonts = {}
            for el in root.iter(f"{{{NS['a']}}}fontScheme"):
                for child in el:
                    tag = child.tag.split("}")[1]
                    latin = child.find("a:latin", NS)
                    ea = child.find("a:ea", NS)
                    fonts[tag] = {
                        "latin": latin.get("typeface") if latin is not None else None,
                        "ea": ea.get("typeface") if ea is not None else None,
                    }
            out["_fonts"] = fonts
            return out
    except Exception as e:
        return {"error": str(e)}


def ph_info(sp):
    from pptx.oxml.ns import qn
    ph_el = None
    nv = sp.find(qn("p:nvSpPr"))
    if nv is not None:
        npr = nv.find(qn("p:nvPr"))
        if npr is not None:
            ph_el = npr.find(qn("p:ph"))
    t = ph_el.get("type") if ph_el is not None else None
    idx = ph_el.get("idx") if ph_el is not None else None
    x = y = w = h = None
    xfrm = sp.find(f"{qn('p:spPr')}/{qn('a:xfrm')}")
    if xfrm is not None:
        off = xfrm.find(f"{{{NS['a']}}}off")
        ext = xfrm.find(f"{{{NS['a']}}}ext")
        if off is not None:
            x, y = emu(off.get("x")), emu(off.get("y"))
        if ext is not None:
            w, h = emu(ext.get("cx")), emu(ext.get("cy"))
    return {
        "idx": idx,
        "type": PH_TYPE_NAMES.get(t, t or "none"),
        "name": ph_el.get("name") if ph_el is not None else None,
        "x": x, "y": y, "w": w, "h": h,
    }


def shape_text(sp):
    texts = []
    for t in sp.iter(f"{{{NS['a']}}}t"):
        if t.text:
            texts.append(t.text)
    return " ".join(texts)[:240]


def inspect(path, with_slides=True):
    prs = load(path)
    out = {
        "file": str(path),
        "slide_size": {"w_in": emu(prs.slide_width), "h_in": emu(prs.slide_height)},
        "masters": [],
        "theme": theme_info(path),
    }
    for mi, master in enumerate(prs.slide_masters):
        m = {"index": mi, "layouts": []}
        for li, layout in enumerate(master.slide_layouts):
            phs = []
            for ph in layout.placeholders:
                rec = ph_info(ph._element)
                if rec["idx"] is None:
                    try:
                        rec["idx"] = ph.placeholder_format.idx
                    except Exception:
                        pass
                rec["has_text"] = bool(ph.has_text_frame and ph.text_frame.text.strip())
                phs.append(rec)
            m["layouts"].append({"index": li, "name": layout.name,
                                 "placeholder_count": len(phs), "placeholders": phs})
        out["masters"].append(m)
    if with_slides:
        slides = []
        for si, slide in enumerate(prs.slides, 1):
            s = {"index": si, "layout": slide.slide_layout.name, "text": []}
            for sp in slide.shapes:
                txt = shape_text(sp._element)
                if txt:
                    s["text"].append(txt)
            slides.append(s)
        out["existing_slides"] = slides
    return out


def load(path):
    try:
        from pptx import Presentation
    except ImportError:
        raise SystemExit("python-pptx missing: pip install python-pptx")
    return Presentation(str(path))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("template")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--no-slides", action="store_true")
    args = ap.parse_args()
    data = inspect(Path(args.template), with_slides=not args.no_slides)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out} (layouts: {sum(len(m['layouts']) for m in data['masters'])})")


if __name__ == "__main__":
    main()
