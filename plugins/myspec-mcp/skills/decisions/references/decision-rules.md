# Decision rules

Source of truth: `projects/mcp-server/src/server/tools/adhoc-decisions.ts` in the myspec-monorepo.

- Recorded decisions are versioned (start at 1), `active` or `superseded`, never deleted, and recorded as the signed-in user (or org agent). Recording needs the write role.
- Only decisions recorded through MCP can be changed. MySpec chat decisions are read-only and not returned by `list_decisions`.
- `stage` also accepts `interview`, which belongs to MySpec chats; a local decision maps to the document it changes.

## Limits

| Field | Limit |
|---|---|
| `question` | 2000, required |
| `options` | 20; `id` 100 (unique), `label` 500, `description` 2000 |
| `chosen_option_ids` | 20, each an option `id` |
| `other_text` | 2000 |
| `rationale` | 10000 |
| `related_files` | 50 paths, 500 each |
| `source_agent` / `source_ref` | 100 / 500 |

`record_decision` needs `chosen_option_ids`, `other_text`, or both. In `update_decision`, a field left out stays, `null` clears it, lists are replaced whole, and `status: active` clears `superseded_by` (never send both).

## Example

```json
{
  "project_id": "<project uuid>",
  "question": "Which retry policy should failed payment webhooks use (task 5, FR-006)?",
  "options": [
    { "id": "a", "label": "No retries" },
    { "id": "b", "label": "Exponential backoff, 3 attempts", "recommended": true }
  ],
  "chosen_option_ids": ["b"],
  "other_text": "Cap the total wait at 10 minutes.",
  "stage": "requirements",
  "related_files": ["specs/checkout/requirements.md"],
  "source_agent": "claude-code"
}
```

## Errors

| Error | Fix |
|---|---|
| Tool missing | Server older than 1.1.7: say once, carry on |
| 404 on a known project | Check the organization (`setup` skill); else say once and stop recording |
| `permission denied` or `read_only_token` | Say once and stop recording; the user needs the write role or a read-write token |
| `chat_decision_read_only`, `not_mcp_origin` | Record a new decision instead |
| `version_conflict` | `get_decision`, re-apply, retry with the new `version` |
| `invalid_superseded_by` | Use an active recorded `decision_id` from `list_decisions` |

A failed record never blocks the user's task.
