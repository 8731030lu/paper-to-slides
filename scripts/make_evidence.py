#!/usr/bin/env python3
"""Deterministic evidence map: plan.json + provenance.json + figures.json ->
evidence_map.json (conforms to resources/evidence-schema.json).

Merges the P页:L行 hits recorded by pptx_verify.py into each page/point/figure
source, so line-level provenance reaches the evidence map without a model turn.

Usage:
  python make_evidence.py --plan work/plan.json \
      --provenance work/verify/provenance.json [--figures work/paper/figures.json] \
      --out work/evidence_map.json [--paper work/paper.txt] [--meta work/paper/meta.json]
"""
import argparse
import json
import sys
from pathlib import Path


def load(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def find_first(paths):
    for p in paths:
        if Path(p).exists():
            return Path(p)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--provenance", required=True)
    ap.add_argument("--figures", default=None)
    ap.add_argument("--meta", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    plan = load(args.plan, {})
    prov = load(args.provenance, {}).get("items", [])
    figs_path = find_first([args.figures] if args.figures else
                           ["work/paper/figures.json", "work/figures.json"])
    if figs_path is None:
        figs_path = find_first([str(Path(args.plan).parent / "paper" / "figures.json"),
                                str(Path(args.plan).parent / "figures.json")])
    figures = load(str(figs_path), []) if figs_path else []
    meta = load(args.meta, {}) if args.meta else {}
    if not meta and figs_path:
        meta = load(str(figs_path.parent / "meta.json"), {})

    fig_index = {}
    for r in figures:
        fig_index[(r.get("ref"), int(r.get("page") or 0))] = r

    pages_out = []
    for i, page in enumerate(plan.get("pages") or [], 1):
        # point provenance
        prov_nums = [it for it in prov if it.get("slide") == i and it.get("type") == "number"]
        points = []
        for pt in page.get("points") or []:
            srcs = []
            for it in prov_nums:
                ctx = it.get("text_context", "")
                if ctx and (pt.get("text", "").startswith(ctx) or ctx[:20] in pt.get("text", "")):
                    srcs.append({"kind": "quote", "id": f"{it.get('text')}",
                                 "paper_page": None,
                                 "verbatim": it.get("text", ""),
                                 "note": f"hit at {it.get('source')}"})
            entry = {"text": pt.get("text", ""), "sources": list(pt.get("sources") or []) + srcs}
            points.append(entry)

        # figure evidence
        figs_out = []
        for f in page.get("figures") or []:
            rec = fig_index.get((f.get("ref"), int(f.get("paper_page") or 0)))
            if rec is None:
                for (r2, _p), rec2 in fig_index.items():
                    if r2 == f.get("ref"):
                        rec = rec2
                        break
            shown = "on_slide" if (rec and rec.get("display") == "image" and rec.get("file")) \
                else ("placeholder" if f.get("display") == "placeholder" else "omitted")
            figs_out.append({
                "ref": f.get("ref", ""),
                "paper_page": f.get("paper_page"),
                "caption_verbatim": f.get("caption_verbatim", ""),
                "shown": shown,
                "crop": (rec or {}).get("file"),
                "confidence": (rec or {}).get("confidence"),
                "role": f.get("role", ""),
            })

        # page-level sources: plan sources + caption provenance
        srcs = list(page.get("sources") or [])
        prov_caps = [it for it in prov if it.get("slide") == i and it.get("type") == "caption"]
        for it in prov_caps:
            srcs.append({"kind": "quote", "id": f"caption {it.get('ref', '')}",
                         "paper_page": None, "verbatim": it.get("text", ""),
                         "note": f"caption hit at {it.get('source')}"})
        pages_out.append({
            "slide": i,
            "purpose": page.get("purpose"),
            "title": page.get("title", ""),
            "claim": page.get("claim", ""),
            "points": points,
            "figures": figs_out,
            "notes_grounding": [n for n in (page.get("notes") or [])],
            "sources": srcs,
        })

    out = {
        "case_id": plan.get("case_id", ""),
        "paper": {
            "file": meta.get("pdf") or (plan.get("paper") or {}).get("file", ""),
            "page_count": meta.get("page_count"),
            "extraction": (meta.get("tools") or {}).get("pdftotext", ""),
        },
        "pages": pages_out,
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {args.out}: {len(pages_out)} pages, {sum(len(p['sources']) for p in pages_out)} page sources")


if __name__ == "__main__":
    main()
