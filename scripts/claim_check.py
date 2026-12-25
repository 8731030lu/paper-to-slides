#!/usr/bin/env python3
"""Claim-support check: verify that every slide claim/point can be traced to the
paper pages it cites, mechanically and before the deck is built.

For each plan page, the content tokens of its claim and points are matched
against the normalized text of the cited paper pages. A coverage score is
reported per item; items whose coverage falls below the threshold (i.e. the
wording cannot be traced to the cited pages - a likely hallucination or wrong
citation) produce warnings for the model to review and fix the plan.

This is a warning-level audit, not a blocker: paraphrase can lower coverage,
so the model re-reads flagged items instead of the script deleting them.

Usage:
  python claim_check.py --plan work/plan.json --paper work/paper.txt \
      [--pages work/paper/pages] --out work/claim_check.json
"""
import argparse
import json
import re
import sys
from pathlib import Path

STOP = set("""the a an of and or to in for on with by as at from into that this
these those is are was were be been being it its we our you your their they he
she which who whom whose when where what how not no nor but so if then than
too very just also only own same such both each few more most other some any
all over under again further once here there above below up down out off can
could may might will would shall should must do does did done have has had
about between during before after because until while against through within
without among per via vs versus et al eg ie use used using based shown shows
table figure fig sec eq paper ours propose proposed model models method methods
result results experiment experiments study studies approach work performance
accuracy data dataset attention architecture""".split())
STOP_CJK = set("的了是在有和与及或就都不也而之于被把让向从到对因由用当为使其他它们我们你们这个那个这些那些可以能够需要以及并且因为所以但是如果然后对于通过根据有关其中按照认为进行表示例如比如一个一种所有其他其中之间没有已经""")

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z\-']{2,}|\d[\d,]*\.?\d+%?|[\u4e00-\u9fff]")


def norm(s):
    return re.sub(r"\s+", " ", s or "").lower()


def tokens_of(s):
    out = []
    for t in TOKEN_RE.findall(s or ""):
        t = t.lower().strip("-'")
        if not t:
            continue
        if t in STOP:
            continue
        if re.fullmatch(r"\d[\d,]*\.?\d*%?", t):
            out.append(("num", t))
        elif re.fullmatch(r"[\u4e00-\u9fff]", t):
            if t not in STOP_CJK:
                out.append(("cjk", t))
        else:
            out.append(("word", t))
    return out


def page_texts(paper_txt, pages_dir=None):
    """Return {page_no: text} from a \f-separated pdftotext dump or pages dir."""
    out = {}
    p = Path(paper_txt)
    if p.exists():
        for i, chunk in enumerate(p.read_text(encoding="utf-8", errors="replace").split("\f"), 1):
            out[i] = norm(chunk)
    if pages_dir:
        d = Path(pages_dir)
        if d.is_dir():
            for f in sorted(d.glob("page*.txt")):
                m = re.search(r"(\d+)", f.stem)
                if m:
                    out[int(m.group(1))] = norm(f.read_text(encoding="utf-8", errors="replace"))
    return out


def source_pages(item):
    pages = set()
    for s in item.get("sources") or []:
        if isinstance(s, dict) and s.get("paper_page"):
            pages.add(int(s["paper_page"]))
    if not pages:
        for key in ("paper_page", "page"):
            v = item.get(key)
            if isinstance(v, int) and v:
                pages.add(v)
    return sorted(pages)


def coverage(item_text, cited_texts):
    toks = tokens_of(item_text)
    if not toks:
        return 1.0, [], []
    ref = " ".join(cited_texts)
    missing = []
    num_missing = []
    for kind, t in toks:
        if kind == "num":
            if re.sub(r"[\.,]", "", t) not in ref.replace(",", ""):
                num_missing.append(t)
        elif t not in ref:
            missing.append(t)
    denom = len(toks)
    cov = (denom - len(missing) - len(num_missing)) / denom
    return cov, missing, num_missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", required=True)
    ap.add_argument("--paper", required=True)
    ap.add_argument("--pages", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--threshold", type=float, default=0.5)
    args = ap.parse_args()

    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    texts = page_texts(args.paper, args.pages)
    checks = []
    warnings = []

    for i, page in enumerate(plan.get("pages") or [], 1):
        cited = [texts[p] for p in source_pages(page) if p in texts]
        for label, item in [("claim", page), ("title", page)]:
            text = item.get(label) or (item.get("title") if label == "title" else "")
            if label == "claim" and not item.get("claim"):
                text = ""
            if text:
                cov, missing, num_missing = coverage(text, cited)
                checks.append({"slide": i, "item": label, "coverage": round(cov, 2),
                               "missing_tokens": missing[:12], "missing_numbers": num_missing[:6],
                               "cited_pages": source_pages(page)})
                if cov < args.threshold and not (label == "title"):
                    warnings.append(
                        f"claim-support p{i} {label}: coverage {cov:.2f} < {args.threshold}; "
                        f"missing {missing[:8]}{num_missing[:4]}")
        for j, pt in enumerate(page.get("points") or [], 1):
            pt_pages = source_pages(pt) or source_pages(page)
            cited_pt = [texts[p] for p in pt_pages if p in texts]
            cov, missing, num_missing = coverage(pt.get("text", ""), cited_pt)
            checks.append({"slide": i, "item": f"point{j}", "coverage": round(cov, 2),
                           "missing_tokens": missing[:12], "missing_numbers": num_missing[:6],
                           "cited_pages": pt_pages})
            if cov < args.threshold:
                warnings.append(
                    f"claim-support p{i} point{j}: coverage {cov:.2f} < {args.threshold}; "
                    f"missing {missing[:8]}{num_missing[:4]}")

    out = {"case_id": plan.get("case_id", ""), "threshold": args.threshold,
           "pages_with_text": len(texts), "checks": checks, "warnings": warnings}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"claim_check: {len(checks)} items, {len(warnings)} warnings -> {args.out}")
    for w in warnings[:10]:
        print("  WARN:", w)


if __name__ == "__main__":
    main()
