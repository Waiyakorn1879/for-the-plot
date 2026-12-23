"""Safe writes to the translation store: merge a batch, undo a change, see what failed.

  python progress.py merge    --profile profile.json --file batch.json [--overwrite]
  python progress.py restore  --profile profile.json [--to BACKUP]
  python progress.py failures --profile profile.json

merge     is how translations written in conversation or by hand enter the store.
          The file is {"source": "translation"}, or [{"text": ..., "tr": ...}]. Every
          line passes the same gate as bulk output; what passes is saved, what does
          not is listed, recorded in failures.json, and makes the exit status 1. An
          entry that is already translated differently is KEPT unless --overwrite, so
          merging an old batch file again cannot undo later corrections.
restore   without --to lists the backups of the dictionary and the speaker overrides.
          With --to it puts one back; the current file is backed up first, so a
          restore can itself be undone.
failures  lists strings that were attempted and are still untranslated, by reason.
          Nothing needs clearing: an entry goes away once its string is translated.
"""
import argparse
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

from validation import (FAILURES_FILE, REASONS, backup_file, configure_console, gate,
                        load_failures, norm_key, update_failures, validation_policy,
                        write_text_atomic)

_STAMP_RE = re.compile(r"\.bak-(\d{8}-\d{6})(?:-(\d+))?$")


def _load(args):
    pp = Path(args.profile)
    return json.loads(pp.read_text(encoding="utf-8")), pp.parent


def _store(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def read_batch(path):
    """-> [(source, translation)], blanks dropped. Exits with a message if malformed."""
    if not path.is_file():
        sys.exit(f"batch file not found: {path}")
    try:
        # Pairs, not a dict: a key written twice must not silently lose one version.
        data = json.loads(path.read_text(encoding="utf-8-sig"),
                          object_pairs_hook=lambda pairs: pairs)
    except ValueError as e:
        sys.exit(f"{path.name} is not valid JSON: {e}")
    rows = data
    if isinstance(data, list) and data and all(
            isinstance(r, list) and all(isinstance(x, tuple) for x in r) for r in data):          # a list of objects
        rows = [(dict(r).get("text"), dict(r).get("tr")) for r in data]
    if not isinstance(rows, list) or not all(isinstance(r, tuple) and isinstance(r[0], str)
               and isinstance(r[1], (str, type(None))) for r in rows):
        sys.exit(f'{path.name} must be {{"source": "translation"}} or '
                 f'[{{"text": "source", "tr": "translation"}}]')
    return [(s, t) for s, t in rows if t and t.strip()]


def plan(rows, progress, sources, policy, overwrite=False, allow_unknown=False):
    """-> (changes {key: tr}, kept [key], failures {key: (reason, tr)}, unknown [key])."""
    find = {norm_key(k): k for k in (*sources, *progress)}   # the store's spelling wins
    seen, changes, kept, failed, unknown = {}, {}, [], {}, []
    for source, tr in rows:
        key = source if source in progress else find.get(norm_key(source))
        if key is None:
            if not allow_unknown:
                unknown.append(source)
                continue
            key = source
        if seen.setdefault(key, tr) != tr:
            changes.pop(key, None)
            failed[key] = ("CONFLICT", tr)
            continue
        if progress.get(key) == tr or key in failed:
            continue
        reason = gate(key, tr, policy)
        if reason:
            failed[key] = (reason, tr)
        elif progress.get(key, "").strip() and not overwrite:
            kept.append(key)
        else:
            changes[key] = tr
    return changes, kept, failed, unknown


def cmd_merge(args):
    profile, base = _load(args)
    path = base / profile.get("progress_file", "translations.json")
    strings_path = base / profile.get("strings_file", "strings.json")
    if not strings_path.is_file():
        sys.exit(f"strings file not found: {strings_path} (run extract_strings.py first)")
    sources = {e["text"] for e in json.loads(strings_path.read_text(encoding="utf-8"))}
    progress = _store(path)
    policy = validation_policy(profile, base)
    changes, kept, failed, unknown = plan(read_batch(Path(args.file)), progress, sources,
                                          policy, args.overwrite, args.allow_unknown)

    if changes:
        # Replacing entries loses work, so it always leaves a copy. Adding does not:
        # one copy a day is enough, or a 400-batch project would keep 400 of them.
        replaced = any(progress.get(k, "").strip() for k in changes)
        today = f"{path.name}.bak-{time.strftime('%Y%m%d')}-*"
        if path.is_file() and (replaced or not any(path.parent.glob(today))):
            print(f"Backup: {backup_file(path).name}")
        progress.update(changes)
        write_text_atomic(path, json.dumps(progress, ensure_ascii=False, indent=2))
    update_failures(base / FAILURES_FILE, failed, {*progress, *policy["allow_identical"]})

    for key, (reason, tr) in failed.items():
        print(f"  REJECTED [{reason}] {key[:60]!r} -> {tr[:60]!r}")
    if any(r in ("ECHO", "SCRIPT") for r, _ in failed.values()):
        print("  (a line that must stay as it is belongs in profile validation.allow_identical)")
    for key in unknown:
        print(f"  UNKNOWN  {key[:60]!r} is not in {strings_path.name} (--allow-unknown to add it)")
    for key in kept[:10]:
        print(f"  KEPT     {key[:60]!r} is already translated differently (--overwrite to replace)")
    have = {norm_key(k) for k in (*progress, *policy["allow_identical"])}
    left = sum(1 for s in sources if norm_key(s) not in have)
    print(f"saved {len(changes)}, rejected {len(failed) + len(unknown)}, kept {len(kept)}; "
          f"{left} string(s) left to translate")
    sys.exit(1 if failed or unknown else 0)


def backups(base, profile):
    """-> [(stamp, backup path, store path)], newest first."""
    out = []
    for name in (profile.get("progress_file", "translations.json"),
                 profile.get("speaker_translations_file", "speaker_translations.json")):
        store = base / name
        for p in store.parent.glob(store.name + ".bak-*"):
            m = _STAMP_RE.search(p.name)
            if m:       # from the name: the copy keeps the original's modified time
                out.append(((m.group(1), int(m.group(2) or 1)), p, store))
    return sorted(out, key=lambda row: row[0], reverse=True)


def cmd_restore(args):
    profile, base = _load(args)
    found = backups(base, profile)
    if not args.to:
        for _, p, store in found:
            try:
                n = f"{len(json.loads(p.read_text(encoding='utf-8')))} entries"
            except ValueError:
                n = "NOT READABLE"
            print(f"  {p.name}  {n}  (now {len(_store(store))})")
        print(f"{len(found)} backup(s); put one back with --to NAME")
        return
    match = [(p, store) for _, p, store in found if p.name == Path(args.to).name]
    if not match:
        sys.exit(f"no backup called {Path(args.to).name}; run restore without --to to list them")
    source, store = match[0]
    text = source.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except ValueError as e:
        sys.exit(f"{source.name} is not valid JSON, nothing changed: {e}")
    if not isinstance(data, dict):
        sys.exit(f"{source.name} is not a translation store, nothing changed")
    if store.is_file():
        print(f"Backup of the current file: {backup_file(store).name}")
    write_text_atomic(store, text)
    print(f"restored {store.name} from {source.name} ({len(data)} entries)")


def cmd_failures(args):
    profile, base = _load(args)
    done = {*_store(base / profile.get("progress_file", "translations.json")),
            *validation_policy(profile, base)["allow_identical"]}
    groups = defaultdict(list)
    for text, f in load_failures(base / FAILURES_FILE).items():
        if text not in done:
            groups[f["reason"].split(":")[0]].append((text, f))
    for reason, rows in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        why = REASONS.get(reason) or "changed a variable, tag, escape or %%"
        print(f"[{reason}] {len(rows)}  {why}")
        for text, f in rows if args.all else rows[:10]:
            print(f"  x{f['times']}  [{f['reason']}] {text[:70]!r} -> {(f.get('answer') or f.get('detail') or '')[:70]!r}")
        if len(rows) > 10 and not args.all:
            print(f"  ... {len(rows) - 10} more (--all)")
    print(f"{sum(map(len, groups.values()))} string(s) attempted and still untranslated")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("merge", cmd_merge), ("restore", cmd_restore), ("failures", cmd_failures)):
        p = sub.add_parser(name)
        p.add_argument("--profile", required=True)
        p.set_defaults(fn=fn)
        if name == "merge":
            p.add_argument("--file", required=True, help="the batch, as JSON")
            p.add_argument("--overwrite", action="store_true",
                           help="replace entries that are already translated differently")
            p.add_argument("--allow-unknown", action="store_true",
                           help="also save keys that are not in strings.json")
        elif name == "restore":
            p.add_argument("--to", help="name of the backup to put back")
        else:
            p.add_argument("--all", action="store_true", help="list every string")
    args = ap.parse_args()
    configure_console()
    args.fn(args)


if __name__ == "__main__":
    main()
