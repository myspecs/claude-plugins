---
name: decisions
description: Record in MySpec the decisions the user makes in this local session about a MySpec spec, so the project keeps them with its history (ad-hoc decisions). Use right after the user answers a question or picks an option that settles something in a MySpec spec bundle — an AskUserQuestion answer while clarifying a task, an agreed spec correction, a choice of stack, scope, data model or wording while writing or reviewing a constitution, requirements, solution, tasks, proposal or OpenSpec change, an approved or declined remediation — and when the user says "record this decision in MySpec", "log the decision", "what did we decide", "list the decisions", "we changed our mind", "supersede that decision", or a decision tool fails with `chat_decision_read_only`, `not_mcp_origin`, `version_conflict` or `invalid_superseded_by`. Requires the myspec MCP server (see the setup skill).
user-invocable: false
---

# Record decisions in MySpec

Every tool below is called as `mcp__plugin_myspec-mcp_myspec__<tool>`. Signatures: the `implement` skill's `references/mcp-tools.md` § Decisions. Field rules, limits, examples and every error with its fix: `references/decision-rules.md`.

MySpec keeps the decisions taken in its own chats. Decisions the user makes with Claude Code are lost unless you record them: `record_decision` stores one in the project, where collaborators and later sessions see it. Recorded decisions are versioned and never deleted; one that no longer holds is marked superseded.

## 1. When to record

Record a decision when all of these hold:

1. **The user made it.** They answered your question, picked an option, typed their own answer, or agreed to a wording you proposed. Your own choices, and anything the user has not confirmed, are not decisions.
2. **It settles something in a MySpec spec**: a requirement, acceptance criterion, design choice, technology, scope, task split or wording in a bundle of a MySpec project. Process preferences (commit after each task, which test to run first) and tool or sign-in questions are not.
3. **It was made here.** A decision made in a MySpec chat session is already kept by MySpec; do not record it again.

The usual moments: the `implement` skill's clarifying questions (step 5) and spec drift corrections (step 8), choices made while writing documents with `spec-authoring`, and remediation choices after `analyze`. Record every question of a multi-question round as its own decision.

Record without asking first: the user already decided, and the record is part of keeping the spec the source of truth. Tell them in one line what you recorded, with the link to the project's Decisions tab (section 5). If the user says not to record decisions, stop for the rest of the session. Recording never replaces the spec write-back: a clarification still goes into `tasks.md` or `requirements.md` as the `implement` skill says. Do both.

## 2. Before the first record

1. Project: the `<!-- myspec-mcp:start -->` block in `CLAUDE.md` or `AGENTS.md`, else the project the current skill already located, else `list_projects` (ask when several match). Never record into a project you are not sure of.
2. Check `record_decision` is in your tool list. If it is missing, the cached server is older than the release that added the decision tools: tell the user once (`references/decision-rules.md` § Errors) and carry on with the task. The decision still lives in the spec write-back.
3. On resume, or when the same question may have been recorded before, `list_decisions` with `status: active` and look for it. Do not record a duplicate; change the existing one instead (section 4).

## 3. Record it

Call `record_decision` once per decision, right after the answer and the spec write-back:

- `project_id`.
- `question`: the question as one standalone sentence a collaborator can read without this chat (name the feature, task or requirement it is about).
- `options`: the options you offered, each with a short `id` unique in the decision (`a`, `b`, … or a slug), a one-line `label`, the `description` you gave, and `recommended: true` on the one you recommended. Leave `options` out when there were none.
- The answer: `chosen_option_ids` (ids from `options`), `other_text` (their own words, when the answer is not only an option), or both. At least one is required.
- `rationale`: the reason the user gave, in their words. With no stated reason, the trade-off of the chosen option as you presented it, prefixed `Chosen by the user;`. Never invent a reason.
- `stage`: `constitution`, `requirements`, `solution` or `tasks` for the document type the decision changes; omit it when none fits.
- `related_files`: the platform paths of the spec files it affects (`specs/<bundle>/requirements.md`, `openspec/changes/<id>/proposal.md`), as `list_spec_file` returns them, never a local `.specs/` path.
- `source_agent`: `claude-code`.
- `source_ref`: a URL where it was decided (a pull request, an issue) when there is one; otherwise omit it. Never invent a session id.

Keep the `decision_id` and `version` it returns. Write them on the decision's line in the progress note's `## Blockers and decisions` (`.specs/<bundle>/progress.md`, the `implement` skill's `references/session-handoff.md`), so a later session can change it.

If the call times out or the transport fails, do not call again: `list_decisions` first and use the decision it may already have created.

## 4. When the user changes a decision

1. Find it: the `decision_id` from the progress note, or `list_decisions` (paginate with `next_cursor`), then `get_decision` for its current `version`.
2. A correction that keeps the decision (wording, a missing rationale, another related file): `update_decision` with `expected_version` and only the fields that change. Lists are replaced whole; `null` clears a field.
3. A new answer to the same question: `record_decision` for the new decision, then `update_decision` on the old one with `expected_version` and `superseded_by` set to the new `decision_id`. Never rewrite the old decision's answer in place; the history is the point.
4. A decision that simply no longer holds: `update_decision` with `status: superseded`.
5. A decision taken in a MySpec chat cannot be changed or superseded (its id contains `:`). Record the new decision and name the chat decision it revises in the `rationale`.

On `version_conflict`, `get_decision` again, check your change still makes sense against what someone else changed, and retry with the new version. Never drop `expected_version`.

## 5. Report

Say which decisions you recorded or changed, by question, in one line each (for example: "Recorded in MySpec: payment retries use exponential backoff, 3 attempts."). When a record failed and you stopped trying, say why once.

Always end with where the user can review all of the project's decisions: the project's Decisions tab in the MySpec webapp. Build the link from the `project_id` you recorded into:

```text
https://app.myspec.dev/projects/<project_id>/decisions
```

Give the same link whenever the user asks where to see, review or check the decisions ("where can I see our decisions?", "show me the decisions on MySpec"), together with what `list_decisions` returns. Build it only from a `project_id` a MySpec tool returned, never from a guess.
