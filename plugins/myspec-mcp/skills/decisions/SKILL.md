---
name: decisions
description: Record on MySpec the decisions the user makes in this session about a MySpec spec (ad-hoc decisions). Use right after the user answers a question or picks an option that settles something in a MySpec bundle (a clarifying answer, an agreed spec correction, a stack, scope or design choice, a remediation choice), and when the user says "record this decision", "what did we decide", "where can I see the decisions", "we changed our mind", or a decision tool fails with `chat_decision_read_only`, `not_mcp_origin`, `version_conflict` or `invalid_superseded_by`. Requires the myspec MCP server (see the setup skill).
user-invocable: false
---

# Record decisions on MySpec

Tools are called as `mcp__plugin_myspec-mcp_myspec__<tool>` (signatures: the `implement` skill's `references/mcp-tools.md` § Decisions). Limits, an example and errors: `references/decision-rules.md`.

## 1. What to record

Record a decision only when the user made it (their answer, their pick, or their yes to your wording), it settles something in a MySpec spec, and it was made here, not in a MySpec chat. Skip process questions (commits, test runs) and your own choices.

Record without asking, after the spec write-back (which stays as the `implement` skill says). Stop for the session if the user says not to record.

## 2. Record

1. Project: the `<!-- myspec-mcp:start -->` block, else the project the current skill found, else `list_projects`.
2. If `record_decision` is not in your tool list, say once that the MySpec MCP server needs updating (1.1.7 or newer) and carry on.
3. On resume, check `list_decisions` (`status: active`) so you do not record the same question twice.
4. `record_decision`, one call per question:
   - `question`: one sentence that reads without this chat.
   - `options`: what you offered, each with a short unique `id`; `recommended: true` on your pick. Omit when there were none.
   - `chosen_option_ids` and/or `other_text` (the user's own words).
   - `rationale`: the user's reason; with none, `Chosen by the user;` plus the trade-off you presented. Never invent one.
   - `stage` (`constitution`, `requirements`, `solution`, `tasks`), `related_files` (platform paths such as `specs/<bundle>/requirements.md`), `source_agent: claude-code`.
5. Keep the returned `decision_id` and `version` on the decision's line in `.specs/<bundle>/progress.md`. After a timeout, `list_decisions` before retrying.

## 3. When the user changes a decision

- Correction (wording, rationale): `get_decision`, then `update_decision` with `expected_version` and only the changed fields.
- New answer: `record_decision` the new one, then `update_decision` the old one with `superseded_by` set to the new `decision_id`.
- No longer holds: `update_decision` with `status: superseded`.
- A MySpec chat decision (its id contains `:`) cannot be changed: record the new one and name the old in `rationale`.

On `version_conflict`, read again and retry. Never drop `expected_version`.

## 4. Tell the user

One line per decision recorded or changed, then where to review them all: `https://app.myspec.dev/projects/<project_id>/decisions`, built from the `project_id` a MySpec tool returned. Give the same link when the user asks where to see the decisions.
