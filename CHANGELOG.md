# Changelog

## 1.8.0

**Safe in-session work, undo, and a record of what failed.** Plus a round of fixes from field reports.

**Existing projects:** add `failures.json`, `batch*.json`, `*_skipped.txt` and `coverage*.txt` to `.gitignore` (all hold game text), and re-extract. Existing translations keep their keys; newly found strings show up as MISSING.

### New

- **`progress.py merge`** saves translations written in-session through the same checks as the bulk path. It backs up the store, matches keys to the spelling in `strings.json`, refuses unknown ones, and keeps an entry that is already translated differently unless told `--overwrite`.
- **`progress.py restore`** lists backups and puts one back. The current file is backed up first, so a restore can be undone.
- **`progress.py failures`** lists strings that were refused or never answered, with the reason. Bulk runs and merges both record to `failures.json`; an entry goes away once its string is translated.
- **`translation_memory.py forget --source "..."`** drops a line from the memory and the progress file, so it really is translated again.
- **`build_patch.py` reads its output back** and compares it with your translations before writing. On a mismatch it writes nothing.
- **Subfolders:** `"source_recursive": true` in the profile (or `extract_strings.py --recursive`) reads `.rpy` files in subfolders. New projects have it on; in existing ones it stays off, with a warning.
- **`validation.allow_identical` is now a full keep-in-original list**, for handles and staff credits: such strings are not reported MISSING, not sent to the bulk translator, and not changed by `render_lookup`.
- **`speaker_overrides.py merge` makes a backup**, and it and `edit_lines.py` now also check `%%`.

### Fixes and extraction

From field reports on two finished projects (about 20,000 and 26,500 strings). Extractor results were compared on both games' scripts, and generated patches were run on Ren'Py 7.4.7, 8.0.2, 8.3.4 and 8.5.2.

- **Extractor gaps closed.** Each one was silent, or lost in a long warning:
  - menu choices with arguments, `"Choice"(x=1):` and `"Choice" (1) if y:` (953 lines in one game, 323 in the other);
  - narration at column 0, under a label whose body is not indented (215 lines in one game);
  - `centered "..."` and `extend "..."`;
  - in hand-written scripts: single-quoted, triple-quoted and multi-line strings, quoted speaker names (`"Bob" "Hi"`), dotted speakers (`ch.e`), trailing comments, conditions containing a colon, and in screens a `tooltip` later on the line or the second half of `"A" if x else "B"`.
- **Font swap fixed.** On a first launch the target size was not applied, and players who switched back to the original language kept the target font (and, after a restart, its size). Fonts and sizes now follow the language in both directions. **Rebuild any patch whose profile has a `font` section.**
- **`[[you]` and `{{x}` are literal brackets**, no longer checked as a variable or a tag, so a correct translation of them passes.
- **A key containing a double space** also gets its single-space form: Ren'Py folds spaces in dialogue, so the original key never matched. The same goes for a needless escape such as `It\'s`.
- **`style`, `image` and `transform` blocks are skipped**, so `font "x.ttf"` is no longer read as a character called `font`.
- **`extract_strings.py --calls new_message,add_reply`** extracts the literal arguments of named Python functions (phone messages, achievements). They ship as `translate strings` entries.
- **New `coverage_scan.py`** lists every string literal in the sources that is not in `strings.json`, grouped by use. Extractor totals were never proof of coverage.
- **Skipped lines go to `<strings>_skipped.txt` in full** (the console shows ten).
- **Behaviour change: nameplates no longer rewrite `Character.name`.** Games that hash or compare names could break. Names are translated as each say line is built. A name the game draws itself now needs `render_lookup`; a name inside a sentence (`"Call [a.name]"`) stays in the original language. **Upgrading a patch players already use:** saves made with the old one can contain translated names (as dictionary keys, or in saved characters) that no longer match, so test an old save, or tell players to start fresh.
- **New profile key `render_lookup`** (off by default): looks up text as it is drawn, including ALL-CAPS forms.
- **A text that is both spoken and drawn** ("Yes" as a line and as a button) is now translated in both places. Before, only the first occurrence decided.
- **Two spellings of one UI string** no longer produce a duplicate `old`, which stops Ren'Py at launch.
- **`qa_check.py`:** `endings` rules report over-used sentence endings per speaker and in runs; `--context N` prints the neighbouring lines under each finding.
- **`init_project.py`** records the plugin version in `TRANSLATION.md`, so a project on an old version is noticed.
- **Docs:** save-folder safety for test runs, main-menu screenshot in the release checklist, rendering spike and pilot, engines with no text shaper, checking a reviewer's numbers, blanket register passes.
- Not yet tooling: a font builder for unshaped scripts, per-segment keys for tagged text, soft wrapping for fixed boxes, a smoke-driver template, batch scripts for an external translator.

## 1.7.0

**Style Rules Engine.** A style rule is defined once and enforced at both ends: the translation prompt tells the model, and QA checks the answer.

- **New `style_rules.py`** and profile key `style_rules` (see `references/qa.md`, *Style rules*). Each rule compiles into a `STYLE RULES` block in the user message (the system prompt stays static, so provider caching still works) and into a `style: <name>` QA rule.
- **`mode: standalone`** with `except_in`: a term forbidden as a word of its own but valid inside listed compounds. QA removes those exact compounds before matching, so no lookaround is needed. `mode: strict` is the default.
- **Scope by character attribute** (`speakers_where: {"gender": "female"}`) as well as by code; aliases included. A scoped rule appears in the prompt only for batches that contain its speakers.
- **Prompt-only rules** (`say` with no `forbid`) for guidance QA cannot check: emphasis markup, tone, idiom traps.
- **Stops on a malformed rule** in `qa_check.py` and `translate_api.py`. Additive: a project without `style_rules` behaves exactly as before.

## 1.6.5

From a field report on a finished 26,800-string project (a release-candidate patch whose first external tester crashed on loading a save).

- **Breaking: `build_patch.py` defaults to `--layout flat`** and writes `<out>/<lang>_patch/` (deploy to `game/<lang>_patch/`). Init code under `game/tl/<lang>/` loads late, and its store variables are missing after a save-load, so the config callbacks raise `NameError`. `--layout tl` keeps the old `<out>/tl/<lang>/`. **Upgrading a deployed patch: delete the old folder first**, or both load and crash on duplicate definitions.
- **New `references/release.md`** (packaging, upgrade path, credit and watermark, what never to publish). `verify-in-engine.md` gains the driver traps and an eight-step **release smoke checklist** led by "load a save".
- **Coverage audit** in `extraction.md`: short strings, Python-API strings, screen data, engine-mutated text, engine dump diff. Never claim a subsystem is fully translated without an engine-level or visual check.
- **Runtime-hook facts** in `patching.md`: `replace_text` receives segments between tags, engine text is unescaped, chain hooks, swallowed exceptions, first-launch language switch, main-menu credit, name data, baked-in image text.
- **`translating.md`** records the bulk-translator failure modes and the review loop. **`locales/thai.md`** adds unspaced line breaking, zero-width characters, `kerning`, PIL shaping.
- Not yet tooling (documented only): `extract_strings.py --calls`, segment-key emission in `build_patch.py`, a smoke-driver template, `softwrap`, a keep-English allow-list.

## 1.6.4

- **Eternum is the only showcased game.** Removed `examples/eternum-thai/lessons-learned.md`: it was a write-up of the earlier *Being a DIK* project, with that game's pronoun rules, numbers, cast and fonts, sitting inside the Eternum example. The README and the landing page now name Eternum alone, `references/locales/thai.md` quotes Eternum's font settings (Prompt Medium, `size_scale` 1.0, `text_size` 28) instead of BaDIK's, and the remaining game-name mentions in the references and the profile schema example are gone. Git history still holds the older files.
- **Chinese checks, measured and hardened.** Tested on 2,940 + 2,941 sentences of zh.wikipedia text served in both scripts (`/zh-cn/` and `/zh-tw/`, 10 articles) and on mutated copies of the same sentences:
  - New `zh dash` (`--`, `―`, a clause-final lone `—` / `–` become `——`; a range mark such as `秦岭—淮河` is left alone), `zh width` (full-width Latin/digits), and `zh scriptword` (Simplified forms that are also Traditional characters, listed only in the words where they are wrong: 然后, 这里, 一只猫, 干净, 吃面, 与, 气; review only, never rewritten by `--repair-variant`).
  - The half-width fix now also catches a mark after a closing bracket or quote (`”.` → `”。`), a mark before Latin or digits (`英语:The`), and a stray ` .`; smileys (`:)` `:D`) are left alone.
  - The spacing fix removes spaces next to a tag between Chinese characters.

- **Chinese fixer:** `orthography.py --write` now also removes a space that sits next to a tag between Chinese characters (`真正的{/i} 男朋友`) and converts a stray ` .` / ` !` after a Chinese character. Found by running a deliberately broken Simplified batch through the tools.
- **Worked example is now Eternum → Thai** (`examples/eternum-thai/`: trimmed profile, style guide, QA rules, lessons learned) in place of `examples/badik-thai/`. No game text. The BaDIK-specific character and pronoun write-ups were removed.
- **Chinese region vocabulary:** the translation prompt now names the region's words (Mainland 软件 / Taiwan 軟體 ...), and QA lists the other region's words as `zh region:...` for review (20 word pairs; off for Hong Kong with `zh_hk` or `"orthography": {"region": "hk"}`). Traditional prompts also state 《 》 for books and 〈 〉 for articles.

## 1.6.3

Structure for more languages. No behaviour change; every command and import keeps its name.

- **Locale files:** language-specific guidance now lives in `references/locales/` (an index, `thai.md`, `chinese.md`, `chinese-simplified.md`, `chinese-traditional.md`). `SKILL.md`, `PLAYBOOK.md` and the phase references keep one generic "read the locale file" instruction instead of a section per language, and `init_project.py` prints the files to read for the language it scaffolds. `references/chinese.md` moved to `references/locales/chinese.md`, and the Thai passages scattered through `qa.md`, `game-profile.md`, `patching.md` and `extraction.md` were consolidated into `thai.md`.
- **`scripts/langs/`:** each language's writing conventions is a module behind a small contract (documented in `langs/__init__.py`). Chinese moved to `langs/zh.py`; `orthography.py` stays the entry point, CLI and import, and dispatches. Adding a language touches its own module, its locale file and the registry, and no other script. A test registers a second, toy language to prove it.
- **`examples/mini-schinese/`:** a worked Chinese example (profile, style guide, QA rules) built on the synthetic test fixture, with no game text. A test runs it end to end.

## 1.6.2

Fixes from a review of the 1.6.1 tools. No data format changes. QA is stricter, so a project that passed before may now report issues that were always there.

- **`qa_check.py` judges speaker overrides.** `speaker_translations.json` was never read by QA, so an echoed or token-damaged override passed and shipped — and overrides win over the dictionary at runtime. Every override now gets the category-1 checks (reported as `OVERRIDE ...`), and register rules judge each speaker on their override when they have one.
- **`build_patch.py` does not ship an override that fails the gate.** It is dropped with a warning and the line falls back to the dictionary translation.
- **`punctuation.py --write` can no longer save an empty translation.** A softened result is held to the validity gate; entries that would fail are left alone and counted.
- **`translate_api.py`:** a transport error during the retry call no longer aborts the run and loses the batch's accepted lines. Lines the model left out or whose tokens changed are now counted in the summary (`MISSING`, `TOKEN`) instead of being skipped silently.
- **`qa_check.py` finds a key spelled the other way** (escaped quote, curly apostrophe), as `edit_lines.py` and `pair_audit.py` already did, instead of reporting it MISSING.
- **`edit_lines.py` exits 1 when an edit is REJECTED** (edits that pass are still applied), matching `speaker_overrides.py merge`.
- **`find_twins.py` also checks the speaker overrides file.**
- **`build_patch.py` emits each key under the other apostrophe spelling too** (`It’s` / `It's`), for the dictionary and for speaker overrides. The runtime filter matches exactly, so a key typed with the wrong apostrophe used to leave that line in English. A spelling that is already a key of its own is never overwritten; the dict file gains one extra block and is otherwise unchanged.
- **Chinese targets** (`orthography.py`, `references/chinese.md`): the translation prompt states the conventions (one script, full-width punctuation, `……`, no inter-character spaces, ASCII tokens) and QA checks the same list. `orthography.py --write` fixes punctuation, ellipses and spacing; a Simplified/Traditional leak is reported, never converted. A leak is a hard issue only when the profile names the variant (new `schinese` / `tchinese` scaffolds do); on existing projects everything is a review flag. Turn off with `"orthography": false`.
- **The Chinese script is asked for and locked.** The assistant asks the user Simplified or Traditional before scaffolding (SKILL.md, PLAYBOOK §2a). `init_project.py` refuses a generic `chinese` / `zh` id without `--variant` and creates nothing; `translate_api.py` stops before writing text if the script is unknown or the language id and `orthography.variant` disagree; `qa_check.py` stops on a disagreement. Existing projects with a generic `chinese` id keep working for QA and must name the script before the next bulk run.
- **`translate_api.py --repair-variant`** repairs a Simplified/Traditional leak: the flagged lines go back to the model with the wrong characters named, and an answer is saved only if it passes the translation gate, no longer leaks, and keeps the line's length. Dry-run by default; `--write` backs up first.
- **Chinese targets, smaller changes:** the "short?" flag uses a 0.10 ratio (Chinese is far shorter than English); the exclamation policy handles `！`; a thought wrapped in full-width `（ ）` is recognised; `zh_cn`-style language ids are known.
- **`qa_check.py`'s untranslated-word flag ignores words inside tokens** (`[partner_name]` was reported as `roman:partner,name`).
- **`translate_api.py` backs up the progress file** before the first write of a run that changes it (`translations.json.bak-<timestamp>`; `--no-backup` to skip). A run with nothing to do makes no backup.
- **Scaffolded `.gitignore` now excludes `speaker_translations.json`, its todo file and `*.bak-*`.** All three hold game text and were not covered. Existing projects: add those three lines by hand.
- **`qa_check.py`** reports a missing strings or translations file with a message instead of a traceback.
- **CI:** Python 3.8 is now tested (the docs always claimed it), plus an advisory Windows job.
- **Docs:** PLAYBOOK §5 lists backups as implemented; this changelog is backfilled to 1.0.0.

## 1.6.1

Tooling from a second full-game (Thai) translation. No data format changes; every new key is optional.

- **Extractor:** accepts `"text"with dis08` (no space before `with`) — those lines were silently skipped, so re-extracting may yield more lines than before. The say-trailer regex is also linear now; a malformed line with many `with` words could previously hang it.
- **`edit_lines.py`:** fix specific lines by `file:line` with regex jobs. Dry-run by default, backup on `--write`, same validity gate as `speaker_overrides.py merge`, warns when a dictionary entry is shared with lines you are not editing.
- **`find_twins.py`:** dictionary keys that differ only by an escaped quote or a curly apostrophe yet translate differently (exit 1).
- **`pair_audit.py`:** register leaks inside two-speaker conversation runs; pairs are declared in `qa_rules.json`. A review list; it never feeds addressee resolution.
- **`punctuation.py`:** opt-in exclamation-mark policy (`punctuation.exclamation` in the profile) with an informational QA counter.
- **`thai_text.py`** and `mask_tokens` in `validation.py`: safe Thai word replacement that cannot touch variables, tags or escapes.
- **`build_patch.py`:** `font.text_size` is a one-time default that respects the player's own size choice.
- **Docs:** `references/verify-in-engine.md` — test-copy recipe, `APPDATA` redirect, install sanity check.

## 1.6.0

- **Terminology Dictionary** (`terminology.py`): a term lifecycle from DISCOVERED to ENFORCED, an exact word-bounded matcher that refuses equal-priority ties, a preflight report, a sweep for candidate terms, and migration from `keep_untranslated`.
- ENFORCED terms are checked by the shared validity gate at every point: bulk save, Translation Memory read, and QA category 1. The retry names each violation per line.
- **`speaker_overrides.py`:** per-speaker translations for texts said by both genders (`todo` / `merge` / `status`).

## 1.5.2

- **`replay_vars.py`:** finds variables a gallery replay would crash on and writes a `store_defaults` skeleton.
- **Extractor:** all Ren'Py say forms (attributes, `with` / `nointeract` / `id` / argument trailers), `renpy.input` prompts, a warning for dialogue-shaped lines it skips, and `also_spoken_by` on deduplicated texts.
- **Thai gender-aware speech** in the prompt and in QA: male/female particles enforced, unisex for unknown speakers, extras and mixed-gender shared lines. QA judges a shared text against every speaker.
- **Profile-driven runtime hooks** in the patch: replay safety net, nameplate patterns, input sync, text size.
- **`build_patch.py`** warns when a generated file was edited by hand.

## 1.5.1

Hardening from an outside architecture review.

- **TAGNEST:** a close tag that does not match the innermost open tag is refused by the shared gate (bulk save, retry, QA category 1, TM read). The tag count is unchanged by such an error, so token parity could not see it.
- **Prompt boundary:** the system prompt states that input is data, not instructions.
- **Reply parser** prefers the array that looks like a batch reply over the first array of any shape.

## 1.5.0

- **Relationship Dictionary** (`relationships.py`): resolves who each line is spoken to from named evidence only: a declared scope, a name in vocative position, or a scene label with exactly two speakers. Everything else is reported unresolved with a reason; there is deliberately no "who spoke nearby" tier.
- Resolved addressees feed the translation prompt, the Translation Memory variant key, and category-3 QA rules.

## 1.4.0

- **`init_project.py`:** scaffolds the project folder beside the game, including `TRANSLATION.md` as the single always-loaded instruction file with `CLAUDE.md` / `AGENTS.md` / `GEMINI.md` stubs pointing at it.
- **Character Dictionary:** `profile.json` -> `speakers` carries register, forbidden/required vocabulary, examples, a monologue override and per-relationship pronouns. Each record becomes both a persona card in the prompt and a QA rule.
- **DeepSeek provider preset**, thinking mode off by default. Empty replies are diagnosed with their real cause, retried once at a raised token budget, and never saved.
- **Fixes:** stderr is UTF-8 on every script; `alias_of` now resolves in the Translation Memory context and in hand-written QA rules.

## 1.3.0

- **Contextual Translation Memory:** one source text can hold a default translation plus speaker-aware variants, selected deterministically. Version 1 memory files migrate on load.

## 1.2.0

- **Translation Memory** (`translation_memory.py`): a persistent source-to-translation cache consulted before every model call, with `stats` / `export` / `import` / `clean`. A re-run makes no model calls; a game update translates only the new lines.

## 1.1.2

- The assistant always asks which translation method to use (in-session, API key, or agent) before translating.

## 1.1.1

- Reply parsing survives ANSI codes, banners, code fences and trailing chatter.
- `claude-cli` provider: per-call timeout, neutral working directory, feature detection.
- `_()` extraction matches single-quoted strings; the `old` side of `translate strings` blocks is decoded and re-encoded so nested quotes and backslashes match.

## 1.1.0

- **GUI strings:** `extract_strings.py --screens` and a native `translate <language> strings:` file in the patch.
- **Providers:** Gemini, Anthropic and headless Claude Code CLI.
- Test suite and CI.

## 1.0.0

- First release: the Ren'Py translation workflow (decompile, extract, profile, translate, QA, runtime-filter patch) as a Claude Code plugin.
