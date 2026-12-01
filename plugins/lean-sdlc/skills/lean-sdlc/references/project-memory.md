# Project memory

Start with PROJECT for current intent. Follow the relevant owner, not the whole history. Do not initialize a database, index chats, or log every turn.

## Required rules

When a durable instruction must reach future work, put it once in its owning document under docs/. Add “Routed rules: enabled” to PROJECT on the first such rule. Put a lean-rule fence immediately before the instruction:

```lean-rule
{"id":"order-approval","applies":["action:order","resource:procurement","path:purchasing/*"],"anchors":["purchasing/order.py"]}
```

Use a stable ID. A trigger matches any listed action, resource, path glob or exact anchor. Use "global" only for rules all work needs. Optional "requires" lists rule IDs, not copied text. Before changing scope run `python3 <scripts>/rules.py --repo ROOT select --action ACTION --resource RESOURCE --path PATH` with applicable options; repeat options as needed. Read the returned owner sections. Reuse unchanged selections. Recheck new paths and resources against the actual diff; do not rely on filenames alone. On conflict read the reason, then seek a decision if needed.

Keep replaced text in its owner with "status":"superseded"; name its ID in the successor's "supersedes" list and state why. Do not repeat the rule in PROJECT or the event log. At milestones run `rules.py --repo ROOT audit` for metadata, local links and anchors. Link existence does not prove behavior or business intent. Legacy documents without metadata remain valid; review existing topic links as before.

## Dated events

Capture by default when authorized project work reveals a sourced external change that alters what someone should do next: an order placed, supplier commitment revised, approval received, or measurement on a named revision that invalidates an assumption. No setup or separate approval per entry. A direct request to record an update authorizes that entry only. Read-only discussion or planning never writes; if consequential, mention once that the fact remains unrecorded. Skip guesses, proposed actions, routine edits, ordinary test results and ledger transitions. Do not run an end-of-message audit.

Run `python3 <scripts>/events.py --repo ROOT append "Supplier reports revision B ships Friday" --source "mail:order-52"`. Include the actor, scope, revision and conditions in plain language. Distinguish an estimate, commitment and measurement. Omit unconfirmed causes. Use a safe source pointer, not private mail, credentials or sensitive payloads. Add --occurred with the source date when different from capture. Reference a decision ID instead of restating policy. For corrections append with --corrects EVENT_ID; history is evidence, never authority to act.

Before relevant external work, query `events.py --repo ROOT history "revision B" --limit 10 --details`. Use stable identifiers from sources; use recent or another search term when aliases differ. Before irreversible action, confirm the applicable conditions and current source. No match does not prove nothing happened. The file .lean-events/events.jsonl is local, append-only and Git-ignored, created on first capture. It survives chat changes, not loss of the checkout. Include it in private backups. Do not publish it automatically.
