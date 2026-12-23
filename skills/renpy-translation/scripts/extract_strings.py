"""Extract translatable strings from Ren'Py .rpy files.

Outputs a JSON list of {text, speaker, file, line, kind, label}
- kind = "say" | "menu" | "text" | "narrator"
- with --screens additionally: "screen" (literal text/textbutton/label/tooltip
  inside screen blocks) and "ui" (_()-wrapped strings anywhere, and literal
  renpy.input() prompts).
- with --calls f,g: literal arguments of those Python functions (phone messages,
  achievements), also as "ui".
- label = the enclosing Ren'Py label, or null outside any. It is the script's
  own scene boundary, and relationships.py scopes addressee resolution to it;
  strings.json files extracted before v1.5 simply lack the field.
- label_cast (say lines only) = every speaker code that speaks anywhere in that
  label. Recorded BEFORE deduplication, because dedupe is what makes the
  question unanswerable downstream: a minor character whose only line in a
  scene is "Yeah." loses it to an earlier duplicate, and a three-person scene
  then looks like a two-person one to anything counting surviving speakers.
Duplicates are skipped by exact text match unless --no-dedupe is given
(keep duplicates when targeting native `translate` blocks, where each
occurrence can translate differently).

Note: "screen"/"ui" strings are NOT reachable by the runtime say filter —
build_patch.py routes them into a `translate <lang> strings:` file instead.

Usage:
  python extract_strings.py --src decompiled/ --out strings.json
  python extract_strings.py --profile profile.json --screens
  python extract_strings.py --profile profile.json --screens --calls new_message,add_reply
"""
import argparse
import json
import re
import sys
from pathlib import Path

from validation import configure_console, write_text_atomic

configure_console()

# Ren'Py say statement: `who [attrs] "text" [(args)] [nointeract] [id x] [with trans]`.
# Every trailer is optional and may repeat in any order; a line that silently
# fails to match here is never extracted, so QA never sees its speaker (the
# "a \"Hi!\" with dissolve" bug). `"Hi!"with dis08` (no space) is legal Ren'Py too.
# Allows escaped quotes inside the text.
# A `with` clause swallows the rest of the line, so it may appear ONCE; letting it
# repeat inside a `*` made a malformed line ("x"with with with ...) exponential.
# Call arguments may hold strings and one level of nested parentheses.
_ARGS = (r'(?:\s*\((?:[^()"]|"(?:[^"\\]|\\.)*"|\((?:[^()"]|"(?:[^"\\]|\\.)*")*\))*\)'
         r'|\s+nointeract|\s+id\s+\w+)')
_WITH = r'(?:(?:\s+|(?<=[")]))with\s+[^:"\n]+?)'
_SAY_TRAILER = _ARGS + '*(?:' + _WITH + _ARGS + '*)?'
SAY_RE = re.compile(
    # The speaker is a code, a dotted code (`ch.e`) or a quoted name (`"Bob" "Hi"`).
    r'^(\s*)([a-zA-Z_][\w.]*|"(?:[^"\\]|\\.)*")((?:\s+[\w@.-]+)*)\s+"((?:[^"\\]|\\.)*)"' + _SAY_TRAILER + r'\s*$'
)
# Narrator-only say: just `"text"` (optionally with a transition)
NARRATOR_RE = re.compile(
    r'^(\s*)"((?:[^"\\]|\\.)*)"' + _SAY_TRAILER + r'\s*$'
)
# Menu choice: `    "Choice text":`, with optional `(args)` and `if cond`
MENU_RE = re.compile(
    r'^(\s+)"((?:[^"\\]|\\.)*)"(?:\s*\(.*\))?(?:\s*if\s.+)?\s*:\s*$'
)
# Blocks that hold properties and image paths, never dialogue: `font "x.ttf"`
# would read as a speaker called "font". Skipped as blocks, not by adding the
# property names to NON_SPEAKERS, so a character whose code is `idle` still speaks.
PROPERTY_BLOCK_RE = re.compile(
    r'^(?:init\s+(?:-?\d+\s+)?)?(?:(?:translate\s+\w+\s+)?style|image|layeredimage|transform)'
    r'\s+[^"\'#]*:\s*(?:#.*)?$')
# show text "..."
SHOWTEXT_RE = re.compile(
    r'^(\s*)show\s+text\s+"((?:[^"\\]|\\.)*)"'
)
# label statement: `label chapter1:` / `label ch1(x=1):` / `label .retry:`
# The label is the only scene boundary a Ren'Py script states outright, so it
# is what addressee resolution scopes its dyad test to (see relationships.py).
LABEL_RE = re.compile(r'^label\s+(\.?\w+)\s*(?:\(.*\))?[^"]*:\s*$')
# screen definition header: `screen name(...):`
SCREEN_START_RE = re.compile(r'^screen\s+\w+.*:\s*$')
# The code before a literal that a screen draws: `text "..."`, a `tooltip "..."`
# later on the same line, or the other branch of `text "A" if x else "B"`.
SCREEN_TEXT_RE = re.compile(
    r'(?:^|\s)(?:text|textbutton|label|tooltip)\s*\(?\s*$'
    r'|^\s*(?:text|textbutton|label|tooltip)\b.*\belse\s*\(?\s*$'
)
# _("...") / _('...') translatable-marked strings (several can share a line);
# the trailing _( of __("...") matches too, covering the immediate form.
UNDERSCORE_RE = re.compile(r'_\(\s*(["\'])((?:(?!\1)[^\\]|\\.)*)\1\s*\)')

# renpy.input("prompt", ...) — a literal prompt is shown to the player but is
# not `_()`-marked, so it is invisible to every other pattern. (An already
# `_()`-wrapped prompt starts with `_(`, not a quote, and is not matched twice.)
INPUT_RE = re.compile(r'renpy\.input\(\s*(["\'])((?:(?!\1)[^\\]|\\.)*)\1')

# A comment or a string literal, wherever the scan meets one first.
_LITERAL_RE = re.compile(
    r'#[^\n]*|(?<!\w)(?P<prefix>[A-Za-z]{0,2})'
    r'(?:"""(?P<a>(?:[^\\]|\\.)*?)"""|\'\'\'(?P<b>(?:[^\\]|\\.)*?)\'\'\''
    r'|"(?P<c>(?:[^"\\]|\\.)*)"|\'(?P<d>(?:[^\'\\]|\\.)*)\')', re.S)
# Narrow on purpose: "Um...no", "w/e" and "$1.50" are things people text.
_ASSET_RE = re.compile(r'\w\.[a-z][a-z0-9]{1,4}$|^#[0-9a-fA-F]{3,8}$|^\w*_\w*$')

# tokens with no translatable content once vars/tags are stripped
_VAR_TAG_RE = re.compile(r'\[\[|\{\{|\[[^\]]+\]|\{[^}]+\}')


def has_translatable_content(txt):
    """False for pure-interpolation/markup strings like "[points]"."""
    return any(c.isalnum() for c in _VAR_TAG_RE.sub("", txt))

# Kinds the say filter cannot reach (see build_patch.py).
UI_KINDS = ("screen", "ui")

# Ren'Py keywords/commands that look like "speaker" but aren't
NON_SPEAKERS = {
    "scene", "show", "hide", "play", "stop", "queue", "pause",
    "call", "jump", "return", "menu", "label", "if", "elif",
    "else", "while", "for", "with", "window", "image", "screen",
    "init", "define", "default", "transform", "python", "translate",
    "voice", "nvl", "style", "$",
    "camera", "use", "add",
}


def string_literals(source):
    """Yield (start, end, raw text, prefix) for each string literal, skipping comments."""
    for m in _LITERAL_RE.finditer(source):
        if m.group("prefix") is not None:
            raw = next(g for g in m.group("a", "b", "c", "d") if g is not None)
            yield m.start(), m.end(), raw, m.group("prefix").lower()


def as_double_quoted(raw):
    """The text of any literal, spelled as it would be between double quotes, so one
    dictionary key serves a line whichever quotes its author used."""
    return re.sub(r'\\.|"', lambda m: {"\\'": "'", '"': '\\"'}.get(m.group(0), m.group(0)),
                  raw, flags=re.S)


def tidy(line):
    """Drop a trailing comment and respell single-quoted strings with double quotes."""
    if "#" not in line and "'" not in line:
        return line
    def one(m):
        if m.group("prefix") is None:
            return ""
        raw = m.group("d")
        return m.group(0) if raw is None else f'{m.group("prefix")}"{as_double_quoted(raw)}"'
    return _LITERAL_RE.sub(one, line)


def logical_lines(source):
    """Yield (line number, line), with each multi-line string folded onto one line.

    Follows Ren'Py's lexer: whitespace runs become one space, and a triple-quoted
    say is one line of dialogue per paragraph.
    """
    lines = source.split("\n")
    done = 0                    # physical lines already yielded
    for m in _LITERAL_RE.finditer(source):
        if m.group("prefix") is None:
            continue
        triple = m.group("a") if m.group("a") is not None else m.group("b")
        if triple is None and "\n" not in m.group(0):
            continue
        first = source.count("\n", 0, m.start())
        if first < done:
            continue            # shares a line with the previous folded string
        while done < first:
            yield done + 1, lines[done]
            done += 1
        before = source[source.rfind("\n", 0, m.start()) + 1:m.start()]
        stop = source.find("\n", m.end())
        after = source[m.end():stop if stop >= 0 else len(source)]
        if triple is None:
            raw = m.group("c") if m.group("c") is not None else m.group("d")
            parts = [(first, raw)]
        else:
            parts, at = [], first
            for part in re.split(r"(\n[ \t]*\n\s*)", triple):
                if part.strip():
                    lead = part[:len(part) - len(part.lstrip())]
                    parts.append((at + lead.count("\n"), part.strip()))
                at += part.count("\n")
        for at, raw in parts or [(first, "")]:
            text = as_double_quoted(re.sub(r"[ \n]+", " ", raw))
            yield at + 1, f'{before}"{text}"{after}'
        done = source.count("\n", 0, m.end()) + 1
    while done < len(lines):
        yield done + 1, lines[done]
        done += 1


def screen_texts(line):
    """Literals on one line that a screen statement draws."""
    code = line
    for start, end, raw, _ in string_literals(line):
        if SCREEN_TEXT_RE.search(code[:start]):
            yield as_double_quoted(raw) if line[end - 1] == "'" else raw
        code = code[:start] + "~" * (end - start) + code[end:]


def is_code_like(txt):
    """An asset path, colour or snake_case id: never shown to the player."""
    if " " in txt:
        return bool(re.match(r'^[^\n?!]*/[^\n?!]*\.\w{2,5}$', txt))
    return bool(_ASSET_RE.search(txt))


def call_strings(source, names, rejected=None):
    """-> {line number: [literal arguments]} of calls to the named functions.

    `rejected`, if a list, collects (line, text) of arguments left out as code.

    Scans the whole file, because an argument list often spans lines. Literals
    that sit next to each other are one string to Python, so they are joined.
    `_()` arguments (extracted by --screens anyway) and f-strings (no fixed
    text to look up) are left out.
    """
    out = {}
    literals = list(string_literals(source))
    inside = [(a, b) for a, b, _, _ in literals]
    blank = list(source)
    for a, b in inside:
        blank[a:b] = " " * (b - a)
    for m in re.finditer(r'#[^\n]*', "".join(blank)):
        blank[m.start():m.end()] = " " * (m.end() - m.start())
    code = "".join(blank)       # same offsets, no strings or comments: parens are real
    seen = set()
    for m in re.finditer(r'(?<![\w.])(?:\w+\.)*(?:' + "|".join(map(re.escape, names)) + r')\s*\(', code):
        if re.search(r'\b(?:def|class)\s+$', code[max(0, m.start() - 20):m.start()]):
            continue
        depth, end = 1, m.end()
        while end < len(code) and depth:
            depth += {"(": 1, ")": -1}.get(code[end], 0)
            end += 1
        joined = []             # [start, end, text]
        for a, b, raw, prefix in literals:
            if a < m.end() or b > end or a in seen:
                continue
            seen.add(a)
            if "f" in prefix or code[max(0, a - 20):a].rstrip()[-2:] == "_(":
                continue
            if joined and not source[joined[-1][1]:a].strip():
                joined[-1][1:] = [b, joined[-1][2] + raw]
            else:
                joined.append([a, b, raw])
        for a, _, raw in joined:
            if not has_translatable_content(raw):
                continue
            line = source.count("\n", 0, a) + 1
            if not is_code_like(raw):
                out.setdefault(line, []).append(raw)
            elif rejected is not None:
                rejected.append((line, raw))
    return out


# Say statements with no speaker of their own. `extend` continues whoever spoke
# last; it is filed as narration rather than guessing who that was.
VOICELESS = {"centered", "extend"}

# Text before the first quote of a say-shaped line: `who [attrs]` or nothing.
_SAY_PREFIX_RE = re.compile(r'^\s*(?:[\w@.-]+(?:\s+[\w@.-]+)*)?\s*$')


def source_files(src, recursive=False):
    """-> ([.rpy to read], [.rpy in subfolders left unread]). `tl` folders hold
    other languages' translations and are in neither."""
    nested = sorted(p for p in src.rglob("*.rpy")
                    if p.parent != src and "tl" not in p.relative_to(src).parts[:-1])
    top = sorted(src.glob("*.rpy"))
    return (top + nested, []) if recursive else (top, nested)


def extract(rpy_path: Path, screens=False, suspects=None, calls=(), rejected=None, name=None):
    """`name` is the path recorded as each entry's `file` (default: the bare name).
    `calls` names Python functions whose literal arguments are player text.
    `suspects`, if a list, collects (file, line, text) for lines shaped like
    dialogue that no pattern accepted — the extractor's blind spots. `rejected`,
    likewise, collects `calls` arguments left out because they look like code."""
    file_name = name or rpy_path.name
    out = []
    in_python_block = False
    python_indent = None
    in_screen_block = False
    screen_indent = None
    property_indent = None
    label = None
    source = rpy_path.read_text(encoding="utf-8", errors="replace")
    called, code_args = {}, []
    if calls:
        called = call_strings(source, calls, code_args)
    if rejected is not None:
        rejected.extend((file_name, ln, t) for ln, t in code_args)
    for lineno, line in logical_lines(source):
        stripped = line.lstrip()
        indent = len(line) - len(stripped)

        # _( "..." ) strings are translatable wherever they appear,
        # including python blocks and $ lines — scan before any skips.
        if screens and not stripped.startswith("#"):
            for m in (*UNDERSCORE_RE.finditer(line), *INPUT_RE.finditer(line)):
                txt = m.group(2)
                if txt.strip() and has_translatable_content(txt):
                    out.append({"text": txt, "speaker": "_ui",
                                "file": file_name, "line": lineno, "kind": "ui",
                                "label": label})

        # A folded string covers several physical lines, a triple-quoted one can
        # be split into several: take each call argument exactly once.
        for txt in [t for ln in sorted(called) if ln <= lineno for t in called.pop(ln)]:
            out.append({"text": txt, "speaker": "_ui",
                        "file": file_name, "line": lineno, "kind": "ui",
                        "label": label})

        line = tidy(line)
        stripped = line.lstrip()

        # Track python blocks (skip them)
        if in_python_block:
            if stripped == "" or indent > python_indent:
                continue
            in_python_block = False
        if re.match(r'^(init\s+(-?\d+\s+)?)?python(\s+\w+)?\s*:\s*$', stripped):
            in_python_block = True
            python_indent = indent
            continue
        if re.match(r'^\$\s', stripped):
            continue  # python one-liner
        if stripped.startswith("#"):
            continue  # comment

        # Track screen blocks: inside them, only literal screen-language
        # statements are translatable — say/menu/narrator regexes would
        # misread them, so never fall through.
        if screens:
            if in_screen_block:
                if stripped == "" or indent > screen_indent:
                    for txt in screen_texts(line):
                        if txt.strip() and has_translatable_content(txt):
                            out.append({"text": txt, "speaker": "_screen",
                                        "file": file_name, "line": lineno,
                                        "kind": "screen", "label": label})
                    continue
                in_screen_block = False
            if SCREEN_START_RE.match(stripped):
                in_screen_block = True
                screen_indent = indent
                continue

        if property_indent is not None:
            if stripped == "" or indent > property_indent:
                continue
            property_indent = None
        if PROPERTY_BLOCK_RE.match(stripped):
            property_indent = indent
            continue

        # label statement — records the scene a line belongs to. A label
        # runs until the next one (Ren'Py falls through), which is exactly
        # the span addressee resolution treats as one scene.
        m = LABEL_RE.match(stripped)
        if m:
            name = m.group(1)
            if name.startswith("."):
                # A local label belongs to its enclosing global one; on its
                # own `.retry` is not unique across the file.
                label = (label.split(".", 1)[0] + name) if label else name
            else:
                label = name
            continue

        # show text "..."
        m = SHOWTEXT_RE.match(line)
        if m:
            txt = m.group(2)
            if txt.strip():
                out.append({"text": txt, "speaker": "_text",
                            "file": file_name, "line": lineno, "kind": "text",
                            "label": label})
            continue

        # speaker "text"
        m = SAY_RE.match(line)
        if m:
            speaker = m.group(2).strip('"')
            txt = m.group(4)
            if speaker.split(".")[0] in NON_SPEAKERS and m.group(2)[0] != '"':
                pass  # fall through to narrator/menu checks
            else:
                if txt.strip():
                    voiceless = speaker in VOICELESS
                    out.append({"text": txt,
                                "speaker": "narrator" if voiceless else speaker,
                                "file": file_name, "line": lineno,
                                "kind": "narrator" if voiceless else "say",
                                "label": label})
                continue

        # menu choice
        m = MENU_RE.match(line)
        if m:
            txt = m.group(2)
            if txt.strip():
                out.append({"text": txt, "speaker": "_menu",
                            "file": file_name, "line": lineno, "kind": "menu",
                            "label": label})
            continue

        # narrator (bare string on its own line). Ren'Py lets a label's body sit at
        # the label's own indent, so column 0 counts once a label has opened.
        m = NARRATOR_RE.match(line)
        if m and (indent > 0 or label):
            txt = m.group(2)
            if txt.strip():
                out.append({"text": txt, "speaker": "narrator",
                            "file": file_name, "line": lineno, "kind": "narrator",
                            "label": label})
            continue

        if suspects is not None and '"' in stripped:
            first = stripped.split()[0]
            if first not in NON_SPEAKERS and _SAY_PREFIX_RE.match(line.split('"', 1)[0]):
                suspects.append((file_name, lineno, stripped))
    return stamp_label_cast(out)


def stamp_label_cast(entries):
    """Record each label's full speaking cast on its `say` lines.

    Computed here, over one file's complete output, because this is the last
    point at which the answer is knowable: `main()` deduplicates by text
    afterwards, and dedupe can only ever *remove* a speaker from a label — so a
    cast counted downstream can turn a three-party scene into an apparent
    two-party one, never the reverse. That is the dangerous direction, and it
    would resolve confidently to the wrong addressee.
    """
    # Keyed by label name within one file. Two scenes can only ever share a key
    # through a malformed script (a local `.retry` before any global label, so
    # its qualified name is bare), and the effect of a shared key is a UNION of
    # casts — which can turn a dyad into a multi-party refusal but never the
    # reverse. The collision over-refuses; it cannot mis-resolve.
    cast = {}
    for entry in entries:
        if entry["kind"] == "say" and entry["label"]:
            cast.setdefault(entry["label"], set()).add(entry["speaker"])
    for entry in entries:
        if entry["kind"] == "say" and entry["label"]:
            entry["label_cast"] = sorted(cast[entry["label"]])
    return entries


def load_profile(path):
    profile_path = Path(path)
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    return profile, profile_path.parent


def main():
    ap = argparse.ArgumentParser(description="Extract translatable strings from Ren'Py sources")
    ap.add_argument("--profile", help="profile.json (provides source_dir/strings_file defaults)")
    ap.add_argument("--src", help="directory containing .rpy files (overrides profile source_dir)")
    ap.add_argument("--out", help="output JSON path (overrides profile strings_file)")
    ap.add_argument("--no-dedupe", action="store_true",
                    help="keep every occurrence instead of deduplicating by text")
    ap.add_argument("--screens", action="store_true",
                    help="also extract screen-language strings (text/textbutton/"
                         "label/tooltip) and _()-wrapped strings")
    ap.add_argument("--recursive", action="store_true",
                    help="also read subfolders (profile: source_recursive); their files are "
                         "recorded as folder/name.rpy")
    ap.add_argument("--calls", default="",
                    help="comma-separated Python functions whose literal arguments the "
                         "player sees, e.g. new_message,add_reply (coverage_scan.py lists them)")
    args = ap.parse_args()
    recursive = args.recursive
    calls = [c.strip() for c in args.calls.split(",") if c.strip()]

    src = out = None
    if args.profile:
        profile, base = load_profile(args.profile)
        recursive = recursive or bool(profile.get("source_recursive"))
        if profile.get("source_dir"):
            src = base / profile["source_dir"]
        if profile.get("strings_file"):
            out = base / profile["strings_file"]
    if args.src:
        src = Path(args.src)
    if args.out:
        out = Path(args.out)
    if src is None or out is None:
        ap.error("need --src and --out, or a --profile providing source_dir and strings_file")
    if not src.is_dir():
        sys.exit(f"source dir not found: {src}")

    all_entries = []
    suspects, rejected = [], []
    files, nested = source_files(src, recursive)
    for rpy in files:
        name = rpy.relative_to(src).as_posix()
        entries = extract(rpy, screens=args.screens, suspects=suspects, calls=calls,
                          rejected=rejected, name=name)
        print(f"{name}: {len(entries)} strings")
        all_entries.extend(entries)
    # Off by default for projects that keep a folder tree next to flattened copies:
    # they would read every line twice. Never silent, though.
    if nested:
        print(f"\nWARNING: {len(nested)} .rpy file(s) in subfolders were NOT read "
              f"(e.g. {nested[0].relative_to(src).as_posix()}). Set "
              '"source_recursive": true in profile.json (or pass --recursive) and '
              "extract again.")

    if args.no_dedupe:
        result = all_entries
        print(f"\nTotal: {len(all_entries)} occurrences (dedupe disabled)")
    else:
        # Deduplicate by text but keep first occurrence for context
        seen = {}
        for e in all_entries:
            first = seen.setdefault(e["text"], e)
            # One shared translation serves every speaker of this text, so QA
            # must judge it against all of them, not just the first.
            if e["kind"] == "say" and e["speaker"] != first["speaker"]:
                also = first.setdefault("also_spoken_by", [])
                if e["speaker"] not in also:
                    also.append(e["speaker"])
            # "Yes" can be a line of dialogue AND a button. They are translated by
            # different mechanisms, so build_patch.py must know it is both.
            if (e["kind"] in UI_KINDS) != (first["kind"] in UI_KINDS):
                first["also_ui" if e["kind"] in UI_KINDS else "also_say"] = True
        result = list(seen.values())
        shared = sum(1 for e in result if e.get("also_spoken_by"))
        if shared:
            print(f"note: {shared} text(s) are spoken by more than one character "
                  "(see also_spoken_by); one translation must fit all of them")
        print(f"\nTotal: {len(all_entries)} occurrences, {len(result)} unique strings")

    skipped = out.with_name(out.stem + "_skipped.txt")
    if suspects or rejected or skipped.exists():
        write_text_atomic(skipped, "".join(
            [f"{f}:{ln}: {t}\n" for f, ln, t in suspects]
            + [f"{f}:{ln}: --calls argument that looks like code: {t}\n" for f, ln, t in rejected]))
    if suspects:
        print(f"\nWARNING: {len(suspects)} dialogue-shaped line(s) matched no pattern "
              "and were NOT extracted:")
        for f, ln, t in suspects[:10]:
            print(f"  {f}:{ln}: {t[:100]}")
        print(f"  full list, read it before translating: {skipped}")

    if rejected:
        print(f"note: {len(rejected)} --calls argument(s) look like code and were left out; "
              f"listed at the end of {skipped}")

    write_text_atomic(out, json.dumps(result, ensure_ascii=False, indent=2))
    print(f"Wrote {out}")
    print("These totals count what the extractor recognises, not everything the player "
          "sees: run coverage_scan.py next.")


if __name__ == "__main__":
    main()
