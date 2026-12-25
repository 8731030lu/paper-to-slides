#!/usr/bin/env python3
"""Verify a built deck and export render previews.

Checks: file opens, slide count vs limit, placeholder usage, figure file
existence, caption presence in the paper text, numbers present in the paper,
per-frame overflow via font metrics, fonts used, notes present.
Rendering: soffice (LibreOffice) -> PDF -> pdftoppm PNGs; on Windows falls
back to PowerPoint COM. If no renderer: recorded honestly, exit still 0.

Usage:
  python pptx_verify.py --deck work/deck.pptx --plan work/plan.json \
      --work work/ --out work/verify/ [--paper work/paper.txt]
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import text_metrics as tm  # noqa: E402

try:
    from pptx import Presentation
except ImportError:
    sys.stderr.write("python-pptx missing; run: pip install python-pptx\n")
    sys.exit(3)

EMU_IN = 914400.0
NUM_RE = re.compile(r"\d[\d,]*\.?\d*\s*(?:%|±|×|ms|s|mm|nm|μm|µ|Hz|kHz|MHz|GHz|K|°C|eV|keV|MeV|GeV|M|G|T|dB|m/s|mol|mg|μg|µg)?\b")
# modifier letters / rare math symbols that platform fonts often lack (tofu risk)
RISKY_GLYPHS = set("ᵀᵇᵈᵉᵍᵏᵖᵗᵛᵃᵒⁱʲᵘᶜᶠ⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃√∝⟨⟩‖∼≡⊕⊗∅∈∉∪∩∫∑∏")


def norm(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def render_soffice(deck, outdir):
    outdir.mkdir(parents=True, exist_ok=True)
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None, "no soffice in PATH"
    p = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(outdir),
                        str(deck)], capture_output=True, text=True, timeout=300,
                        encoding="utf-8", errors="replace")
    pdf = outdir / (deck.stem + ".pdf")
    if pdf.exists():
        return pdf, None
    return None, f"soffice failed: {p.stdout[-300:]}{p.stderr[-300:]}"


def render_powerpoint(deck, outdir):
    """Windows only: PowerPoint COM export PNG per slide + PDF if possible."""
    outdir.mkdir(parents=True, exist_ok=True)
    try:
        import comtypes  # noqa: F401
    except Exception:
        pass
    try:
        import win32com.client  # noqa: F401
    except Exception:
        pass
    try:
        import subprocess as sp
        code = (
            "import win32com.client as w; import sys, os;"
            "app = w.Dispatch('PowerPoint.Application');"
            f"pres = app.Presentations.Open(r'{str(deck.resolve())}', ReadOnly=True, WithWindow=False);"
            f"pres.Export(r'{str((outdir / 'preview_all').resolve())}', 'PNG');"
            "pres.Close(); app.Quit();"
        )
        p = sp.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600,
                   encoding="utf-8", errors="replace")
        if p.returncode != 0:
            return None, f"powerpoint COM failed: {p.stderr[-300:]}"
        return None, "png-only"
    except Exception as e:
        return None, f"powerpoint COM unavailable: {e}"


def render(deck, outdir):
    pdf, err = render_soffice(deck, outdir)
    if pdf:
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm:
            subprocess.run([pdftoppm, "-r", "110", "-png", str(pdf),
                            str(outdir / "slide")], timeout=300)
        return {"method": "soffice", "pdf": str(pdf), "pngs": "slide-*.png", "error": None}
    if sys.platform == "win32":
        r, err2 = render_powerpoint(deck, outdir)
        if err2 is None or err2 == "png-only":
            return {"method": "powerpoint-com", "pdf": None, "pngs": "preview_all", "error": err2 or None}
        err = err + " | " + err2
    return {"method": "none", "pdf": None, "pngs": None, "error": err}


def frame_check(slide_idx, shape):
    if not shape.has_text_frame or not shape.text_frame.text.strip():
        return None
    tf = shape.text_frame
    w_in = shape.width / EMU_IN - 0.12
    h_in = shape.height / EMU_IN - 0.04
    problems = []
    for p in tf.paragraphs:
        text = "".join(r.text for r in p.runs)
        if not text.strip():
            continue
        size = None
        font = None
        for r in p.runs:
            if r.font.size:
                size = r.font.size.pt
            if r.font.name:
                font = r.font.name
            break
        if size is None:
            continue
        font = font or ("Microsoft YaHei" if tm.has_cjk(text) else "Calibri")
        res = tm.fit_check(text, font, size, w_in, h_in, indent_first_in=0.0,
                           indent_in=0.25 if p.level else 0.0, para_spacing_pt=6, n_paras=1)
        if not res["fits"]:
            problems.append({"text": text[:80], "size": size, "font": font,
                             "needed_h": res["needed_h"], "frame_h": round(h_in, 3)})
    return problems or None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--paper", default=None)
    args = ap.parse_args()
    work = Path(args.work)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    report = {"blocking": [], "warnings": [], "checks": {}}
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))

    # 1. open integrity + slide count
    try:
        prs = Presentation(str(args.deck))
    except Exception as e:
        report["blocking"].append(f"deck does not open: {e}")
        (out / "verify_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
        sys.exit(2)
    n_slides = len(prs.slides)
    limit = int(plan.get("slide_limit") or 0)
    report["checks"]["slide_count"] = {"actual": n_slides, "limit": limit}
    if limit and n_slides > limit:
        report["blocking"].append(f"slide count {n_slides} > limit {limit}")
    if n_slides != len(plan.get("pages") or []):
        report["warnings"].append(
            f"built {n_slides} slides vs {len(plan.get('pages') or [])} planned pages (edited deck?)")

    # 2. paper text for verbatim checks + per-page line index for provenance
    paper_text = ""
    paper_meta = {}
    for cand in (work / "paper.txt", work / "paper" / "paper.txt"):
        if cand.exists():
            paper_text = norm(cand.read_text(encoding="utf-8"))
            break
    for cand in (work / "meta.json", work / "paper" / "meta.json"):
        if cand.exists():
            paper_meta = json.loads(cand.read_text(encoding="utf-8"))
            break
    page_lines = {}
    for cand in (work / "pages", work / "paper" / "pages"):
        if cand.is_dir():
            for pf in sorted(cand.glob("page*.txt")):
                m = re.match(r"page(\d+)\.txt", pf.name)
                if m:
                    page_lines[int(m.group(1))] = pf.read_text(encoding="utf-8").splitlines()
            break

    def locate(needle):
        """Return (found, page, line) locating *needle* in the paper text."""
        n = norm(needle)
        if not n or not paper_text:
            return (None, None, None)
        if n not in paper_text:
            return (False, None, None)
        for pg in sorted(page_lines):
            for li, line in enumerate(page_lines[pg], 1):
                if n in norm(line):
                    return (True, pg, li)
        return (True, None, None)

    # 3. per-page checks
    figures_index = {}
    figures_base = work
    for cand in (work / "figures.json", work / "paper" / "figures.json"):
        if cand.exists():
            figures_base = cand.parent
            for r in json.loads(cand.read_text(encoding="utf-8")):
                figures_index[(r.get("ref"), int(r.get("page") or 0))] = r
            break

    page_issues = []
    provenance = []
    for i, page in enumerate(plan.get("pages") or [], 1):
        issues = []
        for f in page.get("figures") or []:
            ref = f.get("ref", "")
            rec = figures_index.get((ref, int(f.get("paper_page") or 0)))
            if not rec:
                for (r2, _p), rec2 in figures_index.items():
                    if r2 == ref:
                        rec = rec2
                        break
            if rec and rec.get("display") != "omit" and rec.get("file"):
                if not (figures_base / rec["file"]).exists():
                    issues.append(f"figure file missing: {rec['file']}")
            if rec is None:
                issues.append(f"figure {ref} has no extraction record")
            cap = norm(f.get("caption_verbatim") or "")
            if cap and paper_text and cap[:60] not in paper_text:
                issues.append(f"caption for {ref} not found in paper text: {cap[:60]}")
            elif cap:
                found_cap, pg, li = locate(cap[:60])
                provenance.append({"slide": i, "type": "caption", "ref": ref,
                                   "text": cap[:60], "source": f"P{pg}:L{li}" if pg else "paper"})
            # figure ref <-> extraction record consistency (catches 张冠李戴)
            if rec:
                if (rec.get("kind") == "table") != bool((ref or "").upper().startswith("T")):
                    issues.append(f"{ref} points to a {rec.get('kind')} extraction record")
                cap_rec = norm(rec.get("caption_verbatim") or "")
                if cap and cap_rec:
                    cap_stripped = re.sub(
                        r"^\s*(?:Fig(?:ure)?\.?|Table|Tab\.?|图|表)\s*\d+[A-Za-z]?(?:\.[A-Za-z])?\s*[:：.\-–—]?\s*",
                        "", cap, flags=re.IGNORECASE)
                    if cap_stripped[:40] not in cap_rec and cap_rec[:40] not in cap_stripped:
                        issues.append(f"caption for {ref} differs from extraction record: {cap_rec[:40]}")
                # schematic labelling, both directions (heuristic, figures only)
                sc_strong = re.compile(
                    r"architecture|diagram|overview|illustration|schematic|pipeline|"
                    r"示意|结构|框架|架构|流程|模块", re.IGNORECASE)
                sc_weak = re.compile(r"attention|mechanism|flow|注意力|机制", re.IGNORECASE)
                if rec.get("kind") == "figure":
                    if f.get("role") == "schematic" and not (sc_strong.search(cap_rec or cap)
                                                             or sc_weak.search(cap_rec or cap)):
                        issues.append(f"{ref} marked schematic but caption shows no schematic marker: "
                                      f"{(cap_rec or cap)[:50]}")
                    if f.get("role") != "schematic" and sc_strong.search(cap_rec or cap) and cap:
                        issues.append(f"{ref} caption suggests schematic "
                                      f"({sc_strong.search(cap_rec or cap).group(0)}) but role is not schematic")
                # numbers inside the table image: each must exist in the paper text
                # (absent -> possible wrong/partial crop or exponent misread; visual-check)
                ocr_nums = [str(n).strip() for n in (rec.get("ocr_numbers") or [])
                            if sum(ch.isdigit() for ch in str(n)) >= 2]
                if ocr_nums and paper_text:
                    ref = paper_text.replace(",", "")
                    stray = sorted({n for n in ocr_nums if n not in ref})
                    stray = [n for n in stray if len(n) >= 3 or len(stray) >= 2][:6]
                    if len(stray) >= 2:
                        issues.append(f"table image {ref} contains numbers absent from paper text "
                                      f"(visual-check the crop): {stray}")
        for pt in page.get("points") or []:
            for num in NUM_RE.findall(pt.get("text", "")):
                found, pg, li = locate(num)
                if paper_text and not found:
                    issues.append(f"number '{num}' not found in paper text: {pt['text'][:60]}")
                elif found:
                    provenance.append({"slide": i, "type": "number", "text": num,
                                       "text_context": pt["text"][:60],
                                       "source": f"P{pg}:L{li}" if pg else "paper"})
        notes = page.get("notes") or []
        if page.get("purpose") != "title" and not notes:
            issues.append("missing speaker notes")
        elif page.get("purpose") != "title":
            n_chars = sum(len(n) for n in notes)
            n_words = sum(len(n.split()) for n in notes)
            if n_words < 30 and n_chars < 60:
                issues.append(f"speaker notes too short ({n_words} words / {n_chars} chars; aim 30-60 s of talk)")
        if issues:
            page_issues.append({"page": i, "title": page.get("title", "")[:50], "issues": issues})
    report["checks"]["page_issues"] = page_issues
    report["checks"]["provenance"] = provenance
    report["warnings"].extend(
        f"p{p['page']} {issue}" for p in page_issues for issue in p["issues"][:8])
    (out / "provenance.json").write_text(
        json.dumps({"case_id": plan.get("case_id"), "items": provenance}, ensure_ascii=False, indent=1),
        encoding="utf-8")

    # 4. overflow audit on built deck
    overflow = []
    fonts_used = set()
    for si, slide in enumerate(prs.slides, 1):
        for shape in slide.shapes:
            if shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name:
                            fonts_used.add(r.font.name)
            problems = frame_check(si, shape)
            if problems:
                overflow.append({"slide": si, "shape": shape.shape_id, "problems": problems})
    report["checks"]["overflow"] = overflow
    report["checks"]["fonts_used"] = sorted(fonts_used)
    font_avail = {f: bool(tm.find_font(f)) for f in sorted(fonts_used)}
    report["checks"]["fonts_available"] = font_avail
    missing_fonts = [f for f, ok in font_avail.items() if not ok]
    if missing_fonts:
        report["warnings"].append(f"fonts not found on system: {missing_fonts} (substituted at render)")
    if overflow:
        report["warnings"].append(f"{len(overflow)} text frame(s) still overflow; see checks.overflow")

    # 4b. CJK render-font availability (platform renders via soffice)
    cjk_families = None
    fc = shutil.which("fc-list")
    if fc:
        try:
            p = subprocess.run([fc, ":lang=zh", "family"], capture_output=True, text=True,
                               timeout=60, encoding="utf-8", errors="replace")
            cjk_families = sorted({x.strip() for x in p.stdout.splitlines() if x.strip()})[:40]
        except Exception:
            cjk_families = None
    has_cjk_slides = any(
        tm.has_cjk(r.text)
        for slide in prs.slides for shape in slide.shapes if shape.has_text_frame
        for p in shape.text_frame.paragraphs for r in p.runs)
    report["checks"]["cjk_font_families"] = cjk_families if cjk_families is not None else "fc-list unavailable"
    if has_cjk_slides and cjk_families is not None and not cjk_families:
        report["warnings"].append("CJK text on slides but no zh font found via fc-list (tofu risk at render)")

    # 4c. risky glyph scan (modifier letters / rare math symbols -> tofu risk at render)
    risky = {}
    for si, slide in enumerate(prs.slides, 1):
        for shape in slide.shapes:
            if shape.has_text_frame:
                for p in shape.text_frame.paragraphs:
                    for r in p.runs:
                        hit = sorted(RISKY_GLYPHS.intersection(set(r.text)))
                        if hit:
                            risky.setdefault(si, set()).update(hit)
    for pi, page in enumerate(plan.get("pages") or [], 1):
        for pt in page.get("points") or []:
            hit = sorted(RISKY_GLYPHS.intersection(set(pt.get("text", ""))))
            if hit:
                risky.setdefault(pi, set()).update(hit)
        hit = sorted(RISKY_GLYPHS.intersection(set(page.get("claim", ""))))
        if hit:
            risky.setdefault(pi, set()).update(hit)
    if risky:
        report["checks"]["risky_glyphs"] = {str(k): sorted(v) for k, v in risky.items()}
        report["warnings"].append(
            "risky glyphs on slides (may render as tofu on platform fonts): "
            + "; ".join(f"p{k}:{''.join(sorted(v))}" for k, v in sorted(risky.items())))

    # 5. render
    rr = render(Path(args.deck), out)
    if rr["pdf"]:
        # count PDF pages vs slides via pdftotext page breaks
        try:
            p = subprocess.run(["pdftotext", rr["pdf"], "-"], capture_output=True, text=True,
                               timeout=120, encoding="utf-8", errors="replace")
            pdf_pages = len([x for x in p.stdout.split("\f") if x.strip()])
            report["checks"]["pdf_page_count"] = {"actual": pdf_pages, "expected": n_slides}
            if pdf_pages != n_slides:
                report["warnings"].append(f"PDF has {pdf_pages} pages vs {n_slides} slides")
        except Exception:
            pass
    (out / "render_record.json").write_text(
        json.dumps({"tool": rr["method"], "pdf": rr["pdf"], "pngs": rr["pngs"],
                    "error": rr["error"], "fonts_used": sorted(fonts_used),
                    "fonts_available": font_avail,
                    "cjk_font_families": cjk_families,
                    "has_cjk_slides": has_cjk_slides}, ensure_ascii=False, indent=1),
        encoding="utf-8")
    if rr["method"] == "none":
        report["warnings"].append(f"no renderer available: {rr['error']}")

    report["blocking_count"] = len(report["blocking"])
    report["warning_count"] = len(report["warnings"])
    (out / "verify_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"verify done: {len(report['blocking'])} blocking, {len(report['warnings'])} warnings; render: {rr['method']}")
    sys.exit(2 if report["blocking"] else 0)


if __name__ == "__main__":
    main()
