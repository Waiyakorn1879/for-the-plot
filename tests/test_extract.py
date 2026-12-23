import json
import subprocess
import sys

from conftest import FIXTURES, SCRIPTS_DIR

import extract_strings


def texts(entries, kind=None):
    return [e["text"] for e in entries if kind is None or e["kind"] == kind]


def run_cli(tmp_path, *args):
    out = tmp_path / "strings.json"
    subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "extract_strings.py"),
         "--src", str(FIXTURES), "--out", str(out), *args],
        check=True, capture_output=True, text=True,
    )
    return json.loads(out.read_text(encoding="utf-8"))


class TestMiniGameDefaults:
    """v1.0 behavior on dialog scripts — must never change."""

    def setup_method(self):
        self.entries = extract_strings.extract(FIXTURES / "mini_game.rpy")

    def test_total_occurrences(self):
        assert len(self.entries) == 11

    def test_kinds(self):
        kinds = [e["kind"] for e in self.entries]
        assert kinds.count("say") == 7
        assert kinds.count("narrator") == 1
        assert kinds.count("text") == 1
        assert kinds.count("menu") == 2

    def test_say_speakers(self):
        speakers = {e["speaker"] for e in self.entries if e["kind"] == "say"}
        assert speakers == {"hero", "partner"}

    def test_escaped_quotes_preserved(self):
        assert 'She said \\"hold the door\\" and left.' in texts(self.entries)

    def test_backslash_n_preserved_as_two_chars(self):
        assert "Maybe another day.\\nI should go." in texts(self.entries)
        assert "Maybe another day.\nI should go." not in texts(self.entries)

    def test_vars_and_tags_survive(self):
        assert "Hello there, [partner_name]!" in texts(self.entries, "say")
        assert "I'm {b}really{/b} glad you came." in texts(self.entries, "say")

    def test_menu_choices(self):
        assert texts(self.entries, "menu") == ["Order a coffee", "Leave the cafe"]

    def test_show_text(self):
        assert texts(self.entries, "text") == ["CHAPTER ONE"]

    def test_python_block_and_dollar_skipped(self):
        all_texts = texts(self.entries)
        assert not any("must not be extracted" in t for t in all_texts)

    def test_monologue_kept(self):
        assert "(She seems happier today.)" in texts(self.entries, "say")


class TestDedupe:
    def test_dedupe_default(self, tmp_path):
        entries = run_cli(tmp_path)
        all_texts = texts(entries)
        assert len(all_texts) == len(set(all_texts))
        assert all_texts.count("I'm {b}really{/b} glad you came.") == 1

    def test_no_dedupe(self, tmp_path):
        entries = run_cli(tmp_path, "--no-dedupe")
        assert texts(entries).count("I'm {b}really{/b} glad you came.") == 2


class TestScreensFixtureDefaults:
    """v1.0 quirk on screen files without --screens: bare text/tooltip lines
    look like say lines. Locked in so the default path never changes."""

    def setup_method(self):
        self.entries = extract_strings.extract(FIXTURES / "screens.rpy")

    def test_no_screen_or_ui_kinds(self):
        assert all(e["kind"] in ("say", "menu", "text", "narrator") for e in self.entries)

    def test_quirky_say_speakers(self):
        by_speaker = {}
        for e in self.entries:
            by_speaker.setdefault(e["speaker"], []).append(e["text"])
        assert by_speaker.get("text") == ["Affection level", "[affection_points]"]
        assert by_speaker.get("tooltip") == ["Go to the next scene"]
        assert by_speaker.get("hero") == ["Back to dialog."]

    def test_underscore_strings_not_extracted(self):
        assert "Pocket Cafe" not in texts(self.entries)
        assert "Saved to slot one" not in texts(self.entries)


class TestScreensMode:
    """--screens: screen-language and _() extraction (v1.1)."""

    def setup_method(self):
        self.entries = extract_strings.extract(FIXTURES / "screens.rpy", screens=True)

    def test_screen_kind_entries(self):
        screen_texts = texts(self.entries, "screen")
        assert screen_texts == ["Status", "Affection level", "Continue",
                                "Go to the next scene"]
        assert all(e["speaker"] == "_screen" for e in self.entries
                   if e["kind"] == "screen")

    def test_pure_interpolation_skipped(self):
        assert "[affection_points]" not in texts(self.entries, "screen")

    def test_empty_string_skipped(self):
        assert "" not in texts(self.entries)

    def test_ui_strings(self):
        ui_texts = texts(self.entries, "ui")
        assert sorted(ui_texts) == [
            "Overwrite?", "Pocket Cafe", "Saved to slot one",
            'She yelled, \\"Watch out for [enemy_name]!\\"',
            'Single quoted with "inner" quotes',
        ]
        assert all(e["speaker"] == "_ui" for e in self.entries if e["kind"] == "ui")

    def test_nested_escaped_quotes_in_underscore(self):
        # The audit example: tokens and escapes must survive extraction raw.
        nested = [t for t in texts(self.entries, "ui") if t.startswith("She yelled")]
        assert nested == ['She yelled, \\"Watch out for [enemy_name]!\\"']
        assert "[enemy_name]" in nested[0]

    def test_single_quoted_underscore_extracted(self):
        assert 'Single quoted with "inner" quotes' in texts(self.entries, "ui")

    def test_underscore_text_lines_not_double_counted_as_screen(self):
        screen_texts = texts(self.entries, "screen")
        assert not any("She yelled" in t for t in screen_texts)

    def test_say_outside_screen_still_extracted(self):
        assert texts(self.entries, "say") == ["Back to dialog."]

    def test_quirky_says_replaced_inside_screens(self):
        speakers = {e["speaker"] for e in self.entries}
        assert "text" not in speakers
        assert "tooltip" not in speakers

    def test_mini_game_unaffected_by_screens_flag(self):
        plain = extract_strings.extract(FIXTURES / "mini_game.rpy")
        flagged = extract_strings.extract(FIXTURES / "mini_game.rpy", screens=True)
        assert plain == flagged


class TestSayGrammar:
    """A say line that matches no pattern is never extracted — and QA never
    learns its speaker (the `a "Hi!" with dissolve` regression)."""

    SRC = (
        'label start:\n'
        '    a "Hi!" with dissolve\n'
        '    a happy "Attrs line."\n'
        '    a happy "Attrs and trailer." (what_size=20) nointeract with fade\n'
        '    "Narrated." with dissolve\n'
        '    a "No space."with dis08\n'
        '    play sound "boom.ogg"\n'
        '    e = Character("Eileen")\n'
        '    a "Broken" garbage here\n'
    )

    def run(self, tmp_path):
        f = tmp_path / "s.rpy"
        f.write_text(self.SRC, encoding="utf-8")
        suspects = []
        return extract_strings.extract(f, suspects=suspects), suspects

    def test_trailers_and_attributes_extracted(self, tmp_path):
        entries, _ = self.run(tmp_path)
        got = {(e["speaker"], e["text"]) for e in entries}
        assert ("a", "Hi!") in got
        assert ("a", "Attrs line.") in got
        assert ("a", "Attrs and trailer.") in got
        assert ("narrator", "Narrated.") in got
        assert ("a", "No space.") in got
        assert not any(t == "boom.ogg" for _, t in got)

    def test_unmatched_dialogue_shape_is_reported(self, tmp_path):
        _, suspects = self.run(tmp_path)
        assert [s[2] for s in suspects] == ['a "Broken" garbage here']

    def test_shared_text_records_all_speakers(self, tmp_path):
        (tmp_path / "s.rpy").write_text(
            'label x:\n    a "Hi!"\n    b "Hi!"\n', encoding="utf-8")
        out = tmp_path / "o.json"
        subprocess.run([sys.executable, str(SCRIPTS_DIR / "extract_strings.py"),
                        "--src", str(tmp_path), "--out", str(out)],
                       check=True, capture_output=True, text=True)
        (e,) = json.loads(out.read_text(encoding="utf-8"))
        assert e["speaker"] == "a" and e["also_spoken_by"] == ["b"]


def test_input_prompts_extracted_with_screens(tmp_path):
    f = tmp_path / "s.rpy"
    f.write_text('label a:\n'
                 '    $ mc = renpy.input("What is your name?", length=12)\n'
                 "    $ x = renpy.input('Pick a number')\n"
                 '    $ y = renpy.input(_("Already marked"))\n', encoding="utf-8")
    got = [(e["kind"], e["text"]) for e in extract_strings.extract(f, screens=True)]
    assert got == [("ui", "What is your name?"), ("ui", "Pick a number"), ("ui", "Already marked")]
    assert extract_strings.extract(f) == []


def test_malformed_with_trailer_cannot_blow_up(tmp_path):
    """`with` swallows the rest of the line, so it may appear once; a repeatable
    group made lines like this exponential."""
    import time
    f = tmp_path / "s.rpy"
    f.write_text('label x:\n    a "x"' + " with x" * 3000 + ' garbage"\n'
                 '    a "y"with' + " with" * 3000 + '"\n', encoding="utf-8")
    t = time.time()
    extract_strings.extract(f)
    assert time.time() - t < 2


def extract_src(tmp_path, src, **kw):
    f = tmp_path / "s.rpy"
    f.write_text(src, encoding="utf-8")
    return [(e["kind"], e["speaker"], e["text"]) for e in extract_strings.extract(f, **kw)]


def test_menu_choices_with_arguments(tmp_path):
    got = extract_src(tmp_path, 'label x:\n    menu:\n        "A" (x=1.0):\n            pass\n'
                                '        "B" (1, f(2)) if y:\n            pass\n'
                                '        "C"(m="+1"):\n            pass\n')
    assert [t for _, _, t in got] == ["A", "B", "C"]


def test_property_blocks_are_not_dialogue(tmp_path):
    got = extract_src(tmp_path, 'style a is b:\n    font "x.ttf"\n    color "#fff"\n\n'
                                'image logo:\n    "a/b.png"\n    pause 1.0\n'
                                'transform t(x=1):\n    "c.png"\n'
                                'label x:\n    idle "I am a character called idle."\n')
    assert got == [("say", "idle", "I am a character called idle.")]


def test_unindented_label_body_and_voiceless_say(tmp_path):
    """A label's body may sit at the label's own indent."""
    got = extract_src(tmp_path, '"stray"\nlabel x:\n"Narrated."\ncentered "Title."\nextend " More."\n')
    assert got == [("narrator", "narrator", t) for t in ("Narrated.", "Title.", " More.")]


def test_calls_extracts_literal_arguments(tmp_path):
    src = ('label x:\n'
           '    $ phone.new_message("Hi (you)", img="a/b.png", key="msg_one")  # new_message("no")\n'
           '    $ add_reply(\n        \'Don\\\'t "go"\',\n        next=new_message("In" "ner"))\n'
           '    $ new_message(f"Dynamic {v}")\n    $ other("Not this")\n    $ renew_message("Nor this")\n'
           'init python:\n    def new_message(t="Default"):\n        pass\n')
    got = extract_src(tmp_path, src, calls=["new_message", "add_reply"])
    assert got == [("ui", "_ui", t) for t in ("Hi (you)", 'Don\\\'t "go"', "Inner")]


def test_calls_keep_texting_style_and_report_what_they_drop(tmp_path):
    chat = ["Um...no", "w/e", "24/7", "Yes/No", "$1.50", "lol"]
    src = "".join(f'$ msg("{t}", "a/b.png", "msg_id")\n' for t in chat)
    rejected = []
    got = extract_src(tmp_path, src, calls=["msg"], rejected=rejected)
    assert [t for _, _, t in got] == chat
    assert {t for _, _, t in rejected} == {"a/b.png", "msg_id"}


def test_skipped_lines_nested_files_and_both_kinds_reported(tmp_path):
    src = tmp_path / "src"
    (src / "sub").mkdir(parents=True)
    (src / "sub" / "more.rpy").write_text('label y:\n    "Hidden."\n', encoding="utf-8")
    (src / "s.rpy").write_text(
        'label x:\n    a "Yes"\n' + '    a "Bad" junk here\n' * 12
        + 'screen q():\n    textbutton "Yes"\n', encoding="utf-8")
    out = tmp_path / "o.json"
    proc = subprocess.run([sys.executable, str(SCRIPTS_DIR / "extract_strings.py"), "--screens",
                           "--src", str(src), "--out", str(out)],
                          check=True, capture_output=True, text=True, encoding="utf-8")
    assert "1 .rpy file(s) in subfolders were NOT read" in proc.stdout
    assert len((tmp_path / "o_skipped.txt").read_text(encoding="utf-8").splitlines()) == 12
    (e,) = json.loads(out.read_text(encoding="utf-8"))
    assert e["kind"] == "say" and e["also_ui"] is True


def test_hand_written_say_forms(tmp_path):
    src = """label x(a=(1, 2)):   # comment
    e 'It\\'s "ok" #1'
    'Narrated'
    "Bob" "Named"
    ch.e "Dotted"
    e -sad "Minus"
    e "Args" (f(1, ")"), size=2)
    e "Comment" # e "no"
    e "Two
       lines"
    e \"\"\"First "para"
    wraps.

    Second.\"\"\"
    e "After"
    menu:
        "Slice" if d["a:b"]:
            pass
        'Choice' : # c
            pass
    show text 'Shown'
"""
    f = tmp_path / "s.rpy"
    f.write_text(src, encoding="utf-8")
    suspects = []
    entries = extract_strings.extract(f, suspects=suspects)
    assert [(e["line"], e["speaker"], e["text"]) for e in entries] == [
        (2, "e", 'It\'s \\"ok\\" #1'), (3, "narrator", "Narrated"), (4, "Bob", "Named"),
        (5, "ch.e", "Dotted"), (6, "e", "Minus"), (7, "e", "Args"), (8, "e", "Comment"),
        (9, "e", "Two lines"), (11, "e", 'First \\"para\\" wraps.'), (14, "e", "Second."),
        (15, "e", "After"), (17, "_menu", "Slice"), (19, "_menu", "Choice"), (21, "_text", "Shown")]
    assert {e["label"] for e in entries} == {"x"} and not suspects


def test_every_literal_a_screen_line_draws(tmp_path):
    got = extract_src(tmp_path, 'screen s():  # c\n'
                                '    textbutton "Go" action Show("other") tooltip "Tip"\n'
                                "    text 'Single'\n"
                                '    text ("On" if mode == "on_mode" else "Off") style "big"\n',
                      screens=True)
    assert [t for _, _, t in got] == ["Go", "Tip", "Single", "On", "Off"]


def test_folded_lines_keep_call_arguments_once(tmp_path):
    got = extract_src(tmp_path, 'label x:\n    $ msg("""One\n\n    two""", "Three")\n    e "Say"\n',
                      calls=["msg"])
    assert [t for _, _, t in got if t in ("Three", "Say")] == ["Three", "Say"]


def test_subfolders_are_read_only_when_asked(tmp_path):
    src = tmp_path / "src"
    for rel, line in (("a.rpy", "Top"), ("ch/a.rpy", "Nested"), ("tl/xx/a.rpy", "Other language")):
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_text(f'label x:\n    e "{line}"\n', encoding="utf-8")
    profile = tmp_path / "profile.json"

    def files(**extra):
        profile.write_text(json.dumps({"source_dir": "src", "strings_file": "s.json", **extra}),
                           encoding="utf-8")
        r = subprocess.run([sys.executable, extract_strings.__file__, "--profile", str(profile)],
                           capture_output=True, text=True, encoding="utf-8")
        got = json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))
        return [(e["file"], e["text"]) for e in got], "NOT read" in r.stdout
    assert files() == ([("a.rpy", "Top")], True)
    assert files(source_recursive=True) == ([("a.rpy", "Top"), ("ch/a.rpy", "Nested")], False)
