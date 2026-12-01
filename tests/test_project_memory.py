import concurrent.futures
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "plugins/lean-sdlc/skills/lean-sdlc/scripts"


class MemoryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "docs").mkdir()
        (self.root / "docs/PROJECT.md").touch()
        (self.root / "tasks.csv").touch()
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)

    def cli(self, name, *args, ok=True):
        p = subprocess.run([sys.executable, "-B", str(SCRIPTS / name), "--repo", str(self.root), *args],
                           text=True, capture_output=True)
        self.assertEqual(p.returncode == 0, ok, p.stderr)
        return p.stdout

    def event(self, *args, **kw):
        return self.cli("events.py", *args, **kw)

    def own(self, name, **metadata):
        path = self.root / "docs" / (name + ".md")
        path.write_text("~~~lean-rule\n" + json.dumps(metadata) + "\n~~~\nUse the tested boundary.\n")
        return path

    def test_rule_selection_and_drift(self):
        (self.root / "docs/PROJECT.md").write_text("Routed rules: enabled")
        self.own("db", id="db", applies=["resource:storage"], requires=["timeout"], supersedes=["old"])
        self.own("timeout", id="timeout", applies=["path:persistence/*"], anchors=["docs/PROJECT.md"])
        self.own("old", id="old", status="superseded", applies=["global"])
        def call(*args, **kw):
            return self.cli("rules.py", *args, **kw)
        self.assertEqual(call("select", "--path", "scripts/export.py"), "")
        rows = call("select", "--resource", "storage", "--path", "scripts/export.py").splitlines()
        self.assertEqual([x.split("\t")[0] for x in rows], ["timeout","db"])
        self.assertIn("timeout", call("select","--path","persistence/a.py"))
        call("audit")
        self.own("timeout", id="timeout", applies=["global"], requires=["db"])
        call("audit",ok=False)
        self.own("timeout", id="timeout", applies=["global"], anchors=["gone.py"])
        call("audit",ok=False)
        self.own("timeout", id="timeout", applies=["global"])
        self.own("duplicate", id="db", applies=["global"])
        call("audit",ok=False)
        (self.root / "docs/duplicate.md").write_text("[dead](missing.md)")
        call("audit",ok=False)

    def test_release_routes_are_auditable(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "rules.py"), "--repo",
                                 str(SCRIPTS.parents[4]), "audit"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("release-check", result.stdout)

    def test_fresh_reader_retrieves_scoped_approval_among_thousands(self):
        target = self.root / ".lean-events"
        target.mkdir()
        with (target / "events.jsonl").open("w") as stream:
            for n in range(5000):
                stream.write(json.dumps(dict(id=str(n), at="2026-01-01T10:00:00Z",
                    text="Other supplier observation", source="fixture:" + str(n))) + "\n")
        receipt = self.event("append", "Owner approved A05 for supplier review only, not fabrication",
                             "--source", "approval:17").strip()
        answer = self.event("history", "A05", "--details").splitlines()
        self.assertEqual(len(answer), 1)
        self.assertEqual(json.loads(answer[0])["id"], receipt)
        self.assertIn("review only", json.loads(answer[0])["text"])
        self.assertEqual(self.event("history","keycaps"), "")
        self.event("append", "Owner deferred printed keycaps until fit testing finishes", "--source", "decision:18")
        reason = json.loads(self.event("history","keycaps","--details"))
        self.assertIn("until fit testing finishes", reason["text"])
        self.assertEqual(reason["source"], "decision:18")

    def test_event_lifecycle(self):
        self.assertEqual(self.event("recent"), "")
        folder = self.root / ".lean-events"
        self.assertFalse(folder.exists())
        def append(n):
            return self.event("append", f"A05 quote {n}", "--source", f"mail:{n}").strip()
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            ids = list(pool.map(append, range(8)))
        self.assertEqual(append(0), ids[0])
        self.event("append", "Price withdrawn", "--corrects", ids[0], "--source", "mail:9")
        self.assertIn("[correction] Price withdrawn", self.event("history", "A05"))
        self.assertEqual(len(self.event("recent","--limit","2").splitlines()), 2)
        log = folder / "events.jsonl"
        self.assertEqual(len(log.read_text().splitlines()), 9)
        subprocess.run(["git","check-ignore","-q",str(log)], cwd=self.root, check=True)
        subprocess.run(["git","add","-f",str(log)],cwd=self.root,check=True)
        self.event("append","no leak","--source","x",ok=False)
        subprocess.run(["git","rm","--cached","-q",str(log)],cwd=self.root,check=True)
        with log.open("a") as out:
            out.write('{"broken":')
        before = log.read_bytes()
        self.event("append","new","--source","x",ok=False)
        self.assertEqual(log.read_bytes(), before)
