from __future__ import annotations

import csv
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins/lean-sdlc/skills/lean-sdlc/scripts"
SESSION_STATE = SCRIPTS / "session_state.py"
SPAWN_GUARD = SCRIPTS / "spawn_guard.py"
VERSION_ADVISORY = SCRIPTS / "version_advisory.py"


def load_version_advisory():
    spec = importlib.util.spec_from_file_location("version_advisory", VERSION_ADVISORY)
    if spec is None or spec.loader is None:
        raise AssertionError("cannot load version advisory")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VERSION = load_version_advisory()


def run_script(
    script: Path,
    event: dict[str, object] | None = None,
    *,
    codex_home: Path,
    arguments: tuple[str, ...] = (),
    cwd: Path | None = None,
    session_id: str | None = None,
) -> subprocess.CompletedProcess[str]:
    environment = {
        **os.environ,
        "CODEX_HOME": str(codex_home),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if session_id is None:
        environment.pop("CODEX_SESSION_ID", None)
    else:
        environment["CODEX_SESSION_ID"] = session_id
    return subprocess.run(
        [sys.executable, str(script), *arguments],
        cwd=ROOT if cwd is None else cwd,
        input=None if event is None else json.dumps(event),
        text=True,
        capture_output=True,
        check=False,
        env=environment,
    )


class RuntimeHookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.repository = self.root / "repository"
        self.repository.mkdir()
        self.repository.joinpath("AGENTS.md").write_text(
            "Use $lean-sdlc for repository work.\n", encoding="utf-8"
        )
        self.repository.joinpath("tasks.csv").write_text("", encoding="utf-8")
        self.codex_home = self.root / "codex"
        self.session_id = "runtime-hook-session"

    def tearDown(self) -> None:
        self.directory.cleanup()

    def event(self, tool_input: dict[str, object]) -> dict[str, object]:
        return {
            "session_id": self.session_id,
            "cwd": str(self.repository),
            "hook_event_name": "PreToolUse",
            "tool_name": "Agent",
            "tool_input": tool_input,
        }

    def owner(self) -> str:
        digest = hashlib.sha256(self.session_id.encode("utf-8")).digest()
        return f"{int.from_bytes(digest[:8], 'big') % 100_000_000:08d}"

    def guard(self, tool_input: dict[str, object], **event_fields) -> dict[str, object] | None:
        result = run_script(
            SPAWN_GUARD,
            {**self.event(tool_input), **event_fields},
            codex_home=self.codex_home,
            arguments=("--codex-native",),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return None if not result.stdout else json.loads(result.stdout)

    def set_state(self, *arguments: str) -> dict[str, object]:
        result = run_script(
            SESSION_STATE,
            codex_home=self.codex_home,
            arguments=("--owner", self.owner(), *arguments),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_bare_beta_is_rejected(self) -> None:
        denied = self.guard({"task_name": "beta"})
        self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_recover_after_installed_helper_disappears(self):
        package = ROOT / "plugins/lean-sdlc"
        manifest = ".codex-plugin/plugin.json"
        version = json.loads((package / manifest).read_text())["version"]
        cache = self.codex_home / "plugins/cache/lean-sdlc/lean-sdlc"
        old = cache / "old/skills/lean-sdlc/scripts/session_state.py"
        new = cache / version
        shutil.copytree(package, new)
        helper = new / "skills/lean-sdlc/scripts/session_state.py"
        row = dict(pluginId="lean-sdlc@lean-sdlc", installed=True, enabled=True, version=version)
        self.assertFalse(old.exists())

        def recover(rows, repo=None, owner=None):
            return subprocess.run(
                [sys.executable, "-B", str(helper), "--recover-context",
                 str(repo or self.repository.resolve()), owner or self.owner()],
                cwd=self.repository, input=json.dumps({"installed": rows}), text=True,
                capture_output=True, env=dict(os.environ, CODEX_HOME=str(self.codex_home),
                                              CODEX_SESSION_ID=self.session_id))

        result = recover([row])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(Path(json.loads(result.stdout)["state_helper"]), helper.resolve())
        for rejected in (recover([]), recover([row, row]), recover([dict(row, enabled=False)]),
                         recover([dict(row, version="old")]), recover([row], repo=self.root),
                         recover([row], owner="00000000")):
            self.assertNotEqual(rejected.returncode, 0)
            self.assertFalse(rejected.stdout)
        for relative in (manifest, "skills/lean-sdlc/SKILL.md", "skills/lean-sdlc/scripts/tasks.py"):
            path = new / relative
            path.rename(self.root / "retained")
            path.symlink_to(self.root / "retained")
            self.assertNotEqual(recover([row]).returncode, 0, relative)
            path.unlink()
            (self.root / "retained").rename(path)
        (new / manifest).write_text('{"name":"other"}')
        self.assertNotEqual(recover([row]).returncode, 0)
        self.assertEqual((self.repository / "tasks.csv").read_bytes(), b"")

    def t3(self, args, **event_fields):
        result = self.guard(args, tool_name="mcp__t3_code_direct__delegate_task", **event_fields)
        if result:
            self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")
            return result["hookSpecificOutput"]["permissionDecisionReason"]
        return None

    def test_t3_titles_and_provider_independence(self):
        for name in ("Scout Alpha", "Verifier Tau", "Maintainer Xi", "Design Researcher Beta"):
            with self.subTest(name=name):
                self.assertIsNone(self.t3({"title": name, "target": {"model": "another-provider"}}))
        for name in (None, "Alpha", "scout_alpha", "Scout  Alpha", "Scout Alpha ",
                     "Scout Naming Tau", "Engineer Alpha", "Engineer TASK-001 extra"):
            with self.subTest(name=name):
                self.assertTrue(self.t3({"title": name}))
        self.assertTrue(self.t3({"title": "Scout Nu", "role": "implementation"}))

    def test_t3_engineer_uses_callers_own_active_task(self):
        (self.repository / ".git").mkdir()
        ledger = self.repository / "tasks.csv"
        with ledger.open("w", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(("Task ID", "Title", "Status", "Context", "Dependencies", "Owner",
                             "Acceptance Criteria", "Proof", "Evidence"))
            for number, status, owner in ((1, "In Progress", self.owner()), (2, "Planned", ""),
                                          (3, "Done", self.owner()), (4, "In Progress", "12345678"),
                                          (5, "In Progress", self.owner()), (5, "In Progress", self.owner())):
                writer.writerow((f"TASK-{number:03}", "Fixture", status, "Project", "", owner, "A", "P", ""))
        args = {"title": "Engineer TASK-001", "role": "implementation", "isolation": "worktree"}
        self.assertIsNone(self.t3(args))
        for number in (2, 3, 4, 5, 999):
            self.assertTrue(self.t3({**args, "title": f"Engineer TASK-{number:03}"}))
        for isolation in (None, "shared"):
            self.assertIn("worktree", self.t3({**args, "isolation": isolation}))
        self.assertTrue(self.t3({k: v for k, v in args.items() if k != "isolation"}))
        for key in ("environmentId", "projectId"):
            self.assertTrue(self.t3({**args, "target": {key: "different"}}))
        self.assertTrue(self.t3(args, cwd=str(self.root)))
        sibling = self.root / "other"
        sibling.mkdir()
        (sibling / "AGENTS.md").write_text("Use $lean-sdlc")
        (sibling / "tasks.csv").touch()
        self.assertIn("Select one", self.t3(args, cwd=str(self.root)))
        ledger.write_text("invalid header\n")
        self.assertTrue(self.t3(args))
        ledger.unlink()
        self.assertTrue(self.t3(args))
        (self.repository / "AGENTS.md").unlink()
        self.assertIsNone(self.t3(args))

    def test_ambiguous_task_names_are_rejected(self) -> None:
        for task_name in ("_beta", "engineer__beta", "Engineer_beta", "engineer-beta"):
            with self.subTest(task_name=task_name):
                denied = self.guard({"task_name": task_name})
                self.assertEqual(
                    denied["hookSpecificOutput"]["permissionDecision"], "deny"
                )

    def test_scout_beta_is_accepted(self) -> None:
        self.assertIsNone(
            self.guard(
                {
                    "task_name": "scout_beta",
                    "model": "gpt-6.2-sol",
                    "reasoning_effort": "medium",
                    "fork_turns": "none",
                }
            )
        )

    def test_reserved_roles_reject_extra_words(self) -> None:
        profile = {"model": "gpt-6.2-sol", "reasoning_effort": "medium", "fork_turns": "none"}
        for name in ("verifier_naming_tau", "verifier_release_xi", "maintainer_release_tau",
                     "scout_code_review_beta", "engineer_release_tau"):
            for fields in ({}, profile):
                with self.subTest(name=name, fields=fields):
                    result = self.guard({"task_name": name, **fields})
                    self.assertIsNotNone(result)
                    self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_all_standard_roles_accept_an_explicit_profile(self) -> None:
        for role in ("maintainer", "verifier", "scout"):
            with self.subTest(role=role):
                self.assertIsNone(
                    self.guard(
                        {
                            "task_name": f"{role}_beta",
                            "model": "gpt-6.2-sol",
                            "reasoning_effort": "medium",
                            "fork_turns": "none",
                        }
                    )
                )

    def test_standard_priority_is_rejected(self) -> None:
        denied = self.guard(
            {
                "task_name": "scout_beta",
                "model": "gpt-6.2-sol",
                "reasoning_effort": "medium",
                "fork_turns": "none",
                "service_tier": "priority",
            }
        )
        self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_fast_priority_is_accepted(self) -> None:
        self.set_state("--fast-children")
        self.assertIsNone(
            self.guard(
                {
                    "task_name": "scout_beta",
                    "model": "gpt-6.2-sol",
                    "reasoning_effort": "medium",
                    "fork_turns": "none",
                    "service_tier": "priority",
                }
            )
        )

    def test_shared_checkout_engineer_is_rejected(self) -> None:
        denied = self.guard({
            "task_name": "engineer_beta", "model": "gpt-6.2-sol",
            "reasoning_effort": "medium", "fork_turns": "none",
        })
        self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("worktree isolation", denied["hookSpecificOutput"]["permissionDecisionReason"])

    def test_legacy_state_does_not_select_workflow_and_upgrade_preserves_tier(self) -> None:
        path = self.codex_home / "state/lean-sdlc" / f"{self.owner()}.json"
        path.parent.mkdir(parents=True)
        for retired in ("solo", "assisted"):
            with self.subTest(retired=retired):
                original = json.dumps({"mode": retired, "fast_children": True})
                path.write_text(original, encoding="utf-8")
                self.assertIsNone(self.guard({
                    "task_name": "scout_beta", "model": "gpt-6.2-sol",
                    "reasoning_effort": "medium", "fork_turns": "none",
                    "service_tier": "priority",
                }))
                self.assertEqual(path.read_text(encoding="utf-8"), original)
                self.set_state("--upgrade")
                self.assertEqual(json.loads(path.read_text()), {"fast_children": True})

    def test_removed_mode_option_is_rejected_without_changing_state(self) -> None:
        self.set_state("--fast-children")
        path = self.codex_home / "state/lean-sdlc" / f"{self.owner()}.json"
        before = path.read_bytes()
        result = run_script(SESSION_STATE, codex_home=self.codex_home,
                            arguments=("--owner", self.owner(), "--mode", "solo"))
        self.assertEqual(result.returncode, 2)
        self.assertEqual(path.read_bytes(), before)

    def test_direct_user_custom_role_is_accepted(self) -> None:
        self.assertIsNone(self.guard({"task_name": "researcher_beta"}))
        self.assertIsNone(self.guard({"task_name": "design_researcher_beta"}))

    def test_direct_user_custom_role_can_use_custom_routing(self) -> None:
        self.assertIsNone(
            self.guard(
                {
                    "task_name": "researcher_beta",
                    "agent_type": "custom_profile",
                }
            )
        )

    def test_native_support_requires_explicit_profile_fields(self) -> None:
        profile = {"task_name": "scout_beta", "model": "fixture-model",
                   "reasoning_effort": "medium", "fork_turns": "none"}
        for field in ("model", "reasoning_effort"):
            for invalid in (None, " ", False):
                with self.subTest(field=field, invalid=invalid):
                    candidate = dict(profile)
                    if invalid is None:
                        del candidate[field]
                    else:
                        candidate[field] = invalid
                    denied = self.guard(candidate)
                    self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_native_guard_accepts_resolved_lower_or_lead_profile(self) -> None:
        for model, effort in (("fixture-lower", "medium"), ("fixture-lead", "medium"),
                              ("fixture-lead", "high"), ("explicit-choice", "low")):
            with self.subTest(model=model, effort=effort):
                self.assertIsNone(self.guard({"task_name": "scout_beta", "model": model,
                                             "reasoning_effort": effort, "fork_turns": "none"}))

    def test_agent_type_is_rejected_for_standard_role(self) -> None:
        denied = self.guard(
            {
                "task_name": "scout_beta",
                "model": "gpt-6.2-sol",
                "reasoning_effort": "medium",
                "fork_turns": "none",
                "agent_type": "custom",
            }
        )
        self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_full_history_native_spawn_is_rejected(self) -> None:
        denied = self.guard(
            {
                "task_name": "scout_beta",
                "model": "gpt-6.2-sol",
                "reasoning_effort": "medium",
                "fork_turns": "all",
            }
        )
        self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_omitted_service_tier_is_allowed_for_standard_retry(self) -> None:
        self.assertIsNone(
            self.guard(
                {
                    "task_name": "scout_beta",
                    "model": "gpt-6.2-sol",
                    "reasoning_effort": "medium",
                    "fork_turns": "none",
                }
            )
        )

    def test_fast_standard_retry_can_omit_service_tier(self) -> None:
        self.set_state("--fast-children")
        self.assertIsNone(
            self.guard(
                {
                    "task_name": "scout_beta",
                    "model": "gpt-6.2-sol",
                    "reasoning_effort": "medium",
                    "fork_turns": "none",
                }
            )
        )

    def test_sol_rejects_unsupported_service_tier(self) -> None:
        self.set_state("--fast-children")
        denied = self.guard({
            "task_name": "scout_beta", "model": "gpt-6.2-sol",
            "reasoning_effort": "medium", "fork_turns": "none",
            "service_tier": "ultrafast",
        })
        self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_default_restoration(self) -> None:
        event = {
            "session_id": self.session_id,
            "cwd": str(self.repository),
            "hook_event_name": "SessionStart",
        }
        result = run_script(SESSION_STATE, event, codex_home=self.codex_home)
        self.assertEqual(result.returncode, 0, result.stderr)
        message = json.loads(result.stdout)["systemMessage"]
        self.assertIn(self.owner(), message)
        self.assertNotIn("Mode:", message)
        self.assertIn("Child tier: Standard", message)
        self.assertIn("Read SKILL.md", message)
        self.assertEqual(json.loads(result.stdout)["hookSpecificOutput"]["additionalContext"], message)
        skill = SCRIPTS.parent.resolve()
        self.assertIn(f"Tasks helper: {skill / 'scripts/tasks.py'}.", message)
        self.assertIn(f"Check helper: {skill / 'scripts/lean_check.py'}.", message)
        self.assertIn(f"State helper: {skill / 'scripts/session_state.py'}.", message)

    def test_context_returns_exact_roots_helpers_owner_and_tier(self) -> None:
        self.set_state("--fast-children")
        result = run_script(
            SESSION_STATE,
            codex_home=self.codex_home,
            arguments=("--context",),
            cwd=self.repository,
            session_id=self.session_id,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        skill = SCRIPTS.parent.resolve()
        repository = self.repository.resolve()
        self.assertEqual(
            json.loads(result.stdout),
            {
                "contract_status": "review",  # Fixture deliberately omits a managed contract.
                "repository_root": str(repository),
                "skill_root": str(skill),
                "tasks_helper": str(skill / "scripts/tasks.py"),
                "check_helper": str(skill / "scripts/lean_check.py"),
                "state_helper": str(skill / "scripts/session_state.py"),
                "owner": self.owner(),
                "tier": "Fast",
            },
        )

    def test_host_context_preserves_hook_owner_and_rejects_conflict(self) -> None:
        args = ("--context", "--host-session-id", self.session_id)
        for codex_id, status in [(None, 0), (self.session_id, 0), ("different", 2)]:
            with self.subTest(codex_id=codex_id):
                result = run_script(SESSION_STATE, codex_home=self.codex_home,
                                    arguments=args, cwd=self.repository, session_id=codex_id)
                self.assertEqual(result.returncode, status, result.stderr)
                if not status:
                    self.assertEqual(json.loads(result.stdout)["owner"], self.owner())

    def test_foreign_agent_does_not_require_codex_fields(self) -> None:
        event = self.event({"description": "Read guide", "prompt": "Check the guide"})
        result = run_script(SPAWN_GUARD, event, codex_home=self.codex_home)
        self.assertEqual((result.returncode, result.stdout), (0, ""))
        self.assertIsNotNone(self.guard(event["tool_input"]))

    def test_context_requires_session_environment(self) -> None:
        result = run_script(
            SESSION_STATE,
            codex_home=self.codex_home,
            arguments=("--context",),
            cwd=self.repository,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("CODEX_SESSION_ID is unavailable", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_context_rejects_unavailable_repository(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()
        result = run_script(
            SESSION_STATE,
            codex_home=self.codex_home,
            arguments=("--context",),
            cwd=empty,
            session_id=self.session_id,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("repository is unavailable", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_context_rejects_ambiguous_repositories(self) -> None:
        workspace = self.root / "workspace"
        for name in ("first", "second"):
            repository = workspace / name
            repository.mkdir(parents=True)
            repository.joinpath("AGENTS.md").write_text(
                "Use $lean-sdlc for repository work.\n", encoding="utf-8"
            )
            repository.joinpath("tasks.csv").write_text("", encoding="utf-8")

        result = run_script(
            SESSION_STATE,
            codex_home=self.codex_home,
            arguments=("--context",),
            cwd=workspace,
            session_id=self.session_id,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("multiple Lean-SDLC repositories", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_context_uses_loaded_skill_parent_and_hook_keeps_system_message(self) -> None:
        context = run_script(
            SESSION_STATE,
            codex_home=self.codex_home,
            arguments=("--context",),
            cwd=self.repository,
            session_id=self.session_id,
        )
        self.assertEqual(context.returncode, 0, context.stderr)
        values = json.loads(context.stdout)
        self.assertEqual(values["skill_root"], str(SCRIPTS.parent.resolve()))
        event = {
            "session_id": self.session_id,
            "cwd": str(self.repository),
            "hook_event_name": "SessionStart",
        }
        hook = run_script(SESSION_STATE, event, codex_home=self.codex_home)
        self.assertEqual(hook.returncode, 0, hook.stderr)
        message = json.loads(hook.stdout)["systemMessage"]
        self.assertIn(f"Lean-SDLC Owner: {self.owner()}.", message)
        self.assertIn(f"Skill root: {SCRIPTS.parent.resolve()}.", message)

    def test_workspace_root_selects_one_descendant_and_reports_both_roots(self) -> None:
        workspace = self.root / "workspace"
        repository = workspace / "nested" / "repository"
        repository.mkdir(parents=True)
        repository.joinpath("AGENTS.md").write_text(
            "Use $lean-sdlc for repository work.\n", encoding="utf-8"
        )
        repository.joinpath("tasks.csv").write_text("", encoding="utf-8")
        event = {
            "session_id": self.session_id,
            "cwd": str(workspace),
            "hook_event_name": "SessionStart",
        }
        result = run_script(SESSION_STATE, event, codex_home=self.codex_home)
        self.assertEqual(result.returncode, 0, result.stderr)
        message = json.loads(result.stdout)["systemMessage"]
        self.assertIn(f"Repository root: {repository.resolve()}", message)
        self.assertIn(f"Skill root: {SCRIPTS.parent.resolve()}", message)

    def test_workspace_root_does_not_guess_between_descendants(self) -> None:
        workspace = self.root / "workspace"
        for name in ("first", "second"):
            repository = workspace / name
            repository.mkdir(parents=True)
            repository.joinpath("AGENTS.md").write_text(
                "Use $lean-sdlc for repository work.\n", encoding="utf-8"
            )
            repository.joinpath("tasks.csv").write_text("", encoding="utf-8")
        event = {
            "session_id": self.session_id,
            "cwd": str(workspace),
            "hook_event_name": "SessionStart",
        }
        result = run_script(SESSION_STATE, event, codex_home=self.codex_home)
        self.assertEqual(result.returncode, 0, result.stderr)
        message = json.loads(result.stdout)["systemMessage"]
        self.assertIn("multiple repositories below this directory", message)
        self.assertIn("Focus one repository before continuing", message)
        self.assertNotIn("first", message)
        self.assertNotIn("second", message)

    def test_ancestor_repository_wins_over_ambiguous_descendants(self) -> None:
        nested = self.repository / "nested"
        nested.mkdir()
        for name in ("first", "second"):
            repository = nested / name
            repository.mkdir()
            repository.joinpath("AGENTS.md").write_text(
                "Use $lean-sdlc for repository work.\n", encoding="utf-8"
            )
            repository.joinpath("tasks.csv").write_text("", encoding="utf-8")
        event = {
            "session_id": self.session_id,
            "cwd": str(nested),
            "hook_event_name": "SessionStart",
        }
        result = run_script(SESSION_STATE, event, codex_home=self.codex_home)
        self.assertEqual(result.returncode, 0, result.stderr)
        message = json.loads(result.stdout)["systemMessage"]
        self.assertIn(f"Repository root: {self.repository.resolve()}", message)
        self.assertNotIn("multiple repositories", message)

    def test_workspace_scan_ignores_deep_and_dependency_repositories(self) -> None:
        workspace = self.root / "workspace"
        for repository in (
            workspace / "one" / "two" / "three" / "four",
            workspace / "node_modules" / "dependency",
        ):
            repository.mkdir(parents=True)
            repository.joinpath("AGENTS.md").write_text(
                "Use $lean-sdlc for repository work.\n", encoding="utf-8"
            )
            repository.joinpath("tasks.csv").write_text("", encoding="utf-8")
        event = {
            "session_id": self.session_id,
            "cwd": str(workspace),
            "hook_event_name": "SessionStart",
        }
        result = run_script(SESSION_STATE, event, codex_home=self.codex_home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    def test_state_persistence(self) -> None:
        self.set_state("--fast-children")
        event = {
            "session_id": self.session_id,
            "cwd": str(self.repository),
            "hook_event_name": "SessionStart",
        }
        result = run_script(SESSION_STATE, event, codex_home=self.codex_home)
        self.assertEqual(result.returncode, 0, result.stderr)
        message = json.loads(result.stdout)["systemMessage"]
        self.assertNotIn("Mode:", message)
        self.assertIn("Child tier: Fast", message)

    def test_invalid_state_falls_back_to_defaults(self) -> None:
        state_path = self.codex_home / "state/lean-sdlc" / f"{self.owner()}.json"
        state_path.parent.mkdir(parents=True)
        state_path.write_text('{"mode":"broken","fast_children":"yes"}', encoding="utf-8")
        event = {
            "session_id": self.session_id,
            "cwd": str(self.repository),
            "hook_event_name": "SessionStart",
        }
        result = run_script(SESSION_STATE, event, codex_home=self.codex_home)
        self.assertEqual(result.returncode, 0, result.stderr)
        message = json.loads(result.stdout)["systemMessage"]
        self.assertNotIn("Mode:", message)
        self.assertIn("Child tier: Standard", message)

    def test_version_advisory_requires_genuine_startup(self) -> None:
        def opener() -> None:
            self.fail("non-startup event must not fetch")

        for source in ("resume", "clear", "compact", None):
            event = {"hook_event_name": "SessionStart"}
            if source is not None:
                event["source"] = source
            with self.subTest(source=source), patch.dict(
                os.environ, {"CODEX_HOME": str(self.codex_home)}
            ), patch("sys.stdin", io.StringIO(json.dumps(event))), patch(
                "sys.stdout", new_callable=io.StringIO
            ) as output, patch.object(VERSION, "check_for_update", new=opener):
                self.assertEqual(VERSION.main(), 0)
                self.assertEqual(output.getvalue(), "")

    def test_version_advisory_returns_system_message(self) -> None:
        event = {"hook_event_name": "SessionStart", "source": "startup"}
        with patch("sys.stdin", io.StringIO(json.dumps(event))), patch(
            "sys.stdout", new_callable=io.StringIO
        ) as output, patch.object(
            VERSION, "check_for_update", return_value="upgrade notice"
        ):
            self.assertEqual(VERSION.main(), 0)
        self.assertEqual(json.loads(output.getvalue()), {"systemMessage": "upgrade notice"})

    def test_version_advisory_reports_highest_exact_newer_tag(self) -> None:
        manifest = self.root / "plugin.json"
        manifest.write_text(json.dumps({"version": "1.9.0"}), encoding="utf-8")

        class Response:
            status = 200

            def read(self, limit: int) -> bytes:
                self.limit = limit
                return json.dumps(
                    [
                        {"name": "v1.10.0"},
                        {"name": "v1.9.9"},
                        {"name": "1.20.0"},
                        {"name": "v1.11.0-rc.1"},
                        {"name": "release-1.20.0"},
                    ]
                ).encode("utf-8")

            def close(self) -> None:
                pass

        calls: list[tuple[object, int]] = []

        def opener(request: object, timeout: int) -> Response:
            calls.append((request, timeout))
            return Response()

        with patch.dict(os.environ, {"CODEX_HOME": str(self.codex_home)}), patch.object(
            VERSION.time, "time", return_value=1000
        ), patch.object(VERSION.urllib.request, "urlopen", side_effect=opener):
            message = VERSION.check_for_update(manifest=manifest)
        self.assertIn("Lean-SDLC v1.10.0 is available", message)
        self.assertIn("Lead should propose an upgrade", message)
        self.assertIn("repo contract compatibility", message)
        self.assertEqual(len(calls), 1)
        cache = self.codex_home / "state/lean-sdlc/version_advisory.json"
        self.assertTrue(cache.is_file())

    def test_version_advisory_rejects_bare_git_tag(self) -> None:
        manifest = self.root / "plugin.json"
        manifest.write_text(json.dumps({"version": "1.17.0"}), encoding="utf-8")

        class Response:
            status = 200

            def read(self, limit: int) -> bytes:
                return b'[{"name":"1.18.0"}]'

            def close(self) -> None:
                pass

        with patch.dict(os.environ, {"CODEX_HOME": str(self.codex_home)}):
            message = VERSION.check_for_update(
                now=1000, opener=lambda request, timeout: Response(), manifest=manifest
            )
        self.assertIsNone(message)
        cache = json.loads(
            (self.codex_home / "state/lean-sdlc/version_advisory.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertIsNone(cache["latest"])

    def test_version_advisory_cache_suppresses_repeat_until_expiry(self) -> None:
        manifest = self.root / "plugin.json"
        manifest.write_text(json.dumps({"version": "1.17.0"}), encoding="utf-8")
        self.assertEqual(VERSION.CACHE_SECONDS, 24 * 60 * 60)
        responses = iter((b'[{"name":"v1.18.0"}]', b'[{"name":"v1.18.0"}]'))
        calls = 0

        class Response:
            status = 200

            def read(self, limit: int) -> bytes:
                return next(responses)

            def close(self) -> None:
                pass

        def opener(request: object, timeout: int) -> Response:
            nonlocal calls
            calls += 1
            return Response()

        with patch.dict(os.environ, {"CODEX_HOME": str(self.codex_home)}):
            first = VERSION.check_for_update(now=1000, opener=opener, manifest=manifest)
            second = VERSION.check_for_update(now=1001, opener=opener, manifest=manifest)
            third = VERSION.check_for_update(
                now=1000 + 24 * 60 * 60,
                opener=opener,
                manifest=manifest,
            )
        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertIsNotNone(third)
        self.assertEqual(calls, 2)

    def test_version_advisory_failures_are_silent(self) -> None:
        manifest = self.root / "plugin.json"
        manifest.write_text(json.dumps({"version": "1.17.0"}), encoding="utf-8")

        class Response:
            def __init__(self, body: bytes, status: int = 200) -> None:
                self.body = body
                self.status = status

            def read(self, limit: int) -> bytes:
                return self.body

            def close(self) -> None:
                pass

        def offline(request: object, timeout: int) -> Response:
            raise OSError("offline")

        openers = (
            offline,
            lambda request, timeout: Response(b"not json"),
            lambda request, timeout: Response(b'{"message":"rate limit"}'),
            lambda request, timeout: Response(b"[]", status=429),
            lambda request, timeout: Response(b"[{\"tag_name\":\"v1.18.0\"}]"),
        )
        with patch.dict(os.environ, {"CODEX_HOME": str(self.codex_home)}):
            for number, opener in enumerate(openers):
                with self.subTest(opener=opener):
                    self.assertIsNone(
                        VERSION.check_for_update(
                            now=1000,
                            opener=opener,
                            manifest=manifest,
                            cache=self.root / f"cache-{number}.json",
                        )
                    )

    def test_version_advisory_caches_network_failure(self) -> None:
        manifest = self.root / "plugin.json"
        manifest.write_text(json.dumps({"version": "1.17.0"}), encoding="utf-8")
        calls = 0

        def offline(request: object, timeout: int) -> None:
            nonlocal calls
            calls += 1
            raise OSError("offline")

        with patch.dict(os.environ, {"CODEX_HOME": str(self.codex_home)}):
            first = VERSION.check_for_update(now=1000, opener=offline, manifest=manifest)
            second = VERSION.check_for_update(now=1001, opener=offline, manifest=manifest)
        self.assertIsNone(first)
        self.assertIsNone(second)
        self.assertEqual(calls, 1)
        cache = json.loads(
            (self.codex_home / "state/lean-sdlc/version_advisory.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(cache, {"checked_at": 1000, "latest": None, "notified_for": None})

    def test_hook_config_limits_version_advisory_to_startup(self) -> None:
        hooks = json.loads(
            (ROOT / "plugins/lean-sdlc/hooks/hooks.json").read_text(encoding="utf-8")
        )
        entries = hooks["hooks"]["SessionStart"]
        advisory = [entry for entry in entries if "version_advisory.py" in entry["hooks"][0]["command"]]
        self.assertEqual(len(advisory), 1)
        self.assertEqual(advisory[0]["matcher"], "startup")
        self.assertIn("${PLUGIN_ROOT}", advisory[0]["hooks"][0]["command"])


if __name__ == "__main__":
    unittest.main()
