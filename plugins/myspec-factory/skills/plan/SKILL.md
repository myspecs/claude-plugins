---
name: plan
description: Build or refresh the factory team plan from a MySpec tasks.md, or write the tasks.md a brownfield bundle lacks. Use when the user says "plan the factory run", "what can run in parallel", "how many agents do we need", "divide the tasks between the agents", "which tasks are ready", "plan the tasks for this proposal", or before starting the team. Derives the task board from platform checkboxes and open pull requests, groups related tasks (dependency chains, shared files or modules, the same requirement) into assignments, weighs them by complexity, and divides them evenly between the team's agents; when the bundle has no tasks.md, writes the task list for the change and uploads it only after the user approves it.
user-invocable: false
---

# Factory plan

Tools are called as `mcp__plugin_myspec-mcp_myspec__<tool>`. Task grammar and the write-back rules are in the `myspec-mcp:implement` skill's references. This skill only reads, except for uploading an approved `tasks.md` in step 1b.

## 0. Verify bundle completion

Before planning or starting the team, verify that the bundle's generate session is completed. Use `get_spec_session` with the session ID from the bundle metadata to check its status. If the session status is not `completed`, stop immediately and tell the user that the factory cannot start while the spec bundle is still being generated or edited on the MySpec platform. The user must complete their generate/edit session before factory agents can start. Only proceed to load the bundle and plan the team when the session status is `completed`.

## 1. Load the bundle

Locate project and bundle (the project from the managed `<!-- myspec-mcp:start -->` block in `CLAUDE.md`, else `list_projects`; the bundle from `list_spec_file`). `list_spec_file` first to see which documents the bundle has; the set depends on the workflow (greenfield: constitution, requirements, solution, tasks; MySpec brownfield: proposal, requirements delta, and `tasks.md` only in some workflows; OpenSpec: proposal, spec deltas, optional design, tasks). `get_spec_file` and `read_spec_file` on each: `tasks.md` when present (keep the `content_version` for the manager's later write), then the requirements, the design (`solution.md`, or the proposal and `design.md`), and the constitution when present. No `tasks.md` in a brownfield bundle is expected: go to 1b. For OpenSpec bundles, tasks are `## N. Group` / `- [ ] N.M`; treat each `N.M` as a task with no declared dependencies and the group as its module.

## 1b. When the bundle has no tasks.md: write it

A MySpec brownfield bundle may be only `proposal.md` and a requirements delta; `tasks.md` is optional there. The manager then writes the task list itself. Nothing is assigned until the user approves the list and it is on MySpec.

1. Pass the spec gate on the documents that exist (complete, every doubt clarified) before planning. A task list built on an unfinished proposal is unfinished too.
2. Map the change. From the proposal's Technical Solution and Impact, the requirements delta, and the repository itself, list every area the change touches: modules, directories, files, migrations, shared contracts (API shapes, event payloads, types, table columns, error strings), configuration, dependency manifests and lockfiles.
3. Cut it into tasks that the team can share: each task names the files it touches in its implementation details (that is what §3's grouping and the division read), carries its own acceptance criteria, and depends only on what it really needs. Keep independent areas in separate tasks without `_Dependencies:_` between them, so they can go to different agents; put a contract several areas share in one early task (a contract freeze, `§3b`) with its full text (every field, name, unit and error value), so the tasks after it code against the text. A shared file (migration sequence, route or DI registry, dependency manifest, lockfile) is touched by as few tasks as possible. Never split only to give more agents work; a small change is a few tasks for one agent.
4. Write `tasks.md` in the MySpec brownfield format with the `myspec-mcp:spec-authoring` skill (grammar in the `myspec-mcp:implement` skill's `references/tasks-format.md`): H1 `# Implementation Tasks: [Change Name]`, the brownfield milestones, document-wide numbering, and for each task implementation details naming the files it touches, `Acceptance Criteria:`, `_Dependencies:_`, `_Requirements:_` (AR/BR/CR ids), `_Complexity:_` (Small, Medium or Large: the division weighs by it). Every AR/BR/CR id appears in at least one task. `## Dependency Graph` closes the file. Do not write a `## Branch Plan`: which agent does what is a run-time plan, kept in the registry and on the board, not in the spec.
5. Show the user the draft with its groups and a proposed team (§3-§4), then ask for approval with `AskUserQuestion` (approve, or change). Apply every change they ask for; do not upload before they approve. Draft large task lists with a subagent into `.specs/<bundle>/draft/` and run the self-checks in the `integrate` skill's §4c before showing them.
6. Upload with `upload_spec_file` (`file_path` `specs/<bundle>/tasks.md`, `file_type` `tasks`), then `get_spec_file` for its `content_version`. Note in `.specs/<bundle>/factory-run.md` that the manager authored it and the user approved it.
7. Re-run the spec gate on the whole bundle, now including `tasks.md`. Then plan the team as for any bundle (§2-§4).

A `tasks.md` with a `## Branch Plan` (written by myspec-factory 1.x) keeps it: each lane is one group (`dispatch` §0); nothing new is written into that section.

## 1c. Compare the spec with the code before planning

Checkboxes say what the factory recorded, not what the code does. Work done outside the factory leaves tasks open whose code is already on the default branch, and an agent would build it again. Do this once per run, after loading the bundle and before the task board:

1. Skip it only when the repository has no code for the areas the bundle names, or the factory itself merged everything since the last comparison (`factory-run.md`).
2. Quick look, read-only: for a few open tasks across the bundle, look for the files, symbols and requirement ids they name (`git ls-files`, `git grep`), and at `git log` since the bundle's last revision. No sign of them: note "code matches the board" and go on.
3. Any sign of them: compare every open task. Run `myspec-mcp:analyze` in convergence mode through a read-only subagent (`opus`; reading only, no tests, unless `policy.local_work` is `allowed`), or, when reading is not enough and the user agrees, through a spec-drafting job in the cloud (`dispatch` §4b). It returns one row per open task: `built`, `partly built` or `not built`, with `file:line` and the test that proves it, and separately what the code does that the spec does not say.
4. Show the user the counts and ask with `AskUserQuestion` what kind of run this is: **update the spec to the code first, then build what is left (Recommended when tasks are already built)**, build only what is left, or stop. Never assign a `built` task.
5. Updating the spec: each `built` task becomes `[x]` with a `- Clarification: built before this run, <evidence>` note once the user approved the list; a `partly built` task keeps its open part, stated in the task; where the code goes beyond or against the spec, the user decides which one is right, and the answer is recorded as a Clarification. Rewrites follow the `integrate` skill's `references/milestone-gate.md` § Reconcile the spec. Then run the spec gate.

## 1d. Say where and how each criterion is proved

Part of the spec gate, for every acceptance criterion of the tasks this run will build. Mark it:

- `cloud`: a cloud agent can prove it with the project's tests. The normal case; do not list these.
- `special machine`: it needs something the cloud lacks (a graphics card, a phone, a paid service, production data).
- `person`: someone must look, listen or play.

Ask the user about the last two before the first assignment, in one question: who proves it and when, change the criterion, or park the task. A criterion found untestable at the end costs a finished task.

Also ask whether each criterion names the cheapest proof that is still a proof. A task that asks for the whole suite several times in a row usually needs one unreliable test repeated instead: propose the cheaper wording to the user.

## 1e. Tasks that must reach a number

Some criteria are met by finding values, not by writing code: a win rate between two limits, a response time, a bundle size, an accuracy. Nobody can say beforehand that a value exists which meets them all, so such a task can take most of a run. (Observed: one balance task took hours and eight sets of values, because two strategies started within 1 point of opposite limits; a check that arrived one milestone later then rejected values that were already merged.) As part of the spec gate, for each such criterion:

1. **Measure the room first.** Get today's value for every limit on the default branch, and how long one full measurement takes: from the last full check's report, a pull request or the project's documents. When no report has it, start nothing for it before the spec gate: make the measurement the first step of the assignment, and have the agent stop with the numbers before its first try when there is no room. Note the values close to a limit, and how much the result moves with another random seed or a repeated run. A margin smaller than that is luck.
2. **Look for limits that pull against each other.** When one change moves a value near its maximum and another near its minimum the same way, say so now. No room left, or already out of range: the user decides before the assignment (move the limit, allow another lever, change the goal, or accept the risk).
3. **Measure every limit where the values change.** A task that adds a new check, strategy or measurement belongs in the same milestone as the task that sets the values, before or with it.
4. **Agree the search**: which values may change and which never; the number of tries (four unless there is a reason); the fallback, a set that itself meets every limit, used when no try is better; and that with no try and no fallback the agent stops with a draft pull request with two or three measured options and a recommendation. Under `minor_defaults: manager` you set the number of tries and the order yourself; what may change and the limits are the user's.

Record it as a Clarification under the task and carry it into the assignment as `## Target` (the `dispatch` skill's `references/worker-brief.md`). In a task list you write yourself, give such a task `_Complexity: Large_`. When tries are independent, plan to share them with an idle agent (`dispatch` §0d).

## 2. Derive the task board

Read statuses with `list_tasks` (`file_id` the bundle's `tasks.md`; `[ ]` pending, `[-]` in progress, `[x]` done), or from the file when the task board is off. A `[-]` task with no registry assignment was started by someone outside the run: leave it out of the groups and ask the user.

| Status | Source of truth |
|---|---|
| done | `- [x]` in `tasks.md` on the platform (`list_tasks` status `done`) |
| in flight | An open pull request or remote branch named `factory/<bundle>/task-<N>` or `factory/<bundle>/tasks-<N1>-<N2>-…` listing N; a pull request titled `task N1, N2, …:` whose list holds N (also accept `claude/`-prefixed branches whose title or body names task N); an assignment in the registry with status `running` or `pushed` that carries N; a task `[-]` (`in_progress`) set by an agent's assignment; and from a 1.x run, `factory/<bundle>/lane-<L>` or a `lane L:` title for a lane listing N in `## Branch Plan` |
| blocked | A pull request labelled `blocked`, or whose `## Factory report` says `BLOCKED` |
| queued | `- [ ]`, not in flight, planned in an agent's `queue` in the registry |
| ready | `- [ ]`, not in flight, every `_Dependencies:_` number done |
| waiting | `- [ ]` with an unmet dependency |

Use `gh pr list --state open --json number,title,headRefName,labels,statusCheckRollup` and `git ls-remote --heads origin 'factory/*'`. Never store the task board as truth; a stored copy is a cache.

## 3. Group, weigh and divide

1. Take every not-done task of the current milestone that is not in flight. With `autonomy: whole-plan`, do this for every milestone in turn, because the user approves the whole plan at once; later milestones are a draft that you refresh when they start. Ready tasks start groups; a waiting task joins the group of the tasks it waits on when they can all be done by one agent without waiting for a merge.
2. For each, list the solution modules and likely files: the `_Requirements:_` ids map to modules in `solution.md`; the task's implementation details name files.
3. Group them with the rules in the `dispatch` skill's §0: a dependency chain, tasks that share a module or file, and tasks for the same requirement or feature go to one group (one assignment, one branch, one pull request). Tasks that share a module or file are never in two groups. A task gets a group of its own only when nothing relates to it. Groups stay inside the current milestone and inside any split `tasks.md` declares. Weigh each group (`dispatch` §0: Small 1, Medium 2, Large 3).
4. Propose the team size: how many groups can run at the same time (no unmerged dependency between them), never more than the work fills, and say why (`dispatch` §0b). The user decides `policy.team_size`.
5. Divide the groups between the agents with the `dispatch` skill's §0b (chain affinity, then least load) and give each agent its rung (the highest of its groups).
6. Mark tasks the constitution or task text calls Large as single-assignment candidates only if their acceptance criteria are precise; otherwise flag them for splitting before any assignment.

On every later refresh (a merge, an idle agent, a spec change), re-derive the task board and compare it with the queues in the registry: drop finished or vanished groups, add new tasks (convergence follow-ups, fix tasks) to the least-loaded agent's queue, and rebalance as `dispatch` §0b says.

## 3b. Task shapes that change the plan

- **Decision tasks** ("resolve the open questions", "confirm scope"): the answer belongs to the user and usually edits `requirements.md`. The manager resolves them with the user, records the decisions as Clarifications, marks the task `[x]`, and assigns nothing for it — an agent may not edit spec files.
- **Contract freeze tasks** (shared types, stub routes, event kinds frozen before parallel branches start): assign them first, so the other agents' groups can start once they merge. Check the freeze is complete before merging it — request bodies as well as responses, list response wrappers, internal events and RPC or subject names the branches exchange, error `reason` strings, and the unit of any offset or length (bytes, code points, UTF-16). Drift tests must fail in BOTH directions. Anything left out becomes an unfrozen coupling the manager has to relay by hand.
- **Branch-ownership plans** (`tasks.md` assigns directory ownership and chains tasks inside a branch, or a 1.x `## Branch Plan`): each branch chain is one group, with the ownership map and the do-not-touch list in its assignment message.

## 4. Output

```markdown
## Task board
| Task | Title | Status | Deps | Requirements | Agent / assignment / PR |
|------|-------|--------|------|--------------|-------------------------|

## Team (N agents, cost note)
| Agent | Rung | Now | Queue (in order) | Weight | Why |
|-------|------|-----|------------------|--------|-----|

## Groups
| Group | Tasks (in order) | Why grouped | Modules / files | Weight | Rung | Agent |

## Waiting
| Task | Blocked by |

## Spec gate blockers (nothing is assigned until every item is resolved)
- Tasks needing a split or clarification
- Duplicate ids, unknown requirement ids, a functional requirement without a task, or a dependency cycle (`check_spec_integrity` on the bundle; `incomplete` or `not-applicable` leaves these to the `myspec-mcp:analyze` skill)
- Tasks already built in the code (§1c), and criteria that need a special machine or a person (§1d) without an answer
- Tasks that must reach a number without measured room (or its measurement as the assignment's first step), or without a number of tries (§1e)
- Missing documents, a spec session still running, `TBD`/placeholder text, open questions (including open review threads on the bundle's files: `list_project_comments` with `status: open`), CRITICAL or HIGH analyze findings
```

Fill `Rung` from the ladder in the `dispatch` skill's `references/model-and-effort.md`, with a short reason for any agent not on `opus`/`medium`. `Now` is the agent's open assignment (`a1-2: tasks 4, 5`), or `idle`. State the cost before the manager starts the team: number of agents, each queue's weight, model and effort, and that parallel sessions share and multiply rate-limit consumption.
