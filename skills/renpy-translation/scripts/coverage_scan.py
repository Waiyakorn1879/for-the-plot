"""What does the extraction NOT cover? A review list of player-visible candidates.

extract_strings.py reports how much of what it *recognised* was extracted. Text
passed through Python (phone messages, achievements), held in `default` data, or
written in a form no pattern knows is absent from that total, so "100%
translated" can be said of a game whose phone is still in English. This scan
goes the other way: it reads every string literal in every .rpy, subfolders
included, and lists the ones that are not in strings.json.

  python coverage_scan.py --profile profile.json [--report coverage.txt] [--all]

Findings are grouped by how the literal is used. `call: NAME` groups are the
candidates for `extract_strings.py --calls NAME`. Literals that look like code
(paths, colours, snake_case ids, single lower-case words) are only counted;
--all lists them too. Expect noise: this is for triage, and the exit status is
always 0. A clean scan still proves nothing about text drawn as images or built
at runtime: look at the running game (references/verify-in-engine.md).
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from extract_strings import (_SAY_PREFIX_RE, has_translatable_content, is_code_like,
                             string_literals)
from validation import configure_console, write_text_atomic

CALL_RE = re.compile(r'([\w.]+)\s*\([^()]*$')
MENU_TAIL_RE = re.compile(r'^\s*(?:\(.*\))?\s*(?:if\s.+)?:\s*$')
DATA_RE = re.compile(r'^\s*(?:default|define)\s')
SHOWN = 15


def runtime_form(raw):
    """Source spelling -> comparable form (escapes decoded, whitespace folded)."""
    text = re.sub(r'\\(.)', lambda m: {"n": " ", "t": " "}.get(m.group(1), m.group(1)),
                  raw, flags=re.S)
    return " ".join(text.replace("’", "'").split())


def usage(before, after):
    """Name the way a literal is used, from the code around it on its line(s)."""
    line = before.rsplit("\n", 1)[-1]
    call = CALL_RE.search(before[-400:])
    if call:
        name = call.group(1).rsplit(".", 1)[-1]
        return "_()" if name in ("_", "__", "___", "_p") else f"call: {name}"
    if DATA_RE.match(line):
        return "default/define data"
    if not line.strip() and MENU_TAIL_RE.match(after):
        return "menu choice"
    if _SAY_PREFIX_RE.match(line):
        return "bare or say-shaped"
    return "other python/screen data"


def scan(src, known):
    """-> ({usage: [(file, line, text)]}, [(file, line, text)] code-like)."""
    found, code_like = defaultdict(list), []
    for path in sorted(src.rglob("*.rpy")):
        rel = path.relative_to(src)
        if "tl" in rel.parts[:-1]:
            continue        # other languages' translations
        source = path.read_text(encoding="utf-8", errors="replace")
        for start, end, raw, _ in string_literals(source):
            if not has_translatable_content(raw) or runtime_form(raw) in known:
                continue
            row = (rel.as_posix(), source.count("\n", 0, start) + 1, " ".join(raw.split()))
            if is_code_like(raw) or re.match(r'^[a-z0-9.:-]+$', raw):
                code_like.append(row)
            else:
                tail = source[end:].split("\n", 1)[0] if end < len(source) else ""
                found[usage(source[max(0, start - 400):start], tail)].append(row)
    return found, code_like


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--profile", help="profile.json (source_dir, strings_file)")
    ap.add_argument("--src", help="directory of .rpy files (overrides source_dir)")
    ap.add_argument("--strings", help="strings JSON (overrides strings_file)")
    ap.add_argument("--report", help="write the full list to this file (game text: never commit)")
    ap.add_argument("--all", action="store_true", help="also list code-like literals")
    args = ap.parse_args()
    configure_console()

    profile, base = {}, Path(".")
    if args.profile:
        pp = Path(args.profile)
        profile, base = json.loads(pp.read_text(encoding="utf-8")), pp.parent
    src = Path(args.src) if args.src else base / profile.get("source_dir", "decompiled")
    strings = Path(args.strings) if args.strings else base / profile.get("strings_file", "strings.json")
    if not src.is_dir():
        sys.exit(f"source dir not found: {src}")
    if not strings.is_file():
        sys.exit(f"strings file not found: {strings} (run extract_strings.py first)")
    known = {runtime_form(e["text"]) for e in json.loads(strings.read_text(encoding="utf-8"))}
    found, code_like = scan(src, known)
    if args.all:
        found["code-like"] = code_like

    full = []
    for name, rows in sorted(found.items(), key=lambda kv: -len(kv[1])):
        head = f"[{name}]  {len(rows)} literal(s), {len({r[2] for r in rows})} unique"
        lines = [f"  {f}:{ln}: {t}" for f, ln, t in rows]
        full += [head, *lines, ""]
        print("\n".join([head, *(line[:140] for line in lines[:SHOWN])]))
        if len(rows) > SHOWN:
            print(f"  ... {len(rows) - SHOWN} more" + ("" if args.report else " (--report FILE lists all)"))
    total = sum(map(len, found.values()))
    print(f"\n{total} literal(s) not in {strings.name}, for review"
          + ("" if args.all else f"; {len(code_like)} code-like ones hidden (--all)"))
    if args.report:
        write_text_atomic(Path(args.report), "\n".join(full))
        print(f"Wrote {args.report}")


if __name__ == "__main__":
    main()
