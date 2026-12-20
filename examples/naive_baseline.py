# -*- coding: utf-8 -*-
"""Proxy baseline for the local A/B benchmark (see ../resources/benchmark.md).

Simulates a no-skill agent: for every paper page, dump the page's first lines
verbatim into a default python-pptx blank slide. No template, no figures, no
notes, no overflow handling. Then the same mechanical checks the skill's verify
step uses are applied.

Usage:
  python naive_baseline.py --paper paper.txt --limit 10 --out naive_deck.pptx

This is a local proxy baseline, NOT the platform whiteboard.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import text_metrics as tm  # noqa: E402
from pptx import Presentation
from pptx.util import Inches, Pt

NUM = re.compile(
    r"\d[\d,]*\.?\d*\s*(?:%|±|×|ms|s|mm|nm|μm|µ|Hz|kHz|MHz|GHz|K|°C|eV|keV|MeV|GeV|M|G|T|dB|m/s|mol|mg|μg|µg)?\b")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", required=True, help="pdftotext output of the paper")
    ap.add_argument("--limit", type=int, default=10, help="slide limit")
    ap.add_argument("--out", default="naive_deck.pptx")
    args = ap.parse_args()

    text = Path(args.paper).read_text(encoding="utf-8")
    pages = [p.strip() for p in text.split("\f") if p.strip()]

    prs = Presentation()  # default blank 10 x 7.5 in template
    overflow_frames = 0
    overflow_slides = []
    built = 0
    for i, page in enumerate(pages, 1):
        if built >= args.limit:
            break
        built += 1
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        body_text = "\n".join(page.splitlines()[:6])[:600]
        tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.8), Inches(9.0), Inches(6.0))
        tf = tb.text_frame
        tf.word_wrap = True
        run = tf.paragraphs[0].add_run()
        run.text = body_text
        run.font.size = Pt(18)
        res = tm.fit_check(body_text, "Calibri", 18, 9.0 - 0.12, 6.0 - 0.04)
        if not res["fits"]:
            overflow_frames += 1
            overflow_slides.append(i)
    prs.save(args.out)

    numbers = []
    for page in pages[:built]:
        for line in page.splitlines()[:6]:
            numbers.extend(NUM.findall(line))
    paper_text = "\n".join(pages)
    missing = [n for n in numbers if n.strip() and n.strip() not in paper_text]

    report = {
        "baseline": "no-skill proxy: paragraph dump into default blank template",
        "paper_pages": len(pages),
        "slide_limit": args.limit,
        "slides_built": built,
        "within_limit": built <= args.limit,
        "template_placeholders_used": 0,
        "figures_embedded": 0,
        "tables_embedded": 0,
        "slides_with_notes": 0,
        "overflow_frames": overflow_frames,
        "overflow_slides": overflow_slides[:8],
        "numbers_placed": len(numbers),
        "numbers_verbatim_in_paper": len(numbers) - len(missing),
        "deck": args.out,
    }
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
