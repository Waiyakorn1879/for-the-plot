"""progress.py: gated merge, restore, failures."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parent.parent / "skills" / "renpy-translation" / "scripts"
TH = "\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35"
TH2 = "\u0e25\u0e32\u0e01\u0e48\u0e2d\u0e19"


@pytest.fixture
def project(tmp_path):
    def write(name, data):
        (tmp_path / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    write("profile.json", {"language_id": "thai", "validation": {
        "target_script": "thai", "allow_identical": ["@handle"]}})
    write("strings.json", [{"text": t, "speaker": "a", "file": "s.rpy", "line": i, "kind": "say"}
                           for i, t in enumerate(["Hi", "Bye [mc]", "It\u2019s", "@handle", "100%% ok"])])
    return tmp_path


def run(base, *args, script="progress.py"):
    r = subprocess.run([sys.executable, str(SCRIPTS / script), args[0], "--profile",
                        str(base / "profile.json"), *args[1:]],
                       capture_output=True, text=True, encoding="utf-8")
    assert "Traceback" not in r.stderr, r.stderr
    return r


def merge(base, data, *flags):
    raw = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    (base / "batch.json").write_text(raw, encoding="utf-8-sig")
    return run(base, "merge", "--file", str(base / "batch.json"), *flags)


def store(base, name="translations.json"):
    return json.loads((base / name).read_text(encoding="utf-8"))


def test_merge_saves_what_passes_and_records_what_does_not(project):
    r = merge(project, {"Hi": TH, "Bye [mc]": TH, "It's": TH, "100%% ok": "100% " + TH,
                        "Nope": TH, "@handle": ""})
    assert r.returncode == 1
    # The straight apostrophe landed on the key strings.json has, not on a twin.
    assert store(project) == {"Hi": TH, "It\u2019s": TH}
    failed = store(project, "failures.json")
    assert failed["Bye [mc]"]["reason"] == "VAR:[mc]" and failed["Bye [mc]"]["answer"] == TH
    assert set(failed) == {"Bye [mc]", "100%% ok"} and "Nope" in r.stdout
    assert "2 string(s) left" in r.stdout       # @handle needs no translation

    assert merge(project, {"Bye [mc]": TH + " [mc]", "100%% ok": TH}).returncode == 1
    failed = store(project, "failures.json")
    assert set(failed) == {"100%% ok"} and failed["100%% ok"]["times"] == 2
    assert "1 string(s) attempted" in run(project, "failures").stdout


def test_old_batch_does_not_undo_a_correction(project):
    merge(project, {"Hi": TH})
    r = merge(project, {"Hi": TH2})
    assert r.returncode == 0 and "KEPT" in r.stdout and store(project)["Hi"] == TH
    assert merge(project, {"Hi": TH2}, "--overwrite").returncode == 0
    assert store(project)["Hi"] == TH2


def test_additions_back_up_once_a_day_replacements_always(project):
    baks = lambda: len(list(project.glob("translations.json.bak-*")))
    merge(project, {"Hi": TH})
    assert baks() == 0          # nothing to lose yet
    merge(project, {"It\u2019s": TH})
    merge(project, {"Bye [mc]": TH + "[mc]"})
    assert baks() == 1
    merge(project, {"Hi": TH2}, "--overwrite")
    assert baks() == 2


def test_restore_lists_restores_and_is_undoable(project):
    merge(project, {"Hi": TH})
    merge(project, {"Hi": TH2}, "--overwrite")
    listed = run(project, "restore").stdout
    bak, = project.glob("translations.json.bak-*")
    assert bak.name in listed and store(project)["Hi"] == TH2
    assert run(project, "restore", "--to", bak.name).returncode == 0
    assert store(project)["Hi"] == TH
    undo = next(p for p in project.glob("translations.json.bak-*") if p != bak)
    run(project, "restore", "--to", undo.name)
    assert store(project)["Hi"] == TH2


def test_restore_refuses_a_broken_or_unknown_backup(project):
    merge(project, {"Hi": TH})
    (project / "translations.json.bak-20260101-000000").write_text("{", encoding="utf-8")
    for name in ("translations.json.bak-20260101-000000", "nope"):
        assert run(project, "restore", "--to", name).returncode != 0
    assert store(project) == {"Hi": TH}


@pytest.mark.parametrize("bad", ["{", "3", '["a"]', '{"Hi": 3}', "[{}]", '[["Hi", "x"]]', "[[]]"])
def test_malformed_batch_is_a_message(project, bad):
    r = merge(project, bad)
    assert r.returncode == 1 and "batch.json" in r.stderr
    assert not (project / "translations.json").exists()


def test_same_key_twice_is_a_conflict(project):
    r = merge(project, '{"Hi": "%s", "Hi": "%s"}' % (TH, TH2))
    assert r.returncode == 1 and "CONFLICT" in r.stdout
    assert not (project / "translations.json").exists()


def test_forget_really_causes_a_new_translation(project):
    merge(project, {"Hi": TH, "It\u2019s": TH})
    memory = project / ".ftp" / "tm.json"
    sys.path.insert(0, str(SCRIPTS))
    import translation_memory as tm
    profile = json.loads((project / "profile.json").read_text(encoding="utf-8"))
    m = tm.open_tm(profile, project)
    m.import_progress({"Hi": TH, "It\u2019s": TH})
    m.save()
    assert run(project, "forget", "--source", "Hi", script="translation_memory.py").returncode == 0
    again = tm.open_tm(profile, project)
    again.import_progress(store(project))       # what the bulk translator does first
    assert again.lookup("Hi") is None and again.lookup("It\u2019s") is not None
    assert "Hi" not in store(project)
    assert run(project, "forget", "--source", "Hi", script="translation_memory.py").returncode != 0


def test_a_string_moved_to_allow_identical_stops_being_a_failure(project):
    assert merge(project, {"Hi": "Hi"}).returncode == 1
    assert "1 string(s) attempted" in run(project, "failures").stdout
    profile = json.loads((project / "profile.json").read_text(encoding="utf-8"))
    profile["validation"]["allow_identical"].append("Hi")
    (project / "profile.json").write_text(json.dumps(profile), encoding="utf-8")
    assert "0 string(s) attempted" in run(project, "failures").stdout
    merge(project, {"It\u2019s": TH})
    assert store(project, "failures.json") == {}
