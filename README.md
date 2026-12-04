# Lean-SDLC for Codex/T3 Code

Lean-SDLC gives Codex a lightweight way to work in your repository without a formal architecture board, a default interview, or extra paperwork.

## How to ask

You control how far Codex goes on every turn:

- **Discuss, diagnose, or ask for a plan** and Codex leaves your files untouched and creates no saved tasks. It asks a follow-up question only when a missing fact would actually change the solution.
- **Ask to implement** (or **plan and implement**) and Codex creates owned tasks with clear outcomes and checks. There is no separate "saved task" mode. Tasks exist for authorized implementation work.
- **Keep a backlog only if you want one.** You can explicitly ask to record an idea in the backlog, though you never have to; you can just ask for the change when you are ready.

Asking for edits does **not** authorize a commit, push, installation, publication, or deployment. Ask directly for the delivery steps you want.

## Follow a change

Before inspecting the project, Codex explains who needs the change, why, and what must stay true. For one small fix, it opens with the change and its check in one sentence. Multi-step work has a visible task plan. Each task has an outcome, completion criteria, a grade (`Simple`, `Normal`, or `Complex`), and a status (`Planned`, `In Progress`, or `Done`).

One task that spans several turns gets a short status line. When a request has a second recorded task, you see both. Each known grade appears in parentheses after the task title in T3 and Markdown. Between tables, the Lead tells you what finished and what comes next.

One **Lead** handles your request one task at a time in your checkout by default. When a task benefits from focused help, the Lead calls on specialists one at a time:

- **Lead** owns the work from start to finish: shapes the plan, implements code and small shared-doc edits, runs immediate checks and authorized procedures, updates the task ledger, and makes the final acceptance call.
- **Scout** investigates substantial open questions in read-only mode. It searches local files, traces callers, contracts, tests, and usage, and consults authoritative online sources when relevant and in scope. It returns sources, concrete findings, and unresolved gaps without editing files or implementing changes.
- **Maintainer** handles substantial shared documentation updates once behavior or decisions settle, and investigates significant mismatches between accepted work and task records. It does not handle generic code upkeep, implement features, run tests, or write to the ledger.
- **Verifier** provides an independent check when risk or acceptance calls for it. It checks the result against your original request, contracts, and evidence, and runs checks on frozen inputs as needed. When access changes, it checks who should get access and who should not. It never patches code or edits tracked files; if something fails, it reports the failure back to the Lead to fix.

Support agents stay with the Lead’s model provider by default. They use the next lower model tier at Medium reasoning when available. If that choice is uncertain, they use the Lead model. You can request a different profile.

For related work, the Lead reuses a compatible specialist when the host allows it. T3 keeps discussion follow-ups in the same thread. New delegated reviews and re-checks start separately; blind reviews start fresh.

## Reading "Done"

At handoff, the Lead reports what changed, confirmed task states, what actually ran, and any gaps or unverified effects. Checks that were not run are never reported as passed.

For one simple fix, you get the result, what passed, and anything pending. No table is needed. If a Verifier finds a defect in completed work, the Lead claims a correction linked to the original task before editing and rechecks the repair.

Only eligible small, reversible tasks (those with settled boundaries and a passing immediate check) may defer broader regression or documentation/interaction review. When deferred, that review stays **explicitly marked as pending** (never implied fully reviewed) and is checked by Verifier at the next shared checkpoint, and before release. Essential checks, safety proof, known documentation defects, and required usage instructions cannot wait.

## Project memory and docs

Lean-SDLC stores project memory in plain files, with no database, chat indexing, or per-turn logging:

- `AGENTS.md`: a small workflow entry point plus your repository's own custom rules.
- `docs/PROJECT.md`: the one required shared project document (current intent, scope, constraints, observable success, stage, and version).
- `tasks.csv`: a local, Git-ignored ledger at the repository root tracking task IDs, owners, dependencies, acceptance criteria, proof, and evidence.
- `.lean-events/events.jsonl`: an optional local, append-only, Git-ignored log of private sourced external events, created automatically on first capture.

In a fresh chat, the agent starts in `docs/PROJECT.md`, follows only the relevant owner links, and checks the named code, configuration, or tests. If no source records why a decision was made, the agent says so instead of inventing policy. Existing projects keep their files and stay pinned by default; see the [opt-in release policy](plugins/lean-sdlc/skills/lean-sdlc/references/ledger.md#existing-projects-and-release-notices).

**Documentation ownership.** Lean-SDLC does not create a document per task. Every durable fact belongs in one authoritative owner: `docs/PROJECT.md` owns current intent, code and tests show actual behavior, decisions own reasons and constraints, tasks own work status, and the event log holds dated external facts rather than policy. Small doc edits happen alongside code under the Lead; substantial shared-doc work goes to the Maintainer. Optional documents are added only when a subject needs lasting shared detail: feature specs (`docs/features/FEAT-*.md`), decisions (`docs/decisions/DEC-*.md`), architecture notes (`docs/ARCHITECTURE.md` or `docs/architecture/ARCH-*.md`), shared contracts for interfaces, data, and state machines, or conditional overviews (`docs/SECURITY.md`, `docs/GLOSSARY.md`, `docs/VERIFICATION.md`). Operational procedures (`docs/OPERATIONS.md` or `docs/operations/OPS-*.md`) are recorded only after a build, package, deploy, or smoke run succeeds. See the [documentation rules](plugins/lean-sdlc/skills/lean-sdlc/references/documentation.md) for the full layout.

**Routed active rules.** Durable instructions that future work must follow stay once in their owning document under `docs/`. Adding `Routed rules: enabled` to `docs/PROJECT.md` enables rule routing. Each routed rule carries a small `lean-rule` block with a stable ID and triggers for actions, resources, path globs, or code anchors (`global` applies only to rules all work needs). Before changing scope, the agent selects matching active rules, and before handoff it rechecks newly touched paths and resources against the actual diff. Superseded rules stay in their owner marked `superseded`, while the successor names the replaced ID and reason. Legacy docs without metadata remain valid, and existing projects can route rules as topics change.

**Private external events and corrections.** During authorized work, Lean-SDLC captures sourced external changes that alter next steps (such as an order placed, a revised supplier commitment, an approval, or a measurement on a named revision that invalidates an assumption). A direct request to record an update authorizes only that entry. Read-only discussion or planning never writes to the log; if a consequential fact comes up, the agent notes once that it remains unrecorded. Guesses, proposals, routine code edits, ordinary test runs, and ledger transitions are skipped. Entries distinguish estimates, commitments, and measurements in plain language and store safe source pointers rather than private mail, credentials, or sensitive payloads. Because the log is append-only, corrections append a new entry referencing the earlier event ID rather than editing history.

**Retrieval and limits.** Before relevant external work, the agent queries `.lean-events/events.jsonl` by stable source identifiers, recent entries, or alternate terms when aliases differ; ordinary code changes need no event lookup. Keep these limits in mind:

- Event history is evidence, never authority to act, and no match does not prove nothing happened.
- Confirm current sources and applicable conditions before any irreversible action.
- Milestone rule audits verify metadata, local links, and anchors, not runtime behavior or business intent.
- `.lean-events/events.jsonl` stays private to the local checkout and is never published automatically. It survives new chats, not loss of the checkout, so include it in private backups.

See [project memory](plugins/lean-sdlc/skills/lean-sdlc/references/project-memory.md) for rule format, event capture, and query commands.

To check an existing project, ask: `Use $lean-sdlc to review storage in this project.` [Storage Review](plugins/lean-sdlc/skills/lean-sdlc/references/storage-review.md) investigates what takes space and proposes specific cleanup batches. It makes no changes and needs no project setup.

## When Parallel Engineers help

Parallel work is opt-in for the current request only. If you ask for or offer **Parallel Engineers** (for example, by adding "use multiple Engineers if useful"), the plan states the chosen count (including `0`) and why before work begins.

Your requested number is a cap, not a quota. Tasks that depend on each other or touch the same files are sequenced, while other independent assignments can still run concurrently, with each Engineer working in its own isolated git worktree. When there is no useful parallel work, the Lead picks zero and works sequentially without worktrees. The Lead alone integrates their changes, resolves conflicts when safe, and checks the combined result before delivery. If a conflict cannot be resolved safely, the Lead stops. See the [parallel rules](plugins/lean-sdlc/skills/lean-sdlc/protocols/parallel.md) for details.

In T3, the trusted Lean-SDLC hook checks names on the direct agent launcher. Support names use the role and one Greek letter. An Engineer’s name must match an active task owned by the Lead. The launcher must request a separate worktree. Start Engineers from the project’s repository root without a project or environment override.

After accepting a T3 Engineer’s work and recording its checks, the Lead archives its verified Codex chat. The result stays available in T3. If the Lead cannot confirm the chat’s identity, it leaves the chat visible.

## Install and use

Requirements: Git, Python 3, and Codex with plugin support.

These commands install the immutable v1.48.1 release:

~~~bash
git clone --depth 1 --branch v1.48.1 https://github.com/laikrodiz/lean-sdlc.git
cd lean-sdlc
codex plugin marketplace add .
codex plugin add lean-sdlc@lean-sdlc
~~~

After installation or an upgrade, review the Lean-SDLC hooks in Codex. Trust the reviewed hooks, restart Codex, and start a new chat in your project. An untrusted launch hook cannot block an agent.

Begin with `Use $lean-sdlc to` and say what you need: discuss an idea, make a plan, or plan and implement a change. In an existing Lean-SDLC project, you can ask to continue a task or [upgrade the project](plugins/lean-sdlc/skills/lean-sdlc/references/ledger.md#initialization-and-upgrade); upgrades preserve your project documents, custom rules, and task history.

Outside Codex, load the skill using your host’s own mechanism. For task ownership, use the startup hook’s owner when available. Otherwise pass the host’s stable conversation ID to `session_state.py --context --host-session-id ID`. In T3, use `currentThreadId` from `t3_thread_list`. If no trusted ID is available, stop before editing. The bundled hook registration targets Codex; do not copy its `--codex-native` flag to another host. The T3 delegation guard checks T3 launches when the host runs that hook.

## Details

- [Project scope and release status](docs/PROJECT.md)
- [Skill entry](plugins/lean-sdlc/skills/lean-sdlc/SKILL.md) (links to planning, documentation, operations, and role rules)
- [Recorded release check](docs/OPERATIONS.md) for validating a release candidate
