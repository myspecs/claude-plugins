# Milestone gate and spec reconciliation

Read this when a milestone's last task is done, or when merged work left the spec behind. Section numbers (`§3`) are the `integrate` skill's.

## The gate

When the last task of a `## Milestone` is `[x]` (for a 1.x `tasks.md` with a `## Branch Plan`, whose lanes span every milestone, run it once, after the last lane's pull request merges, over all milestones). The agents stay in the team through the gate, idle or already building ahead (`dispatch` §0c):

Do the whole gate in one pass, in parallel where the steps are independent, and ask the user once at the end:

1. **First see whether it already ran.** An earlier full check counts as this one when all of these hold: it exited 0 on commit `<sha>`; a separate checker or CI ran it, not only the agent that wrote the change; it ran everything this gate would run; and `git fetch origin && git diff --quiet <sha> origin/<default branch>` exits 0, so every file is the same (the usual case after a squash merge of the last, up-to-date pull request). Then start no new run and name that check and both shas in the summary. Any difference, in any file: run it. Otherwise run the full test suite on the default branch, with `local_work: read-only` in a checker cloud session (`independent-check.md`, on the default branch's head, its result as the session's last message instead of a comment; with `ci: required`, at `ask-each` and `merge-on-gate`, ask the user before starting it, because the run rules did not cover a checker), otherwise through a test-runner subagent (model per the dispatch skill's `references/model-and-effort.md` § Manager subagents; it returns pass/fail counts and only the failing tests' output) (or ask the user to, when it needs infrastructure). Give it every setup step of each project's pull-request CI job, in order (installs of sibling and shared packages, toolchain setup such as bun), not only the test command; without them every test fails at import. Launch it together with step 2.
2. Run the `myspec-mcp:analyze` skill in convergence mode for the milestone's requirement ids, through a read-only subagent (`opus`; it returns findings only, one row each); report coverage and any missing, partial, contradicting, or unrequested items, and whether every recorded Clarification matches the shipped code.
3. Write the summary to `.specs/<bundle>/milestone-<M>.md` (tasks merged with PRs and merge shas, requirement ids satisfied, spec decisions taken (listing every `(manager default, owner may reverse)` Clarification), verification findings fixed before merge, convergence result, open items, cost) and upload it with `upload_attachment` (absolute `file_path`, `file_name` `factory-<bundle>-milestone-<M>.md`, `override: true`). Uploading a summary is not a spec change and needs no question.
4. Draft (with the drafting subagent in § Reconcile the spec below, into `draft/` only) the document reconciliation for every accepted deviation and a new `## Milestone <next>: Convergence` section with one small task per open item that needs code, each depending only on the last task of this milestone so they can run in any order.
5. At `whole-plan`, decide whether the gate passed, as § When the gate passed says, instead of asking. At the other levels, ask ONE `AskUserQuestion` call covering what needs the user: whether the next milestone may start (unless they already said yes, `dispatch` §0c), whether to write the reconciliation to MySpec, and whether to assign the follow-up tasks that change production code (at `full`, assigning them is the recommended option; at the other levels, ask). At `full`, follow-ups that are all test-only (no production code) are assigned without the question, after reporting them; a production follow-up in the set sends it to the question. At the other levels, follow-ups that are small (`follow_ups: small`) are assigned the same way, and other test-only ones are offered once, as optional, in the question. Then act on the answers without further questions: divide the next milestone's groups (or the follow-ups) between the same agents (`dispatch` §0b), recycling any agent the dispatch skill's Replacing an agent says is due, and send each its next assignment.
6. When nothing is left in flight, revoke the stream token and stop every Monitor (the team watch included); mint a fresh one when work resumes. Do not keep re-arming watches over an idle factory. When the bundle closes, retire every agent (`agent --agent a<k> status=retired`; archive its cloud session only with the user's agreement, the dispatch skill's `references/cloud-agent-tools.md` § Close a finished session; a local one also `claude rm <id>` and its worktree removed) and close the run on the factory board (`board` skill §8).

### When the gate passed

At every level, both hold:

- the full suite exits 0 (or step 1's earlier check of the same files did). When it does not and a test looks unreliable, run the whole suite once more; a second run that does not exit 0 stops the run for the user;
- the convergence check reports no criterion that contradicts the spec and no Clarification the code breaks. A missing or partial criterion does not fail the gate. At `whole-plan` its follow-up task completes what the user already approved: add it to the convergence section and assign it first. At the other levels it goes into step 5's question, like every follow-up that changes production code.

Then lift the holds that name this gate and merge those pull requests (`integrate` §3); an assignment that has no pull request yet is told that its hold is gone. At `whole-plan`, go on without a question: assign the follow-ups the plan's approval covers (the dispatch skill's `references/session-registry.md`, Run policy) and the next milestone's groups, and send the user the summary: what merged, what the gate found, what starts now, what waits for them. Put the drafted reconciliation and every other follow-up to the user in one question, and go on with the work that does not depend on the answer; a group that builds on a sentence the reconciliation would change waits.

When the gate did not pass, stop new assignments and merges of the next milestone, say why, and ask, at every level.

### Follow-up tasks added without a question

Whatever the level, a task you may add without asking (Run policy) is still written into `tasks.md` first: a new task at the end of the open milestone, or in the new convergence section, with the next free number, its `_Dependencies:_`, `_Requirements:_` and `_Complexity:_`, and the counts updated as § Reconcile the spec says. Upload it with `update_spec_file` and `expected_version`, run `check_spec_integrity`, then assign it.

**Closing the bundle.** When the gate of the bundle's last milestone yields no follow-up that changes production code, close the bundle once the test-only follow-ups (assigned at `full` and above, or offered as optional) are settled: final `myspec-mcp:analyze`, the summary, revoke the token, stop. Closing asks its questions at every level, `whole-plan` included. A convergence milestone is not followed by another convergence milestone unless it exposed a production defect (§2b).

## Reconcile the spec

When a bundle's last pull request merges, the spec should describe the code that exists. With the user's agreement, read each bundle document, and for every place the implementation deliberately diverged, rewrite that text and push one revision per file with `expected_version`:

- Keep acceptance-criterion numbers stable. Tests and comments cite `AR-012 AC2`; append new criteria at the end of an entry and broaden existing ones in place, never renumber or insert.
- Strikethrough belongs to `CR-` entries only. Correcting an `AR-` is a plain edit.
- Add a trailing `## Clarifications` section for decisions (why a transport differs, why a value is copied rather than imported) and a `## Known Gaps` section for what was accepted at merge and needs a follow-up change. Both are plugin conventions the platform tolerates; no metadata footer.
- A gap that needs code is a follow-up task, not a weakened requirement. Say which option you took.
- Every new or changed SHALL or behaviour statement drafted from a convergence report (requirements, Clarifications, Known Gaps) is checked against the code by the read-only verifier, with `file:line`, before upload. An unverified statement is not written. (Observed: a Clarification promised behaviour the loader did not have, and the next worker spent a round `BLOCKED` on it.)
- Heading and numbering rules for `tasks.md`: never renumber an existing task or milestone heading, and never create two headings with the same milestone number and text. Follow-up work goes into a NEW `## Milestone <next number>: Convergence` section placed just before `## Dependency Graph`, with task numbers continuing after the highest existing task. A misplaced older convergence record keeps its original milestone number and gets a distinct heading (for example `## Milestone 4: Convergence record (checked at <sha>)`) when it is moved above the dependency graph. After adding tasks, update every overview count the file states (task and milestone totals, complexity totals, the mermaid graph, the branch table, the dependency-graph prose, any "every id appears" claim).

**Draft with a subagent, write it yourself.** Large document edits (reconciliation, new clarifications, follow-up tasks) go to one drafting subagent that edits working copies under `.specs/<bundle>/draft/` only — never MySpec, never the repository. Copy the current platform revisions into `draft/` first. Give it the decisions, the evidence (file:line), and the rules above, and require these self-checks in its reply:

1. Every `### (AR|BR|CR)-…` heading is cited by at least one task's `_Requirements:_`, and every cited id exists as a heading (report the deliberate exceptions, such as struck entries still cited by shipped tasks).
2. Every `_Dependencies:_` number exists; no cycles.
3. No checkbox of an existing task changed, and no existing task was renumbered (diff the task lines against the platform copy).
4. No `TBD`, `TODO` or placeholder text.
5. The judgement calls it made, listed separately, so you can put any that change behaviour to the user.

Re-run checks 1-3 yourself on the drafts before writing, then write each file with `update_spec_file` and `expected_version` from a `get_spec_file` made just before, in dependency order (proposal, then requirements, then tasks), and expect each write's `spec_file.updated` echo on the feed.
