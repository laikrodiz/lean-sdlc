"""Append and retrieve private, sourced events in one initialized checkout."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

sys.dont_write_bytecode = True
from task_ledger import directory_lock, TaskError


def value(text):
    if not text.strip() or any(ord(c) < 32 for c in text):
        raise ValueError("use a nonempty single-line value")
    return text.strip()


def regular(path):
    if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError(f"unsafe memory path: {path.name}")


def records(path):
    regular(path)
    seen = set()
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            for n, line in enumerate(stream, 1):
                try:
                    row = json.loads(line)
                    if not line.endswith("\n") or not isinstance(row, dict):
                        raise ValueError
                    for k in ("id", "at", "text", "source"):
                        value(row[k])
                    if set(row) - {"id","at","text","source","occurred","corrects"}:
                        raise ValueError
                    for field in ("occurred","corrects"):
                        if field in row:
                            value(row[field])
                    if row["id"] in seen or ("corrects" in row and row["corrects"] not in seen):
                        raise ValueError
                    seen.add(row["id"])
                except (KeyError, AttributeError, TypeError, ValueError):
                    raise ValueError(f"invalid or incomplete event at line {n}; preserve and review the log") from None
                yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    modes = parser.add_subparsers(dest="action", required=True)
    append = modes.add_parser("append")
    append.add_argument("statement", type=value)
    append.add_argument("--source", required=True, type=value)
    append.add_argument("--corrects", type=value)
    append.add_argument("--occurred", type=value)
    for name in ("recent", "history"):
        mode = modes.add_parser(name)
        if name == "history":
            mode.add_argument("query", type=value)
        mode.add_argument("--limit", type=int, default=20)
        mode.add_argument("--details", action="store_true")
    args = parser.parse_args()
    root = args.repo.resolve()
    if not (root / "tasks.csv").is_file() or not (root / "docs/PROJECT.md").is_file():
        raise ValueError("select the initialized project root")
    folder = root / ".lean-events"
    if folder.is_symlink():
        raise ValueError("refusing redirected memory directory")
    path = folder / "events.jsonl"
    if args.action == "append":
        folder.mkdir(mode=0o700, exist_ok=True)
        lock = folder / ".lock"
        if lock.is_symlink():
            raise ValueError("refusing redirected lock")
        with directory_lock(lock):
            ignore = folder / ".gitignore"
            regular(ignore)
            if not ignore.exists():
                with ignore.open("x", encoding="utf-8") as stream:
                    stream.write("*\n")
            if ignore.read_text().strip() != "*":
                raise ValueError("private memory ignore rule changed; inspect before appending")
            if any((p / ".git").exists() for p in (root, *root.parents)):
                result = subprocess.run(["git", "check-ignore", "-q", "--", str(path)], cwd=root)
                if result.returncode:
                    raise ValueError("event log is tracked or not ignored; no event appended")
            rows = list(records(path))
            fields = {"text": args.statement, "source": args.source}
            if args.occurred:
                fields["occurred"] = args.occurred
            if args.corrects:
                if not any(r["id"] == args.corrects for r in rows):
                    raise ValueError("unknown correction target")
                fields["corrects"] = args.corrects
            for row in rows:
                if fields == {k:v for k,v in row.items() if k not in ("id","at")}:
                    print(row["id"])
                    return
            row = dict(id=uuid.uuid4().hex, at=datetime.now(timezone.utc).isoformat(timespec="seconds"), **fields)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            print(row["id"])
    else:
        if not 1 <= args.limit <= 200:
            raise ValueError("limit must be 1..200")
        rows = list(records(path))

        matched = {r["id"] for r in rows if args.action == "recent" or
                   any(args.query.casefold() in v.casefold() for v in r.values())}
        # Include the whole correction chain when either end matches.
        for r in reversed(rows):
            if r["id"] in matched and "corrects" in r:
                matched.add(r["corrects"])
        for r in rows:
            if r.get("corrects") in matched:
                matched.add(r["id"])
        corrected = {r.get("corrects") for r in rows}
        for r in [r for r in rows if r["id"] in matched][-args.limit:]:
            label = "[corrected] " if r["id"] in corrected else "[correction] " if "corrects" in r else ""
            print(json.dumps(r, ensure_ascii=False) if args.details else f"{r['at']}  {label}{r['text']}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TaskError) as exc:
        sys.exit(f"event log: {exc}")
