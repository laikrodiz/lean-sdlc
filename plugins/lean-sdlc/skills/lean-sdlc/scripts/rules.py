"""Resolve project rules from Markdown owners. Never write an index."""
import argparse
from fnmatch import fnmatchcase
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

FIELDS = {"id", "status", "applies", "requires", "anchors", "supersedes"}


def local(root, path):
    return path.resolve().is_relative_to(root)


def markdown(text):
    """Yield rule metadata and prose; ignore examples inside other fences."""
    fence = None
    data = None
    for line_no, line in enumerate(text.splitlines(), 1):
        m = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if fence:
            if m and m[1][0] == fence[0] and len(m[1]) >= len(fence) and not m[2].strip():
                if data is not None:
                    yield start, json.loads("\n".join(data)), None
                fence = data = None
            elif data is not None:
                data.append(line)
        elif m:
            fence = m[1]
            data = [] if m[2].strip() == "lean-rule" else None
            start = line_no
        else:
            yield line_no, None, line
    if data is not None:
        raise ValueError("unclosed lean-rule fence")


def read_rules(root, audit):
    docs = root / "docs"
    if not (docs / "PROJECT.md").is_file() or not local(root, docs):
        raise ValueError("select the initialized project root")
    records = {}
    for path in sorted(docs.rglob("*.md")):
        if not local(root, path):
            raise ValueError(f"redirected document: {path.name}")
        location = path.relative_to(root)
        for n, data, prose in markdown(path.read_text(encoding="utf-8")):
            where = f"{location}:{n}"
            if prose is not None:
                if audit:
                    for m in re.finditer(r"\[[^\]]+\]\((?:<([^>]+)>|([^\s)]+))\)", prose):
                        url = urlsplit(m[1] or m[2])
                        if url.scheme or url.netloc or not url.path:
                            continue
                        target = path.parent / unquote(url.path)
                        if not local(root,target) or not target.exists():
                            raise ValueError(f"{where}: broken local link: {url.path}")
                continue
            if not isinstance(data, dict) or set(data) - FIELDS:
                raise ValueError(f"{where}: invalid rule fields")
            name = data.get("id")
            if not isinstance(name,str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*",name) or name in records:
                raise ValueError(f"{where}: invalid or duplicate rule id: {name}")
            for key in ("requires","anchors","applies","supersedes"):
                values = data.setdefault(key, [])
                if not isinstance(values,list) or not all(isinstance(s,str) and s.strip() for s in values):
                    raise ValueError(f"{where}: invalid {key}")
            if data.setdefault("status","active") not in ("active","superseded"):
                raise ValueError(f"{where}: invalid status")
            if not data["applies"] or any(not re.fullmatch(r"global|(?:action|resource|path):\S+",s) for s in data["applies"]):
                raise ValueError(f"{where}: missing or invalid applicability")
            data["where"] = where
            records[name] = data
    if audit and records and "routed rules: enabled" not in (docs / "PROJECT.md").read_text(encoding="utf-8").lower():
        raise ValueError("PROJECT must signal Routed rules: enabled")
    for name,r in records.items():
        for other in r["supersedes"]:
            if other not in records or records[other]["status"] != "superseded" or other == name:
                raise ValueError(f"{name}: invalid superseded rule {other}")
        if r["status"] == "active":
            for dep in r["requires"]:
                if dep not in records or records[dep]["status"] != "active":
                    raise ValueError(f"{name}: missing or retired requirement {dep}")
            for a in r["anchors"]:
                if Path(a).is_absolute() or not local(root,root/a) or not (root/a).is_file():
                    raise ValueError(f"{name}: invalid anchor {a}")
    return records


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, default=Path.cwd())
    p.add_argument("command",choices=["select","audit"])
    for key in ("action","resource","path"):
        p.add_argument("--"+key,action="append",default=[])
    args=p.parse_args()
    audit=args.command=="audit"
    records=read_rules(args.repo.resolve(),audit)
    terms={"global", *("action:"+s for s in args.action), *("resource:"+s for s in args.resource)}
    seen=set()
    result=[]
    def visit(name,stack):
        if name in stack:
            raise ValueError(f"cyclic Requires: {name}")
        if name in seen:
            return
        for dep in records[name]["requires"]:
            visit(dep,stack | {name})
        seen.add(name)
        result.append(name)
    for name,r in records.items():
        if r["status"] != "active":
            continue
        if audit or terms.intersection(r["applies"]) or set(args.path).intersection(r["anchors"]) or any(
            fnmatchcase(path, t[5:]) for t in r["applies"] if t.startswith("path:") for path in args.path
        ):
            visit(name,set())
    for name in result:
        print(f"{name}\t{records[name]['where']}")


if __name__ == "__main__":
    try:
        main()
    except (OSError,ValueError) as exc:
        sys.exit(f"project rules: {exc}")
