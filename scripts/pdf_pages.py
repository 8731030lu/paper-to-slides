#!/usr/bin/env python3
"""Extract per-page text, word boxes, captions, and figure/table crops from a paper PDF.

Usage:
  python pdf_pages.py <paper.pdf> -o <outdir> [--dpi 144] [--lang auto]

Outputs under <outdir>:
  meta.json                PDF info, tool versions, warnings (extraction record)
  paper.txt                full text (pdftotext -layout, if available)
  pages/pageNNN.txt        per-page text
  pages/pageNNN.png        rendered page at --dpi
  bbox/pageNNN.bbox.json   word boxes (points, origin top-left, y down)
  captions.json            detected figure/table captions with page + position
  figures/fig{k}_p{page}.png   cropped figure/table images (best effort)
  figures.json             crop records with confidence + ink fraction

Fallbacks (recorded honestly in meta.json warnings):
  - no poppler pdftotext/pdftoppm  -> pypdf text if installable, no bbox/crops
  - no PIL                         -> no crops, figures.json entries with display=omit
  - encrypted / no text layer      -> warnings; caller should invoke OCR path
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

HAS_PIL = True
try:
    from PIL import Image
except Exception:
    HAS_PIL = False

CAPTION_RE = re.compile(
    r"^\s*(?P<kind>Fig(?:ure)?\.?|Table|Tab\.?|图|表)\s*(?P<num>\d+[A-Za-z]?(?:\.[A-Za-z])?)\s*[:：.\-–—]?\s*(?P<text>.*)$",
    re.IGNORECASE,
)
CAPTION_START_RE = re.compile(
    r"^\s*(?:Fig(?:ure)?\.?\s*\d|Table\s*\d|Tab\.?\s*\d|图\s*\d|表\s*\d)", re.IGNORECASE
)
NUM_ONLY_RE = re.compile(r"^[\d\s.,+\-−±%()]*$")


def run(cmd, **kw):
    kw.setdefault("encoding", "utf-8")
    kw.setdefault("errors", "replace")
    return subprocess.run(cmd, capture_output=True, text=True, **kw)


def tool_version(name):
    try:
        p = run([name, "-v"], timeout=30)
        out = (p.stdout or p.stderr).strip().splitlines()
        return out[0] if out else "present"
    except Exception:
        return None


def pdf_pages(outdir, pdf, dpi):
    """Run pdftotext per page + whole; return list of per-page text and page count."""
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "pages").mkdir(parents=True, exist_ok=True)
    whole = run(["pdftotext", "-layout", str(pdf), "-"])
    if whole.returncode != 0:
        return None, None
    (outdir / "paper.txt").write_text(whole.stdout, encoding="utf-8")
    pages = whole.stdout.split("\f")
    pages = [p for p in pages]  # keep even empty to preserve indexes
    if pages and pages[-1].strip() == "":
        pages = pages[:-1]
    n = len(pages)
    for i, text in enumerate(pages, 1):
        (outdir / "pages" / f"page{i:03d}.txt").write_text(text, encoding="utf-8")
    # renders
    if shutil.which("pdftoppm"):
        for i in range(1, n + 1):
            run(["pdftoppm", "-f", str(i), "-l", str(i), "-r", str(dpi), "-png",
                 "-singlefile", str(pdf), str(outdir / "pages" / f"page{i:03d}")], timeout=180)
    return pages, n


def read_bbox(outdir, pdf, n):
    """pdftotext -bbox once; return {page: {words, width, height}} or None."""
    if not shutil.which("pdftotext"):
        return None
    xml_path = outdir / "_bbox.xml"
    p = run(["pdftotext", "-bbox", str(pdf), str(xml_path)], timeout=300)
    if p.returncode != 0 or not xml_path.exists():
        return None
    try:
        import xml.etree.ElementTree as ET
        root = ET.parse(str(xml_path)).getroot()
        result = {}
        idx = 0
        for page_el in root.iter():
            if page_el.tag.rsplit("}", 1)[-1] != "page":
                continue
            idx += 1
            w = float(page_el.get("width", "0"))
            h = float(page_el.get("height", "0"))
            words = []
            for wd in page_el.iter():
                if wd.tag.rsplit("}", 1)[-1] != "word":
                    continue
                words.append({
                    "x0": float(wd.get("xMin")), "y0": float(wd.get("yMin")),
                    "x1": float(wd.get("xMax")), "y1": float(wd.get("yMax")),
                    "t": (wd.text or "").strip(),
                })
            result[idx] = {"words": words, "width": w, "height": h}
        return result
    except Exception as e:
        return {"error": str(e)}
    finally:
        try:
            xml_path.unlink()
        except OSError:
            pass


def group_rows(words, tol=3.0):
    rows = []
    for wd in sorted(words, key=lambda w: (w["y0"], w["x0"])):
        if rows and abs(wd["y0"] - rows[-1]["y0"]) <= tol and wd["x0"] >= rows[-1]["x1"] - 4:
            rows[-1]["words"].append(wd)
            rows[-1]["y0"] = min(rows[-1]["y0"], wd["y0"])
            rows[-1]["y1"] = max(rows[-1]["y1"], wd["y1"])
            rows[-1]["x1"] = max(rows[-1]["x1"], wd["x1"])
        else:
            rows.append({"y0": wd["y0"], "y1": wd["y1"], "x0": wd["x0"], "x1": wd["x1"],
                         "words": [wd]})
    for r in rows:
        r["text"] = " ".join(w["t"] for w in r["words"]).strip()
    return rows


def find_caption_row(c, rows):
    """Locate the row that begins the caption (prefix match on kind+number)."""
    num = str(c.get("number", ""))
    if not num:
        return None
    if c.get("kind") == "figure":
        prefixes = [f"figure {num}", f"fig {num}", f"fig. {num}", f"fig.{num}",
                    f"图 {num}", f"图{num}"]
    else:
        prefixes = [f"table {num}", f"tab. {num}", f"tab {num}", f"table{num}",
                    f"表 {num}", f"表{num}"]
    for r in rows:
        rt = re.sub(r"\s+", " ", r["text"]).strip().lower()
        for p in prefixes:
            if rt.startswith(p + ":") or rt.startswith(p + ".") or rt.startswith(p + " ") or rt == p:
                return r
    cap = re.sub(r"\s+", " ", c.get("caption", "")).strip().lower()[:28]
    if cap:
        for r in rows:
            rt = re.sub(r"\s+", " ", r["text"]).strip().lower()
            if cap in rt:
                return r
    return None


def walk_up(cap_row, rows, bx0, bx1):
    """Region top above the caption: walk through sparse figure labels;
    stop at a dense body-text row behind a real vertical gap."""
    band_w = bx1 - bx0
    above = [r for r in rows if r["y1"] <= cap_row["y0"] - 2]
    above.sort(key=lambda r: -r["y1"])
    region_top = cap_row["y0"] - 2
    for r in above:
        overlap = min(r["x1"], bx1) - max(r["x0"], bx0)
        if (r["x1"] - r["x0"]) > 0 and overlap < 0.3 * (r["x1"] - r["x0"]):
            continue
        gap = region_top - r["y1"]
        dense = (len(r["words"]) >= 8) or (
            len(r["words"]) >= 5 and (r["x1"] - r["x0"]) >= 0.75 * band_w)
        if gap > 12.0 and dense:
            break
        region_top = r["y0"] - 1
    return region_top


def walk_down(cap_row, rows, bx0, bx1, page_h, margin, first_gap=45.0, gap=12.0):
    """Region bottom below the caption: walk through rows with small gaps;
    first gap below the caption may be larger (caption-to-table spacing)."""
    below = [r for r in rows if r["y0"] >= cap_row["y1"] + 2]
    below.sort(key=lambda r: r["y0"])
    region_bottom = cap_row["y1"] + 2
    first = True
    for r in below:
        overlap = min(r["x1"], bx1) - max(r["x0"], bx0)
        if (r["x1"] - r["x0"]) > 0 and overlap < 0.3 * (r["x1"] - r["x0"]):
            continue
        if r["y0"] - region_bottom > (first_gap if first else gap):
            break
        region_bottom = r["y1"] + 1
        first = False
    return min(region_bottom, page_h - margin)


def ink_scan(page_img, band, y_start_pt, direction, stop_gap_pt, dpi, y_limit_pt):
    """Scan rows of pixels inside band starting at y_start_pt (top-down points),
    walking up (direction=-1) or down (+1). Returns the point-coordinate of the
    far edge of the contiguous ink block, i.e. where a white stripe of
    stop_gap_pt or more separates the block from the rest."""
    scale = dpi / 72.0
    x0 = max(0, int(band[0] * scale))
    x1 = min(page_img.width, int(band[1] * scale))
    gap_px = stop_gap_pt * scale
    ys = list(range(max(0, int(y_start_pt * scale)), min(page_img.height, int(y_limit_pt * scale))))
    if direction < 0:
        ys.reverse()
    px = page_img.convert("L").load()
    last_ink = None
    for y in ys:
        has_ink = any(px[x, y] < 200 for x in range(x0, x1, 2))
        if has_ink:
            last_ink = y
        elif last_ink is not None:
            dist = (y - last_ink) if direction > 0 else (last_ink - y)
            if dist > gap_px:
                return last_ink / scale
    if last_ink is not None:
        return last_ink / scale
    return y_start_pt if direction < 0 else y_limit_pt


def ink_blocks(page_img, band, y0_pt, y1_pt, dpi, merge_gap_pt=8.0):
    """Ink runs (top, bottom in points) within band; runs closer than
    merge_gap_pt are merged into one block."""
    scale = dpi / 72.0
    x0 = max(0, int(band[0] * scale))
    x1 = min(page_img.width, int(band[1] * scale))
    gap_px = merge_gap_pt * scale
    ys = range(max(0, int(y0_pt * scale)), min(page_img.height, int(y1_pt * scale)))
    px = page_img.convert("L").load()
    blocks = []
    cur = None
    for y in ys:
        has_ink = any(px[x, y] < 200 for x in range(x0, x1, 2))
        if has_ink:
            if cur is None:
                cur = [y, y]
            else:
                cur[1] = y
        elif cur is not None:
            if y - cur[1] > gap_px:
                blocks.append((cur[0] / scale, cur[1] / scale))
                cur = None
    if cur is not None:
        blocks.append((cur[0] / scale, cur[1] / scale))
    return blocks


def crop_figure(page_img, bbox, dpi):
    """Crop image to ink content of bbox (points), top-left origin. Returns (img, ink_frac, box_pt)."""
    scale = dpi / 72.0
    x0 = max(0, int(bbox[0] * scale))
    y0 = max(0, int(bbox[1] * scale))
    x1 = min(page_img.width, int(bbox[2] * scale))
    y1 = min(page_img.height, int(bbox[3] * scale))
    if x1 - x0 < 12 or y1 - y0 < 12:
        return None, 0.0, None
    crop = page_img.crop((x0, y0, x1, y1))
    gray = crop.convert("L")
    px = gray.load()
    w, h = crop.size
    xs, ys = [], []
    ink = 0
    for yy in range(0, h, 2):
        for xx in range(0, w, 2):
            if px[xx, yy] < 200:
                ink += 1
                xs.append(xx)
                ys.append(yy)
    total = max(1, ((h + 1) // 2) * ((w + 1) // 2))
    frac = ink / total
    if ink < 20:
        return None, frac, None
    pad = max(2, int(0.006 * max(w, h)))
    cx0 = max(0, min(xs) - pad)
    cy0 = max(0, min(ys) - pad)
    cx1 = min(w, max(xs) + pad)
    cy1 = min(h, max(ys) + pad)
    out = crop.crop((cx0, cy0, cx1, cy1))
    box_pt = (x0 / scale + cx0 / scale, y0 / scale + cy0 / scale,
              x0 / scale + cx1 / scale, y0 / scale + cy1 / scale)
    return out, frac, box_pt


def try_crop(page_img, bbox_pt, dpi):
    try:
        img = Image.open(str(page_img)).convert("RGB")
        return crop_figure(img, bbox_pt, dpi)
    except Exception:
        return None, 0.0, None


def detect_captions(pages):
    captions = []
    for pi, text in enumerate(pages, 1):
        lines = text.splitlines()
        i = 0
        while i < len(lines):
            m = CAPTION_RE.match(lines[i])
            if m and (m.group("num")):
                body = m.group("text").strip()
                if body and body[0].islower():
                    # body-text reference ("Table 2 summarizes..."), not a caption
                    i += 1
                    continue
                j = i + 1
                cont = []
                while j < len(lines) and len(cont) < 4:
                    nxt = lines[j].strip()
                    if not nxt or CAPTION_START_RE.match(lines[j]):
                        break
                    if len(nxt) > 70 and nxt.endswith(".") and len(cont) > 0:
                        break
                    cont.append(nxt)
                    j += 1
                full = " ".join([body] + cont).strip()[:400]
                captions.append({
                    "kind": "table" if m.group("kind").lower().startswith(("table", "tab", "表")) else "figure",
                    "number": m.group("num"),
                    "page": pi,
                    "caption": full,
                    "verbatim_approx": bool(cont),
                })
                i = j
                continue
            i += 1
    return captions


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("-o", "--outdir", required=True)
    ap.add_argument("--dpi", type=int, default=144)
    args = ap.parse_args()
    pdf = Path(args.pdf)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    warnings = []

    pages, n = pdf_pages(outdir, pdf, args.dpi)
    if pages is None:
        pages = []
        n = 0
        warnings.append("pdftotext unavailable: no text layer extracted")

    bbox = read_bbox(outdir, pdf, n) if n else None
    if bbox is None:
        warnings.append("word boxes unavailable (pdftotext -bbox failed)")
    elif isinstance(bbox, dict) and "error" in bbox:
        warnings.append(f"bbox parse error: {bbox['error']}")
        bbox = None

    captions = detect_captions(pages)
    figures_dir = outdir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    fig_records = []

    if bbox and HAS_PIL:
        for c in captions:
            rec = {
                "ref": f"{c['kind'][0].upper()}{c['number']}",
                "kind": c["kind"], "number": c["number"], "page": c["page"],
                "caption_verbatim": c["caption"], "file": None,
                "display": "image", "confidence": "low", "reason": "",
            }
            pg = bbox.get(c["page"])
            if not pg:
                rec.update(display="omit", reason="no word boxes for page")
                fig_records.append(rec)
                continue
            rows = group_rows(pg["words"])
            cap_row = find_caption_row(c, rows)
            page_img_path = outdir / "pages" / f"page{c['page']:03d}.png"
            if cap_row is None or not page_img_path.exists():
                rec.update(display="omit",
                           reason="caption not located in boxes" if cap_row is None else "no page render")
                fig_records.append(rec)
                continue
            margin = 36.0
            near_left = cap_row["x0"] - margin < 0.25 * (pg["width"] - 2 * margin)
            if near_left:
                bx0 = max(margin, cap_row["x0"] - 8)
                bx1 = min(pg["width"] - margin, cap_row["x0"] + (pg["width"] - 2 * margin) * 0.98)
            else:
                bx0 = max(margin, cap_row["x0"] - 30)
                bx1 = min(pg["width"] - margin, cap_row["x1"] + 30)
            is_table = c["kind"] == "table"
            try:
                img = Image.open(str(page_img_path)).convert("RGB")
            except Exception as e:
                rec.update(display="omit", reason=f"page render error: {e}")
                fig_records.append(rec)
                continue
            cap_top, cap_bot = cap_row["y0"], cap_row["y1"]
            # ink blocks above/below the caption within the band
            blocks_above = ink_blocks(img, (bx0, bx1), margin, cap_top - 2, args.dpi)
            blocks_below = ink_blocks(img, (bx0, bx1), cap_bot + 2, pg["height"] - margin, args.dpi)

            def nearest_above():
                # contiguous set of blocks above the caption (walking up),
                # first gap from caption <= 45pt, internal gaps <= 20pt
                bl = [b for b in blocks_above if b[1] <= cap_top + 2]
                if not bl:
                    return cap_top - 2
                bl.sort(key=lambda b: -b[1])
                top = bl[0][0]
                prev_top = bl[0][0]
                for b in bl[1:]:
                    if prev_top - b[1] > 20.0:
                        break
                    top = b[0]
                    prev_top = b[0]
                if cap_top - bl[0][1] > 45.0:
                    return cap_top - 2
                return top

            def nearest_below():
                bl = [b for b in blocks_below if b[0] >= cap_bot - 4]
                if not bl:
                    return cap_bot + 2
                bl.sort(key=lambda b: b[0])
                bottom = bl[0][1]
                prev_bot = bl[0][1]
                for b in bl[1:]:
                    if b[0] - prev_bot > 20.0:
                        break
                    bottom = b[1]
                    prev_bot = b[1]
                if bl[0][0] - cap_bot > 45.0:
                    return cap_bot + 2
                return bottom

            if not is_table:
                rtop = min(walk_up(cap_row, rows, bx0, bx1), nearest_above())
                prim = (bx0, rtop, bx1, cap_top - 2)
                crop, frac, box_pt = crop_figure(img, prim, args.dpi)
                how = "above"
                if crop is None or frac < 0.008:
                    rbot = max(walk_down(cap_row, rows, bx0, bx1, pg["height"], margin),
                               nearest_below())
                    prim = (bx0, cap_bot + 2, bx1, rbot)
                    crop, frac, box_pt = crop_figure(img, prim, args.dpi)
                    how = "below"
                    if crop is not None:
                        rec["reason"] = "content below caption"
            else:
                rbot = max(walk_down(cap_row, rows, bx0, bx1, pg["height"], margin),
                           nearest_below())
                prim = (bx0, cap_top - 2, bx1, rbot)
                crop, frac, box_pt = crop_figure(img, prim, args.dpi)
                how = "below"
                if crop is None or frac < 0.008:
                    rtop = min(walk_up(cap_row, rows, bx0, bx1), nearest_above())
                    prim = (bx0, rtop, bx1, cap_bot + 3)
                    crop, frac, box_pt = crop_figure(img, prim, args.dpi)
                    how = "above"
                    if crop is not None:
                        rec["reason"] = "content above caption"
            if crop is None:
                # last resort: full band on the preferred side of the caption
                fb = ((margin, margin, pg["width"] - margin, cap_row["y0"] - 2) if not is_table
                      else (margin, cap_row["y0"] - 2, pg["width"] - margin, pg["height"] - margin))
                crop, frac, box_pt = try_crop(page_img_path, fb, args.dpi)
                how = "fallback"
                rec["reason"] = "region empty; used full-page fallback"
            if crop is None:
                rec.update(display="omit", reason="no ink found")
                fig_records.append(rec)
                continue
            if how == "fallback":
                rec["confidence"] = "medium" if frac >= 0.015 else "low"
            else:
                height_ok = (box_pt[3] - box_pt[1]) >= 40 * 72.0 / args.dpi
                rec["confidence"] = "high" if (frac >= 0.02 and height_ok) else "medium"
            fname = f"fig{c['kind'][0]}{c['number']}_p{c['page']}.png"
            crop.save(str(figures_dir / fname))
            rec.update(file=f"figures/{fname}", ink_fraction=round(frac, 4),
                       crop_points=box_pt, crop_side=how)
            fig_records.append(rec)
    else:
        reason = "no PIL" if not HAS_PIL else "no word boxes"
        for c in captions:
            fig_records.append({
                "ref": f"{c['kind'][0].upper()}{c['number']}", "kind": c["kind"],
                "number": c["number"], "page": c["page"],
                "caption_verbatim": c["caption"], "file": None,
                "display": "omit", "confidence": "low", "reason": reason,
            })

    (outdir / "captions.json").write_text(json.dumps(captions, ensure_ascii=False, indent=1), encoding="utf-8")
    (outdir / "figures.json").write_text(json.dumps(fig_records, ensure_ascii=False, indent=1), encoding="utf-8")

    if n == 0 and pages is None:
        warnings.append("no text extracted; paper may be scanned or encrypted")
    meta = {
        "pdf": str(pdf),
        "page_count": n,
        "tools": {
            "pdftotext": tool_version("pdftotext"),
            "pdftoppm": tool_version("pdftoppm"),
            "python": sys.version.split()[0],
            "pillow": getattr(Image, "__version__", "missing") if HAS_PIL else "missing",
        },
        "caption_count": len(captions),
        "figure_records": len(fig_records),
        "warnings": warnings,
    }
    (outdir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
