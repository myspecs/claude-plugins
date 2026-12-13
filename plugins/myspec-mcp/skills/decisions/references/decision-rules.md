# Decision rules

Rules for `record_decision`, `list_decisions`, `get_decision` and `update_decision`. Source of truth: `projects/mcp-server/src/server/tools/adhoc-decisions.ts` in the myspec-monorepo.

## What a recorded decision is

- Stored in one MySpec project, with `origin: mcp`, `status` `active` or `superseded`, and a `version` that starts at 1 and goes up with each change.
- Recorded as made by the signed-in user, or by the organization agent when the server runs with an org agent's API token.
- Never deleted. `superseded_by` points to the decision that replaced it.
- Separate from the decisions MySpec keeps from its own chats. Those show in the project's Decisions tab in the webapp, are read-only, and are not returned by `list_decisions`. Their ids look like `<session id>:<stage>-<round>:<occurrence>:<question id>`; recorded decisions have UUIDs.
- Recording needs the write role on the project; listing and reading need the read role.

## Fields and limits

Text is trimmed, and limits count characters. An empty optional text means unset.

| Field | Limit | Notes |
|---|---|---|
| `question` | 2000 | Required, not blank |
| `options` | 20 options | Each: `id` (100, required, unique in the decision), `label` (500, required), `description` (2000), `recommended` (boolean) |
| `chosen_option_ids` | 20 | Each must be the `id` of one of `options` |
| `other_text` | 2000 | The answer in the user's own words |
| `rationale` | 10000 | Why it was decided |
| `stage` | 50 | `interview`, `constitution`, `requirements`, `solution` or `tasks` |
| `related_files` | 50 paths, 500 each | Platform spec file paths |
| `source_agent` | 100 | `claude-code` for this plugin |
| `source_ref` | 500 | A URL or a local reference where the decision was made |

`record_decision` needs `chosen_option_ids`, `other_text`, or both.

`update_decision` takes `expected_version` and any of the fields above, plus `status` and `superseded_by`. A field left out stays as it is; `null` clears a text field; `options`, `chosen_option_ids` and `related_files` are replaced whole. `superseded_by` must be the UUID of another active decision recorded in the same project; setting it marks this decision superseded. `status: active` restores a decision and clears `superseded_by`, so never send both.

`list_decisions` returns newest first, 100 per page by default (`limit` up to 500), with `next_cursor` only while more remain.

## Mapping a clarifying question

An `AskUserQuestion` round during `implement` step 5:

> Which retry policy should failed payment webhooks use? (a) No retries, (b) Exponential backoff, 3 attempts (recommended), (c) Fixed 1-minute interval, 5 attempts. The user picked (b) and added "cap the total wait at 10 minutes".

```json
{
  "project_id": "<project uuid>",
  "question": "Which retry policy should failed payment webhooks use (task 5, FR-006)?",
  "options": [
    { "id": "a", "label": "No retries" },
    { "id": "b", "label": "Exponential backoff, 3 attempts", "recommended": true },
    { "id": "c", "label": "Fixed 1-minute interval, 5 attempts" }
  ],
  "chosen_option_ids": ["b"],
  "other_text": "Cap the total wait at 10 minutes.",
  "rationale": "Chosen by the user; it recovers from short outages without flooding the provider.",
  "stage": "requirements",
  "related_files": ["specs/checkout/requirements.md", "specs/checkout/tasks.md"],
  "source_agent": "claude-code"
}
```

A free-text answer with no options: leave `options` and `chosen_option_ids` out and put the answer in `other_text`.

An agreed spec correction (the user accepted the wording you proposed): `question` names what was wrong ("Should FR-004 allow guest checkout?"), `options` holds the current wording and your proposal, the chosen option is the one they accepted, and `related_files` names the file you then updated.

## Errors

| Message or code | Cause | What to do |
|---|---|---|
| `record_decision` (or another decision tool) is not in the tool list | The cached `@myspec/mcp-server` predates the decision tools (added after 1.1.6; until a stable release has them, only the `next` prerelease does) | Tell the user once: "Decisions can't be recorded in MySpec yet: the MySpec MCP server on this machine is too old. Run `npx -y @myspec/mcp-server@latest --version` and restart Claude Code once a release with the decision tools is out." Carry on; the spec write-back still holds the decision |
| HTTP 404 on `record_decision` or `list_decisions` for a project that exists | The MySpec platform does not serve decisions yet, or you are signed in to another organization (`auth status`) | Check the organization as the `setup` skill says. If it is right, tell the user once and stop recording for this session |
| `permission denied — this action needs the write role` | The user's project role is read | Tell the user once; a project admin can raise the role. Stop recording for this session |
| 403 `read_only_token` | A read-only API token | Tell the user once; recording needs a read-write token. Stop recording for this session |
| 404 `chat_decision_read_only` | The id names a decision taken in a MySpec chat | Record the new decision with `record_decision` and mention the chat decision in its `rationale` |
| 403 `not_mcp_origin` | The decision was not recorded through MCP | Same as above: record a new decision instead |
| 409 `version_conflict` (with `current_version`) | Someone changed the decision since you read it | `get_decision`, check your change still makes sense, retry with the new `version` as `expected_version` |
| 400 `invalid_superseded_by` | `superseded_by` is not another active decision recorded in this project | `list_decisions` with `status: active`, pick the right `decision_id` (record the new decision first if it does not exist) |
| `Nothing to change` | `update_decision` got no field besides the ids and version | Send the field you meant to change |
| A chosen id is not one of the options | `chosen_option_ids` names an id missing from `options` | Fix the ids so each chosen id matches an option |

A failed record never blocks the task the user asked for. Say once what failed, then continue.
