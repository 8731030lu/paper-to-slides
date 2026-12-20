#!/usr/bin/env python3
"""Font-metric text measurement for slide layout checks.

Used by pptx_build.py (auto-fit) and pptx_verify.py (overflow audit).
Measures with PIL + the real font file when available; falls back to a
conservative character-width estimate when PIL or the font is missing.

Font discovery covers Linux (DejaVu/Liberation/Noto), Windows, and macOS,
plus metric-compatible substitutions (Arial->Liberation Sans,
Calibri->Carlito, Times->Liberation Serif, Cambria->Caladea).
"""
import re
import sys
from pathlib import Path

try:
    from PIL import ImageFont, ImageDraw
    HAS_PIL = True
except Exception:
    HAS_PIL = False

SUBSTITUTES = {
    "arial": ["arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"],
    "arial narrow": ["arialn.ttf", "LiberationSansNarrow-Regular.ttf", "DejaVuSansCondensed.ttf"],
    "calibri": ["calibri.ttf", "Carlito-Regular.ttf", "DejaVuSans.ttf"],
    "calibri light": ["calibril.ttf", "Carlito-Regular.ttf", "DejaVuSans.ttf"],
    "times new roman": ["times.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"],
    "cambria": ["cambria.ttc", "Caladea-Regular.ttf", "DejaVuSerif.ttf"],
    "cambria math": ["cambria.ttc", "DejaVuSerif.ttf"],
    "georgia": ["georgia.ttf", "DejaVuSerif.ttf"],
    "helvetica": ["helvetica.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"],
    "microsoft yahei": ["msyh.ttc", "msyh.ttf", "NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf"],
    "微软雅黑": ["msyh.ttc", "msyh.ttf", "NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf"],
    "simsun": ["simsun.ttc", "NotoSerifCJK-Regular.ttc"],
    "宋体": ["simsun.ttc", "NotoSerifCJK-Regular.ttc"],
    "simhei": ["simhei.ttf", "NotoSansCJK-Regular.ttc"],
    "黑体": ["simhei.ttf", "NotoSansCJK-Regular.ttc"],
    "kaiti": ["simkai.ttf", "NotoSerifCJK-Regular.ttc"],
    "noto sans cjk sc": ["NotoSansCJK-Regular.ttc", "NotoSansCJKsc-Regular.otf"],
    "source han sans sc": ["SourceHanSansSC-Regular.otf", "NotoSansCJK-Regular.ttc"],
}

FONT_DIRS = [
    Path("/usr/share/fonts"), Path("/usr/local/share/fonts"),
    Path.home() / ".fonts", Path.home() / ".local/share/fonts",
    Path("C:/Windows/Fonts"), Path("/Library/Fonts"), Path("/System/Library/Fonts"),
    Path.home() / "Library/Fonts",
]

_CACHE = {}


def _walk_candidates(name):
    key = name.lower().strip()
    if key in _CACHE:
        return _CACHE[key]
    cands = list(SUBSTITUTES.get(key, []))
    for stem in (name.replace(" ", ""), name.replace(" ", "-"), name.replace(" ", "_"), key):
        for ext in (".ttf", ".ttc", ".otf"):
            cands.append(stem + ext)
    found = None
    for fdir in FONT_DIRS:
        if not fdir.is_dir():
            continue
        for cand in cands:
            p = fdir / cand
            if p.is_file():
                found = str(p)
                break
        if found:
            break
    if found is None and FONT_DIRS:
        # deep search is expensive; limit to a few top-level subdirs per root
        for fdir in FONT_DIRS[:4]:
            if not fdir.is_dir():
                continue
            try:
                for p in list(fdir.glob(f"**/{cands[0]}"))[:1] if cands else []:
                    found = str(p)
                    break
            except Exception:
                pass
            if found:
                break
    _CACHE[key] = found
    return found


def find_font(name):
    """Return a path to a usable font for *name*, or None."""
    if not name:
        return None
    return _walk_candidates(name)


def default_font_for(text):
    if has_cjk(text):
        for n in ("Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "SimHei"):
            p = _walk_candidates(n)
            if p:
                return n, p
        return "DejaVu Sans", find_font("arial")
    for n in ("Calibri", "Arial", "DejaVu Sans"):
        p = _walk_candidates(n)
        if p:
            return n, p
    return "Arial", None


def has_cjk(text):
    return any(("\u2e80" <= ch <= "\u9fff") or ("\uac00" <= ch <= "\ud7af")
               or ("\uf900" <= ch <= "\ufaff") or ("\u3000" <= ch <= "\u303f")
               or ("\uff00" <= ch <= "\uffef") for ch in text)


def char_width_factor(ch):
    if has_cjk(ch):
        return 1.0
    if ch.isupper():
        return 0.72
    if ch.isdigit():
        return 0.56
    if ch in "iIl.,:;'|!()[]{}":
        return 0.30
    if ch in "mwMW@#%":
        return 0.92
    if ch == " ":
        return 0.28
    return 0.52


def _estimate_width(text, pt):
    return sum(char_width_factor(ch) for ch in text) * pt / 72.0


def measure_line_in(text, font_name, pt):
    """Width of text in inches at given pt size (96dpi scale)."""
    path = find_font(font_name) if font_name else None
    if HAS_PIL and path:
        try:
            px = int(round(pt * 96.0 / 72.0))
            f = ImageFont.truetype(path, px)
            d = ImageDraw.Draw(_make_img())
            return d.textlength(text, font=f) / 96.0
        except Exception:
            pass
    return _estimate_width(text, pt)


_IMG = None


def _make_img():
    global _IMG
    if _IMG is None:
        from PIL import Image
        _IMG = Image.new("RGB", (8, 8))
    return _IMG


def _tokenize_for_wrap(text):
    """Split into wrap units: single CJK/fullwidth chars, latin word runs (letters,
    digits and adjacent punctuation), kept in order. Spaces act as latin-run breaks."""
    units = []
    buf = []
    for ch in text:
        if has_cjk(ch) or ch == "\u3000":
            if buf:
                units.append("".join(buf))
                buf = []
            units.append(ch)
        elif ch == " ":
            if buf:
                units.append("".join(buf))
                buf = []
        else:
            buf.append(ch)
    if buf:
        units.append("".join(buf))
    return units


def _join_units(units):
    out = []
    prev_latin = False
    for u in units:
        latin = not (has_cjk(u) or u == "\u3000")
        if out and prev_latin and latin:
            out.append(" ")
        out.append(u)
        prev_latin = latin
    return "".join(out)


def wrap_text(text, font_name, pt, width_in, indent_first_in=0.0, indent_in=0.0):
    """Greedy wrap. Returns (lines, needed_height_in) with 1.22 line factor.
    CJK text breaks per character; latin runs wrap per word; no space is inserted
    between a CJK char and a latin run (CJK typographic joining)."""
    units = _tokenize_for_wrap(text)
    lines = []
    cur = []
    cur_w = indent_first_in
    for u in units:
        w_w = measure_line_in(u, font_name, pt)
        prev_latin = bool(cur) and not (has_cjk(cur[-1]) or cur[-1] == "\u3000")
        cur_latin = not (has_cjk(u) or u == "\u3000")
        sep = measure_line_in(" ", font_name, pt) if (cur and prev_latin and cur_latin) else 0.0
        if cur and cur_w + sep + w_w > width_in:
            lines.append(_join_units(cur))
            cur = [u]
            cur_w = indent_in + w_w
        else:
            cur.append(u)
            cur_w += sep + w_w
    if cur:
        lines.append(_join_units(cur))
    h = len(lines) * pt * 1.22 / 72.0
    return lines, h


def fit_check(text, font_name, pt, width_in, height_in, indent_first_in=0.0,
              indent_in=0.0, para_spacing_pt=0.0, n_paras=1):
    """Return {lines, needed_h, fits, slack_in}."""
    lines, h = wrap_text(text, font_name, pt, width_in, indent_first_in, indent_in)
    if n_paras > 1:
        h += (n_paras - 1) * para_spacing_pt / 72.0
    return {
        "lines": len(lines), "needed_h": round(h, 3), "fits": h <= height_in + 0.001,
        "slack_in": round(height_in - h, 3),
    }


if __name__ == "__main__":
    t = sys.argv[1] if len(sys.argv) > 1 else "The quick brown fox jumps over the lazy dog 12345"
    print("text:", t)
    print("cjk:", has_cjk(t))
    for name in ("Arial", "Calibri", "Times New Roman", "Microsoft YaHei"):
        p = find_font(name)
        print(f"font {name}: {p}")
    print("width@16pt (in):", round(measure_line_in(t, "Calibri", 16), 3))
