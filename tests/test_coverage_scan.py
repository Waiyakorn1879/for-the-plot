import json
import subprocess
import sys

from conftest import SCRIPTS_DIR

import coverage_scan


def test_scan_groups_what_extraction_missed(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "tl" / "french").mkdir(parents=True)
    (tmp_path / "tl" / "french" / "t.rpy").write_text('    a "Bonjour toi"\n', encoding="utf-8")
    (tmp_path / "sub" / "a.rpy").write_text(
        'label x:\n'
        '    a "Known \\"line\\"."\n'
        '    $ new_message("Where are you?")\n'
        '    $ note = "Dear diary"  # "a comment"\n'
        '    play sound "sfx/door slam.ogg"\n'
        '    $ flag = "ep1_done"\n'
        '    menu:\n        "Go home" [odd]:\n            pass\n        "Stay" (x=1):\n            pass\n'
        'default boxes = [("Tip", "Press start")]\n', encoding="utf-8")
    found, code_like = coverage_scan.scan(tmp_path, {'Known "line".'})
    got = {k: [t for _, _, t in v] for k, v in found.items()}
    assert got["call: new_message"] == ["Where are you?"]
    assert got["menu choice"] == ["Stay"]
    assert "Press start" in sum(got.values(), []) and "Dear diary" in sum(got.values(), [])
    everything = sum(got.values(), [])
    assert not {"a comment", "Bonjour toi", 'Known \\"line\\".'} & set(everything)
    assert {t for _, _, t in code_like} == {"sfx/door slam.ogg", "ep1_done"}


def test_cli_reports_and_always_exits_zero(tmp_path):
    (tmp_path / "decompiled").mkdir()
    (tmp_path / "decompiled" / "a.rpy").write_text('$ x = "Lost text"\n', encoding="utf-8")
    (tmp_path / "strings.json").write_text("[]", encoding="utf-8")
    (tmp_path / "profile.json").write_text(json.dumps({"language_id": "thai"}), encoding="utf-8")
    proc = subprocess.run([sys.executable, str(SCRIPTS_DIR / "coverage_scan.py"), "--profile",
                           str(tmp_path / "profile.json"), "--report", str(tmp_path / "coverage.txt")],
                          capture_output=True, text=True, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    assert "a.rpy:1: Lost text" in (tmp_path / "coverage.txt").read_text(encoding="utf-8")
