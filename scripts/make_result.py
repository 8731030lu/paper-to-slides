#!/usr/bin/env python3
"""Assemble /app/output/result.json from the case contract and work artifacts.

Reads the case's output_contract (key names: output_contract, outputs, or
output_schema), echoes every contract field with the value the agent wrote
in work/contract_values.json (name -> value), and appends standard honest
sections: status, sources, uncertainty, change records, render record,
evidence map, and a file inventory with hashes.

Usage:
  python make_result.py --case /input/case.json --work /app/work \
      --out /app/output/result.json
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path


def find_contract(case):
    for key in ("output_contract", "outputs", "output_schema", "expected_outputs"):
        if key in case:
            return case[key]
    return None


def sha256(p, n=8):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:n]


def inventory(dirpath):
    out = []
    base = Path(dirpath)
    if not base.is_dir():
        return out
    for p in sorted(base.rglob("*")):
        if p.is_file():
            out.append({"path": p.name if p.parent == base else str(p.relative_to(base)),
                        "size": p.stat().st_size, "sha256_8": sha256(p)})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--output-dir", default=None, help="deployed outputs dir for inventory")
    args = ap.parse_args()
    work = Path(args.work)
    try:
        case = json.loads(Path(args.case).read_text(encoding="utf-8"))
    except Exception as e:
        sys.stderr.write(f"cannot read case.json: {e}\n")
        sys.exit(3)
    contract = find_contract(case)
    values = {}
    cv = work / "contract_values.json"
    if cv.exists():
        try:
            values = json.loads(cv.read_text(encoding="utf-8"))
        except Exception as e:
            sys.stderr.write(f"contract_values.json unreadable: {e}\n")
    status = {}
    st = work / "status.json"
    if st.exists():
        try:
            status = json.loads(st.read_text(encoding="utf-8"))
        except Exception:
            pass

    result = {"case_id": case.get("case_id", case.get("id", ""))}

    # echo contract fields
    contract_part = {}
    if isinstance(contract, dict):
        for k, spec in contract.items():
            if isinstance(spec, dict):
                name = spec.get("name") or spec.get("key") or k
                contract_part[k] = values.get(name, values.get(k, ""))
            elif isinstance(spec, list):
                contract_part[k] = [values.get(x, values.get(x.get("name", ""), ""))
                                    if isinstance(x, (str, dict)) else "" for x in spec]
            else:
                contract_part[k] = values.get(k, spec)
    elif isinstance(contract, list):
        for spec in contract:
            name = spec if isinstance(spec, str) else spec.get("name", str(spec))
            contract_part[name] = values.get(name, "")
    else:
        contract_part = {"note": "no output_contract found in case.json; default fields below"}
    result["output"] = contract_part

    def read_json(name):
        p = work / name
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None

    result["status"] = status.get("status", "unknown")
    result["status_notes"] = status.get("notes", "")
    result["spine"] = read_json("spine.json")
    result["evidence_map"] = read_json("evidence_map.json")
    result["plan"] = read_json("plan.json")
    result["uncertainty"] = read_json("uncertainty.json") or []
    result["render_record"] = read_json("verify/render_record.json") or read_json("render_record.json")
    result["verification"] = read_json("verify/verify_report.json") or read_json("verify_report.json")
    result["provenance"] = read_json("verify/provenance.json")
    result["claim_check"] = read_json("claim_check.json")

    # fail-closed: required artifacts must exist before claiming completeness
    required = {
        "evidence_map.json": (work / "evidence_map.json"),
        "verify_report.json": (work / "verify" / "verify_report.json"),
        "provenance.json": (work / "verify" / "provenance.json"),
        "claim_check.json": (work / "claim_check.json"),
        "deck.pptx": (work / "deck.pptx"),
        "plan.json": (work / "plan.json"),
    }
    missing = [name for name, p in required.items() if not p.exists()]
    if missing:
        if result["status"] == "complete":
            result["status"] = "partial"
        result["status_notes"] = (
            (result["status_notes"] + " | " if result["status_notes"] else "")
            + "missing required artifacts: " + ", ".join(missing))
        result["uncertainty"] = (result["uncertainty"] or []) + [
            f"fail-closed: {name} absent from /app/work" for name in missing]

    cl = work / "CHANGE_LOG.md"
    result["change_log"] = cl.read_text(encoding="utf-8").strip().splitlines() if cl.exists() else []
    outdir = args.output_dir or str(work)
    result["files"] = inventory(outdir)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {out} (status={result['status']}, contract fields={len(contract_part)})")


if __name__ == "__main__":
    main()
