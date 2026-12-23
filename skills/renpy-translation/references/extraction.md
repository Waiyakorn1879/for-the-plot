# Phase 2: Extracting translatable strings

```
python extract_strings.py --src decompiled/ --out strings.json
# or, once the profile exists:
python extract_strings.py --profile profile.json --screens
# then, every time: what did extraction NOT see?
python coverage_scan.py --profile profile.json --report coverage.txt
```

Output: a JSON list of `{text, speaker, file, line, kind, label, label_cast}` where `kind` is:

- `say` — `speaker "text"` dialog lines
- `narrator` — bare quoted strings (narration), and `centered "..."` / `extend "..."`, which name no speaker
- `menu` — player choice captions (`"Choice text":`, with optional `(arguments)` and `if cond`)
- `text` — `show text "..."` on-screen text
- `screen` (with `--screens`) — literal `text`/`textbutton`/`label`/`tooltip` strings inside `screen` blocks (speaker `_screen`)
- `ui` (with `--screens`) — `_("...")`-wrapped strings anywhere, including python blocks and `$` lines, and literal `renpy.input("...")` prompts (speaker `_ui`). `--calls f,g` adds the literal arguments of those Python functions under the same kind

`label` is the enclosing Ren'Py label (or `null` outside any) — the script's own scene boundary. `label_cast` (on dialog lines) is every speaker code appearing in that label, recorded **before** deduplication, and it is what `relationships.py` reads to decide whether a scene has exactly two people in it. The two fields are separate because dedupe drops a line whose text appeared earlier: a character whose only line in a scene is "Yeah." leaves no trace in the corpus, and counting who is left would read a three-person scene as a two-person one. **Re-extract after upgrading from a pre-v1.5 project**, or that resolution tier is simply unavailable (the report will say so).

By default duplicates are removed by exact text (first occurrence kept for context) — correct for the runtime-filter patch, which is a one-to-one dict. Pass `--no-dedupe` when targeting native `translate` blocks.

**Use `--screens` when GUI text is in scope.** `screen`/`ui` strings can't be reached by the runtime say filter; `build_patch.py` routes them into a `translate <lang> strings:` file instead (see `patching.md`). Pure-interpolation literals like `"[points]"` and empty strings are skipped.

## What the extractor catches and misses

Catches: standard dialog, narration, menu choices, `show text`; with `--screens` also screen-language literals and `_()` strings. Skips: comments, `$` one-liners, `python:` blocks, `style` / `image` / `transform` blocks (fonts, colours, image paths), lines whose "speaker" is a Ren'Py keyword.

**Still misses (by design — verify per game):**

- Literals passed to Python functions (`new_message("...")`, `Achievement("id", "...")`) — name the functions with `--calls`; `coverage_scan.py` lists the candidates
- Strings built dynamically in Python (`renpy.say`, concatenation, `%`/`.format`, lists of chat messages) — these need the wrapper pattern in `custom-subsystems.md`
- `.rpy` files in subfolders of `source_dir`: read when the profile has `"source_recursive": true` (new projects do) or with `--recursive`, and recorded as `folder/name.rpy`; otherwise a `WARNING` gives the count. Leave it off if the folder also holds flattened copies, or every line is read twice
- Character name definitions (`define x = Character("Name")`)

After extraction, grep the sources for `renpy.say`, list-of-strings assignments, and the screens of any phone/computer/feed UI to estimate what a custom-subsystem pass would need. Decide with the user whether those are in scope **before** translating (see `custom-subsystems.md`).

## Sanity checks

- Compare per-file string counts against eyeballing the file — a file with dialog but 0 extracted strings means an unusual say format.
- Check `sorted({s["speaker"] for s in strings})` — this is also the input for building the profile's speaker table. Once the profile exists, `relationships.py --profile profile.json` lists any speaker code that still has no record.
- Check that labels came through: `len({(s["file"], s["label"]) for s in strings if s["label"]})` should look like the number of scenes in the game, not 0 or 1. Every `say` entry with a `label` should also carry a non-empty `label_cast`.
- Spot-check a few extracted strings against the source to confirm quotes/escapes survived (`\"` stays as the two characters `\"`).

## What the extractor tells you (v1.5.2)

- **Say grammar.** Attributes (`a happy "Hi"`) and trailers (`with dissolve`, `nointeract`, `id x`, `(args)`) are all accepted. A dialogue-shaped line that still matches nothing is counted in `WARNING: … NOT extracted` and listed in full in `<strings file>_skipped.txt` — read that file before translating; a skipped line is never seen by QA.
- **Shared texts.** Dedupe keeps one entry per text; if several characters say it, the entry carries `also_spoken_by`. One translation serves all of them, so the translator is told to write it neutrally when their genders differ (languages with gendered speech), and QA checks it against every speaker.

- **Spoken and drawn.** A text that is both dialogue and a button or phone message carries `also_ui` / `also_say`, and `build_patch.py` sends it to both mechanisms.

## Coverage audit

**Extractor totals are not coverage.** "N/N translated" counts what the extractor recognised. `coverage_scan.py` reads every string literal in every `.rpy`, subfolders included, and lists the ones missing from `strings.json`, grouped by how each is used. It is a triage list with noise in it, and a clean one still says nothing about text in images or built at runtime. On a real project five classes of text were found only late, each by a screenshot. Check these before translating, and never tell the user a subsystem is "100% translated" without an engine-level or visual check:

1. **Short strings.** Any filter that skips strings with fewer than two ASCII letters drops `I-`, `Penelope?`, `I'm [name].`. Keep them.
2. **Python-API strings.** Take the `call: NAME` groups from `coverage_scan.py`, decide which the player sees, and re-extract with `--calls NAME,NAME`. Translate them as a batch of their own with the surrounding lines and the contact, so pronouns resolve. They ship as `translate strings` entries, which Ren'Py applies to any whole string it draws (checked on 7.4.7, 8.0.2, 8.3.4 and 8.5.2). A string the game changes before drawing it does not match: see `render_lookup` in `patching.md`, then `custom-subsystems.md`.
3. **Screen data.** Tuples and lists of string literals in `default` / `define` that feed a `text` displayable (tutorial boxes). They appear in the scan as `default/define data` or `other python/screen data`.
4. **Engine-mutated text.** See `patching.md` (runtime-hook facts).
5. **Engine dump diff.** Dump the say statements a real run executes and diff against `strings.json`.

Then walk every screen reachable without playing (settings, save/load, history, gallery, phone apps, achievements, tutorials, credits). Put what is **not** covered into the delivered README, not only into chat.

Decompile from the `.rpa`, never from loose `.rpy` in the install: loose scripts can be stale (one said 1.4.18 while the archives were 1.5.18). If the game's bundled `unrpyc` crashes on screen files, use upstream `unrpyc`.
