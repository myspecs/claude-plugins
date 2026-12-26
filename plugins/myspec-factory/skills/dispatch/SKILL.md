---
name: dispatch
description: Run the factory's team of engineer agents. Groups related factory tasks, divides the groups evenly by size between a fixed team of long-lived Claude Code agent sessions (one per agent, for the whole run), names each agent (Ada, Linus, …) and sets its session title to that name, starts each agent with a self-contained brief and its first group, and sends each next group as an assignment message when the agent is free; rebalances queues when an agent runs dry and replaces an agent's session after a failure. Use when the user says "start the team", "start the agents", "divide the tasks between the agents", "assign the next tasks", "rebalance the agents", "replace agent a2", "name the agents", "the session title is wrong", "group these tasks into one assignment", "run task N in the cloud", or after the plan skill has produced the team plan. Cloud sessions first (claude --cloud), local claude --bg sessions as fallback. Never implements a task in the manager session.
user-invocable: false
---

# Factory dispatch: the team

The manager runs a **team**: `policy.team_size` engineer agents, each one long-lived Claude Code session for the whole run. The manager divides the work evenly between them, keeps each agent's queue, and hands an agent one group of related tasks at a time (an **assignment**: one branch, one pull request). Agents work in parallel; when one runs dry, the manager rebalances.

Inputs: the team plan from the `plan` skill (groups, weights, queues), the task board, and the run `policy` in `.specs/<bundle>/factory-sessions.json` (team size, cloud allowed, autonomy level). At `ask-each` and `merge-on-gate`, confirm the team plan (agents, queues, rungs, cost) with one `AskUserQuestion` before starting agents, and confirm each later assignment with the user only at `ask-each` or when it is not the next group of the approved plan (§5); at `full`, start and assign without asking and report what you did; at `whole-plan`, confirm once, with the plan of all milestones, then the same as `full` (`references/session-registry.md`, Run policy). References: agent brief and assignment message `references/worker-brief.md`; paths `references/cloud-vs-local.md`; model and effort `references/model-and-effort.md`; registry `references/session-registry.md`; session tools for cloud agents `references/cloud-agent-tools.md`; agent ↔ manager channel the `board` skill. Scripts: `<plugin root>/skills/dispatch/scripts/` (`build-brief.py`, `registry.py`) and `<plugin root>/skills/watch/scripts/`, where the plugin root is two directories above this skill's base directory.

## 0. Group related tasks

Always give one assignment as many related tasks as it can take: one group, one branch, one pull request. One brief section and one review round for several tasks cost far less than one per task, and tasks that touch the same code never conflict across branches. A group with a single task is the exception, used only when no other task relates to it.

1. Start from each ready task of the current milestone, lowest number first, as a new group.
2. Add every task related to a task already in the group:
   - it depends on a task in the group, and all its other `_Dependencies:_` are done or also in the group (a chain runs start to finish in one assignment, without waiting for merges in between);
   - a task in the group depends on it and it is ready;
   - it touches the same module or file (from the `_Requirements:_` modules and the files named in its implementation details);
   - it implements the same requirement ids or the same feature.
3. Repeat step 2 until nothing more attaches. Merge groups that end up sharing a task, a module or a file.
4. Weigh each group: the sum of its tasks' `_Complexity:_` — Small 1, Medium 2, Large 3; a task without one counts 2. This is the only place the weights are defined.

Limits that always win over grouping:

- Never cross a milestone. A group holds tasks of one milestone only. The next milestone's groups wait for the milestone gate, unless §0c lets them start ahead of it.
- Keep a split that `tasks.md` declares (for example "PR 2 after PR 1 is merged and deployed"); group only inside each declared part. An older bundle's `## Branch Plan` (written by myspec-factory 1.x) declares its lanes: each lane is one group.
- Decision tasks get no assignment (`plan` §3b).
- A contract freeze task that several groups build on goes first, alone or with its own chain, unless those groups merge into one.
- A long assignment is a reason to excerpt harder, never to split a group.

Two groups that share a file are one group, so they always land on one agent and never run at the same time.

## 0b. Divide the groups between the agents

This section is the one source of truth for team size, division and rebalancing.

**Team size.** The user sets `policy.team_size` at run start (the output style's run loop). Recommend the number of groups that can run at the same time in the current milestone (groups with no unmerged dependency on each other), capped by what the user is willing to spend; never start an agent whose queue would be empty. A small change is one agent.

**Division**, once per milestone (at run start, then after each milestone gate, or before it when §0c applies; at `whole-plan`, draft all milestones at run start and refresh each one when it starts):

1. Order the groups: a group others depend on comes first, then by milestone, then by lowest task number.
2. Take them in that order. A group that depends on a group already in an agent's queue goes to that agent (chain affinity) unless that would put the agent more than 3 (one Large task) above the average load; otherwise it goes to the agent with the lowest load (ties: the lowest agent number).
3. Each agent's rung (`references/model-and-effort.md`) is the highest rung over its queue. When one group needs a much higher rung than the rest, put it on one agent and keep the light groups off that agent where the balance allows.
4. Show the team table (agent with its name from §3a, queue in order, weight, rung) together with the task board. Record it: `registry.py … add-agent … --queue <group> …` for each agent as it starts (§4), or `registry.py … queue --agent a<k> <group> …` for a team that is already running.

**The manager keeps the queues; agents see one assignment at a time.** An agent's brief carries only its first group; each later group arrives as an assignment message when the agent is free (§5). Queues are a plan, so they can change: a spec change, a failed group, or rebalancing.

**When an agent is free.** An agent is free when you are confident in its current pull request — open and no longer a draft (a held one stays a draft; with `ci: ignored` you mark it ready yourself when its separate check passed first), CI green (with `ci: ignored`, `check_sha` covers the head, or its separate check is running on this head), your verification of its head passed (`verified_sha` is the head) and the review requested (not with `reviewer: manager`); the review, or with `ci: ignored` the separate check, may still be running (fixes come first) — or when it has merged. Then:

1. Its next queued group whose dependencies are all merged, or depend only on this agent's own open pull requests, is its next assignment. Stack it on the agent's open pull request only when it builds on it (depends on it or touches the same files): the assignment carries `## Stacked on PR #<p>`, and integrate links the two into a native GitHub stack. Otherwise it starts from the default branch, so it can merge on its own.
2. Nothing ready in its queue: **rebalance**. Take the heaviest group that is ready and not started from the queue of the agent with the highest remaining load, provided the free agent's rung is at least that group's rung: `registry.py … move --group <tasks> --to a<k>`, then assign it. Log the move in `factory-run.md` and update both agents' board cards.
3. Nothing ready anywhere (everything left waits on another agent's unmerged pull request, or the milestone is done): look at the next milestone (§0c). Nothing there either, because this is the bundle's last work: prepare the next bundle (§0e). The agent stays idle (`registry.py … agent --agent a<k> status=idle`). It costs nothing while idle; the next merge or the milestone gate wakes it with an assignment.

At most three assignments are open per agent (unmerged pull requests plus the group in progress), and only one of them in progress. Never give a free agent a group that another agent's in-flight assignment shares a file with; §0 already puts such tasks in one group.

## 0c. Build ahead while the milestone's last pull requests are checked

A review or a separate check can take an hour, and an agent need not wait for it. When every task left in the current milestone is merged or in an open pull request you verified, a free agent may start a group of the next milestone:

1. **Permission.** At `whole-plan` it is given. At the other levels ask now, not after the last merge: "The last pull requests of milestone <M> are in their checks. May the agents start milestone <M+1> meanwhile?" That yes is the milestone question's answer too, so the gate does not ask it again. Convergence follow-ups never start this way; they come out of the gate.
2. **Which group.** One whose dependencies are all merged or in this agent's own open pull requests, and that shares no file with another agent's open pull request. Divide the next milestone first (§0b) so the queues exist. Stack on the agent's open pull request only when the group builds on it (§0b item 1); otherwise start from the default branch. Not when an open check covers something the group would build on and the check already reported a problem.
3. **The gate keeps its meaning.** The assignment carries a release hold until then, so `gate.py` fails its pull request and a shift skips it: give the assignment message the brief's `## Release hold` section with the condition `milestone <M> gate passed` (the pull request stays a draft that starts with `HOLD: merge only after milestone <M> gate passed`), and `registry.py … set --assignment <id> hold_until="milestone <M> gate passed"`. Verify and check the pull request as usual; `integrate` §3 says when to lift the hold.
4. **When a check fails**, its fix comes first: the agent commits its work in progress, fixes the earlier pull request, then goes back (the brief's `## Working on several assignments`), and a stacked branch rebases on the fix.

The limit of three open assignments per agent holds here too.

## 0d. Share the tries of a task that must reach a number

An agent that searches for values (`plan` §1e) measures one set after another, often for hours, while the others wait for its merge. When an agent is idle, nothing is ready for it (§0b, §0c), and the search still has at least two tries that do not depend on each other's result, let it measure some of them:

1. Read the searching agent's session for the next sets it plans (`list_events`), or ask it for two that differ in a useful way. The number of tries agreed in the plan stays the total for both agents.
2. Send the idle agent a trial job (`references/worker-brief.md` § Trial job): the base commit, the exact values of each set, the measuring command, the limits. It is not an assignment: no task, no branch, no pull request, no registry assignment, and it changes nothing on MySpec. `registry.py … note --agent a<k> "trials for a<j>-<n>: <sets>"` and `agent --agent a<k> status=running`.
3. Tell the searching agent, through `claude -p`, which sets it must not measure.
4. The team watch does not see a trial job. Look at the agent's session on the next wake-up (`references/cloud-agent-tools.md`), pass the full table to the searching agent in one message, and set the helper `idle`. The searching agent decides, writes the values and proves them with the full check on its own commit; a trial result is never that proof.
5. A ready group always wins: tell the helper to stop after its running set and assign it.

At `full` and `whole-plan` this needs no question, at `ask-each` and `merge-on-gate` ask once per search. It is worth it only when one measurement takes longer than about ten minutes.

## 0e. Prepare the next bundle while the last work is checked

When an agent has nothing left to start in the whole bundle, or the bundle's last pull requests are in their checks, prepare the next bundle, so the user's one answer can start it instead of an hour of reading that begins only after the closing. Do it once per bundle, not in light mode, and not when the user said to stop after this one.

1. `list_spec_file` on the project. A candidate is another bundle whose `tasks.md` has open tasks, or a brownfield bundle without one. None: say so in the closing summary. Several: prepare the one the user named or, without that, the one you would recommend, and name the others.
2. Read only: download its documents to `.specs/<next>/`, run the spec gate's checks (`myspec-mcp:analyze`, `plan` §1c against the default branch), and draft the groups, the team table and the cost (§0, §0b). A task that this bundle's open pull requests may change is checked again after their merge.
3. Write the findings, each doubt with its options and your recommendation, and the plan to `.specs/<next>/start-questions.md`, and one log line.
4. Ask it together with this bundle's closing questions (`integrate`'s `references/milestone-gate.md` § The gate, step 6): whether to start, and the doubts.

This is preparation, at every autonomy level: a `whole-plan` approval covers one bundle, so no agent starts, no assignment or trial is sent, nothing is claimed or written on MySpec, and no registry is created for the next bundle before the user's yes. Its spec gate must still pass after the answers.

## 1. The agent brief and the assignment message

An agent starts with zero context, and a cloud agent cannot read the plugin. Two texts carry everything, both from `references/worker-brief.md`:

- **Agent brief** (sent once, when the agent starts): repository and default branch; setup, test, lint and typecheck commands; the constitution sections that bind the work (Technology, Architecture, Testing, Coding Standards, Security); test rules, Definition of done, self-check, Factory report, where it goes, the factory board section, the direct line, Auto-fix, review round, the rules for working on several assignments, the cannot-finish rules; then the first assignment.
- **Assignment message** (each later group, sent as the doorbell): first line `Software Factory Manager: assignment a<k>-<n> for <name>: task <N1>, <N2>, …: <summary>`; every task block verbatim in dependency order; the requirements and decisions they cite; `## What already shipped`; `## Stop and report`; `## Stacked on PR #<p>` or `## Release hold` when they apply; branch, pull request title, and the blocked rule for each task.

Build both with the script, from the installed plugin's templates, never by hand and never with a generator of your own. (Observed: a manager wrote about ten such scripts in four bundles and copied them from one to the next, so its agents kept old rules after an update.) Download the bundle files first (`download_spec_file`), and once per repository give the script what every message needs:

```
B=<plugin root>/skills/dispatch/scripts/build-message.py; F=.specs/<bundle>/factory-sessions.json
python3 $B values --registry $F setup="<every setup step>" test="<command>" lint="<command>" full_check="<command>" full_check_minutes=<m> --note "Project folder: …"
python3 $B agent --registry $F --agent a<k> --tasks <N1>,<N2> --title "<summary>" --blocked-rule after --part <scratchpad>/part-a<k>-1.md --out <scratchpad>/a<k>-brief.md [--worker-key <key>] [--direct-line <session id>]
python3 $B assignment --registry $F --agent a<k> --tasks <N3>,<N4> --title "<summary>" --blocked-rule self --part <scratchpad>/part-a<k>-<n>.md --out <scratchpad>/a<k>-<n>.md [--stacked <p>:<branch>:<sha>] [--hold "<condition>"]
```

The script fills in the names, the run rules, the board, the self-check list and the shipped facts, and takes the tasks, requirements, decisions, the proposal's solution excerpts and a greenfield constitution word for word from the bundle through `build-brief.py` (whose `--requirements`, `--clarifications`, `--capabilities`, `--solution` and `--no-solution` it passes on). Values stay in `.specs/message-values.json`; run `values` alone to see them, and correct them when the project changes. Build a message before `registry.py … assign`: it takes the agent's next free assignment id.

What stays yours is `--part`: a short Markdown file with the purpose, the limits, which files another agent changes now, facts from the current code, and the sections `## Stop and report` and `## Target`. For a greenfield bundle, put the excerpts from `solution.md` there too. Do not repeat a standing rule in it.

Read the script's messages: it names every requirement and decision it could not find or did not copy, and asks for `--capabilities` when ids carry a short name (`AR-RIV-001`) that the bundle does not explain. Settle each one before you send the text. A brief without the data model got field names of the agent's own invention, so drop solution excerpts only when the tasks do not need them. Keep the agent brief under roughly 400 lines and each assignment message under roughly 250 (the script warns).

Checks that have cost a review round when skipped:
- Include every requirement id the acceptance criteria or implementation notes reference, not only the `_Requirements:_` line — a missing priority or ordering rule sends the agent to guess.
- List the test, lint and typecheck commands of every project the team may touch, taken from that project's pull-request workflow, together with ALL setup steps of that job, in order: dependency installs of sibling and shared packages, toolchain setup (for example bun). Running only the project's own install makes every test fail at import. An assignment that touches a project the agent brief did not list adds its commands.
- State the production rule: nothing fake, stubbed, or half-wired may become reachable in a production build. A consumer built ahead of its provider stays hidden or inert until the integration task wires it.
- `## What already shipped (use it, do not rebuild it)` is filled from the registry's `contract_notes`, so record there what every merged Factory report's `Notes for the manager` provides, other agents' work included, before you build the next message. A `## What already shipped` section in `--part` replaces it.
- A group that builds on a pull request that has not merged yet gets `## Stacked on PR #<p>`, with the parent's branch and its head sha; a change that may ship only after something reaches production gets `## Release hold`. Record both on the assignment (§4).
- Give every decision in the spec a place: the owner's Clarifications that bind the group, verbatim, under `## Decisions already made (do not re-decide)`.
- A task that must reach a number carries `## Target` (`plan` §1e).
- **Decision points.** When a task might need something the spec freezes or the owner has not decided — a response-shape change, a new public API symbol, a second query, a dependency, a migration beyond the one planned — add a `## Stop and report` section naming each such point and the exact condition: "if the fix needs X, do not implement it; ask it on the board as a `question` (without a board: report `BLOCKED: spec - <question with the options and your recommendation>`) for that task and finish the others". A task marked as a decision in `tasks.md` states how the agent reports its choice in the Factory report.

Naming: branch `factory/<bundle>/tasks-<N1>-<N2>-…` (`factory/<bundle>/task-<N>` for one task); one commit per task; pull request title `task <N1>, <N2>, …: <summary>` (`task <N>: <title>`), plus a split name when `tasks.md` declares one (`task 30, 31, 32: floating panel (PR 2)`). A cloud session pushes its own `claude/`-prefixed branch instead, which is why the title carries the task numbers.

## 1a. Choose each agent's model and effort

An agent runs with one rung for its whole session: the highest rung its queue needs (`references/model-and-effort.md`), `opus`/`medium` by default. Never `sonnet` above `medium`. Show the rung in the team table and pass it when the agent starts (§3). Rebalancing never moves a group to an agent with a lower rung than the group needs.

## 2. Preflight, once per run (and again after a base-branch problem)

Before the first agent starts, in the **local clone of the target repository** (not the manager's own working directory):

0. The run rules are answered and recorded under `policy` (the output style's run loop step 2). Without them, start nothing and run no build or test.
1. `cd <clone> && git remote -v && git status -sb` — confirm it is the right repository and note the branch. Ask the user for the path when no clone is at hand; never dispatch from a directory whose remote you have not just read. The clone must be a folder Claude Code already trusts (opened once interactively): `claude --cloud` stops at the folder-trust dialog in an untrusted folder, such as a fresh clone in the scratchpad.
2. Confirm the base branch is pushed: `git fetch origin <base> && git rev-parse HEAD origin/<base>`. The cloud clones the GitHub remote, not the local checkout, so unpushed commits and uncommitted files do not reach an agent — say so when the checkout is dirty.
3. Check which cloud environment the agents will get: `python3 <plugin root>/skills/setup/scripts/cloud-env.py show <clone>`. No `local` line, no `choice default` line, and no self-hosted environment agreed for this run: settle it with the user as the `setup` skill §3a says.
4. Write each brief and assignment message to a file in the scratchpad. They are passed as `"$(cat <file>)"`, never inlined.
5. Once per run, before the first agent starts: check which session tools this session has (`references/cloud-agent-tools.md` § Check what this session has), and find the repository's factory board (`registry.py … board`, then `Artifact` `list`) and start the run on it; publish one only when none exists (`board` skill §1-§3). No Artifact tools, or a refused publish: run without a board (the script then leaves the brief's `## Factory board` section out).

## 3. Choose the path

An agent lives for the whole run, so the path must let the manager send it the next assignment:

| Order | Path | When | Next assignment through |
|---|---|---|---|
| 1 | `claude --cloud` under a pseudo-terminal | The default, whenever the user allowed cloud dispatch | `claude -p "$(cat <file>)" --cloud <session_id>` |
| 2 | `cd <clone> && claude --bg "<brief>" --name "<title>" --worktree a<k> --model <model> --effort <effort> --permission-mode auto` via Bash | Cloud not allowed or refused, or the user asked for local agents | `SendMessage` to its `agent_name` from `ListAgents` |

`claude --cloud` **requires a TTY** and exits 1 in a plain background Bash call, so start an agent with `cd <clone> && script -q <typescript> claude --cloud "$(cat <brief>)" --name "<title>" --model <model> --effort <effort> --permission-mode auto </dev/null` (`<title>` from §3a; the brief must come right after `--cloud`, which takes it as its value; other flags go after the brief or before `--cloud`; details in `references/cloud-vs-local.md`). A cloud agent that finished its turn and sits idle wakes on `claude -p … --cloud <id>`, acts on it, and can open a second branch and pull request in the same session (checked on 2026-11-06 with Claude Code 2.1.319). Start several agents at once by running the start commands in parallel; pick each name first (§3a: a name depends only on its slot, so they never collide) and record each agent as its start returns (`registry.py` serialises its writes with a lock, so parallel records are never lost).

The Agent tool (`isolation: "remote"` or `"worktree"`) is not used for team agents: there is no tested way to give a finished subagent its next assignment, and it ends with the manager's session.

Every command that starts or messages a session begins with `cd <clone> &&`; the Bash tool's working directory does not carry over between calls.

**Every agent runs in `auto` permission mode**, local and cloud, so it works unattended while Claude still refuses dangerous actions. Never start an agent with `bypassPermissions` or `--dangerously-skip-permissions`.

- `claude --bg` (path 2): `--permission-mode auto` on the command; honoured.
- `claude --cloud` (path 1): `--permission-mode auto` after the brief (`claude --cloud "<brief>" --permission-mode auto`); `claude --cloud --permission-mode auto "<brief>"` fails with `Error: --cloud requires a description`; `claude --permission-mode auto --cloud "<brief>"` works too. Where the organisation or model does not offer Auto, the session starts in another mode the manager cannot see; a cloud session in Accept edits still runs unattended, because cloud sessions pre-approve file edits.
- Do not put `permissions.defaultMode: "auto"` in the repository's `.claude/settings.json`: a project-level `auto` is ignored by local sessions, and cloud sessions do not read permission settings from the repository at all.
- Auto can be unavailable: the organisation turned it off (`permissions.disableAutoMode`), the model does not support it, or it was switched off server-side. Then stop and ask the user, with `AskUserQuestion`, which mode agents should use.

Never run more agents than `policy.team_size`.

## 3a. Name each agent and set its session title

Every agent has a person-style name, and its session's title is that name — never the title the AI makes up from the brief (it names the session after the first task, for example `Clean up internal/fdprobe`, which says nothing about which agent it is and changes meaning as the agent takes other work). This section is the one source of truth for names and titles.

1. **Pick the name** before the session starts: `registry.py … name --agent a<k>` (add `--replace` for a replacement session) prints the name, the title and the worker id, tab-separated: `Ada	Ada (a1)	w:a1`. Names come from the script's list of computing pioneers and depend only on the slot (a1 → Ada, a2 → Linus, a3 → Grace, …), so names picked for agents started in parallel never collide; they are unique for the run; the user may choose others (`add-agent --name`, one capitalised word). A replacement session keeps the slot's name: `Ada (a1.r2)`.
2. **Use the name everywhere the agent appears**: the agent brief opens `factory <bundle> agent Ada (a1)` and tells the agent "You are Ada"; every assignment message names it (`… assignment a1-2 for Ada: …`); the board card, the team table, the run log and your reports say `Ada (a1)`. Ids stay as they are for matching (`a1`, `w:a1`, `a1-2`).
3. **Set the title when the session starts**: pass `--name "<title>"` on the start command (§3). The cloud keeps it as the session title instead of making one up: `claude --cloud "<brief>" --name "Grace (a3)" …` printed `Created cloud session: Grace (a3)` (checked on 2026-11-06 with Claude Code 2.1.319).
4. **Check it took**: the start output's `Created cloud session: <title>` line shows the title the session got. When it is not `<title>` (an older CLI without `--name` for cloud sessions), use `set_session_title` when this session has it (`references/cloud-agent-tools.md`); otherwise rename the session with `cd <clone> && claude -p "/rename <title>" --cloud <session_id> </dev/null` — delivered, but not confirmed to rename a cloud session — and ask the user once, with `AskUserQuestion`, to check the title on claude.ai/code (with Remote Control connected, `ListAgents` shows it). If it still differs, tell the user once, keep the name in the brief, the board and the registry, and record what the session shows: `registry.py … agent --agent a<k> cloud_title="<shown title>"`.
5. A local `claude --bg` agent takes `--name "<title>"` as its display name, which is also its `ListAgents` name: record it as `agent_name`.

## 4. Start the team and record

For each agent, first name it (§3a). With a board, then pick its key and create its board documents (`board` skill §4 steps 1-3). Build the brief with `build-message.py agent` (§1; `--worker-key` fills its `## Factory board` section). Check the filled brief (`scripts/message-ready.py <file> --kind agent`, joined to the start command with `&&`). Then start the session, and immediately, before the next one:

1. Capture the session id and URL from the command output (`Created cloud session:`, `View:` and `Resume with:` lines) per `references/session-registry.md`. Strip terminal escapes before matching. Check the title and rename the session when needed (§3a step 4). With Remote Control connected, also run `ListAgents` once the session appears and record its listing name (`agent_name`).
2. Record the agent, its rung and its remaining queue, then its first assignment — never by editing the JSON by hand:
   ```
   registry.py … add-agent --agent a<k> --name <name> --path cloud-cli --session-id <id> --url <url> --started-at <now> --worker-key <key> --model <model> --effort <effort> --queue <group> <group> …
   registry.py … assign --agent a<k> --tasks <N1>,<N2> --title "<summary>" --branch factory/<bundle>/tasks-<N1>-<N2>
   ```
   Then mark the first group in progress on the task board as §5 step 5 says. `add-agent` records the agent's name, title (`Ada (a1)`) and worker id `w:a1`; `assign` prints the assignment id (`a<k>-1`) and drops the group from the queue. Add `session_url` to `board/w:a<k>`. For a stacked assignment also `set --assignment <id> stacked_on=<p>@<parent head sha>`, and for a held one `hold_until="<condition>"`. A start whose id could not be captured is recorded with `--session-id unknown`; ask the user for the session URL, then `registry.py … agent --agent a<k> session_id=<id> url=<url>`.
3. Add a line to the run log `.specs/<bundle>/factory-run.md` (`registry.py … log --run-log <path> "<text>"`).
4. Watch every open assignment of the team with ONE `Monitor` on the tested script, not one per assignment and not a hand-written loop. Start the whole team first, then arm it once with every assignment:

   ```
   registry.py … watch-command        # prints the whole team-watch.sh command
   Monitor({
     command: "<that output, unchanged>",
     description: "factory <bundle> team: branches, PRs, checks and reviews",
     timeout_ms: 3600000
   })
   ```

   Never type or change that command yourself: it takes the reviewer, `--ci-ignored`, the tick, and each open assignment's label, title prefix and `assigned_at` from the registry. (Observed: a colon typed into one title prefix ended the whole watch.) With one open assignment and no board (light mode), use the background wait in the `watch` skill §2 instead of a Monitor.

   It ticks only when the run has a board and an assignment is `running` or `pushed` (it replaces a separate `board-tick.sh` Monitor); pass `--tick 0` when no agent is working all the same. When an assignment is added (§5) or its tasks change, record that first, TaskStop the Monitor and arm it again with the output of a new `watch-command`; a merged or closed one drops out by itself. A restart replays nothing the watch already printed; after a session restart or compaction run `watch-command --fresh` once to see every assignment's current state. Each line is a `pr-watch.sh` line tagged `[<name> a<k>-<n>]`. Nothing is printed until the pull request exists: a silent watch right after an assignment is normal. (`watch-command --branches` adds lines for new branches, other agents' included; use it only when this session has no cloud session tools.) From then on it prints one line per change; with `--registry`, a merge you recorded (`set … status=merged`) ends its label silently, so record it in the turn that merges, and a `done: … MERGED` line means someone else merged; adds `approved_head=yes|no|none` for the reviewer (the gate is `approved_head=yes`, not `review=APPROVED`); with `--rerequest`, re-requests that reviewer when the head moves and no request is pending; prints `github-unreachable (…)` when a GitHub call fails (the state is unknown, not empty — never report "no branch" or "no PR" from such a line), and exits by itself once the pull request is merged or closed. It stays silent while checks are still running; a line is a transition to act on (the `watch` skill §3), and a line that needs no action gets no tool call and no message. Re-arm it on expiry without telling the user; when a whole window passed with no line while an agent should have pushed, check the state directly: the branch, and the agent's session (`references/cloud-agent-tools.md`).
5. With a board, read it on every `board-tick` line and on the team watch's expiry (the `watch` skill §3). When no agent is working any more, re-arm the team watch with `watch-command --tick 0`.
6. Where this session has `send_message`, test the direct line with each agent once and record the result (`references/cloud-agent-tools.md` § Talk to an agent directly).
7. (Not with `ci: ignored` and `reviewer: manager` together: nothing would wake the agent.) Confirm Auto-fix is on for each pull request as it appears (the brief asks the agent to enable it). If an agent reports it unavailable, or the pull request was opened by the manager, ask the agent to watch it (`claude -p "watch PR #<n> and auto-fix CI failures and review comments" --cloud <session_id>`) or run `/autofix-pr` from the branch. Record it with `registry.py … set --assignment <id> autofix=on`. See `references/worker-channels.md` for what Auto-fix does and does not cover.

Post the task board and the team table to the user with the session URLs.

## 4b. A spec-drafting job before the gate

The one thing an agent may do before the spec gate passes, and only when the user agreed to it: compare the code with the spec and draft spec text (`plan` §1c). It is not an assignment: no task numbers, no pull request, nothing merged.

- Brief: the bundle's documents, the questions to answer, `file:line` evidence for every statement, and these limits: change no product file; put drafts only under `spec-draft/` on a branch named `factory/<bundle>/spec-draft` (the cloud may prefix it `claude/`); open no pull request; end the turn with `spec draft ready: <branch>@<sha>`.
- Record it: `registry.py … add-agent` as for any agent, then `note --agent a<k> "spec draft: <branch>"`. The same session becomes the team's first agent when the gate passes, and gets the standing brief then.
- Collect: copy the drafts to `.specs/<bundle>/draft/`, check them as the `integrate` skill's `references/milestone-gate.md` § Reconcile the spec says, put every decision to the user, and upload what they approve.
- Clean up once the text is on MySpec: delete that branch on GitHub (`git push origin --delete <branch>`) after checking that it holds nothing but `spec-draft/`.

## 5. Next assignments

Whenever an agent becomes free (§0b): at `merge-on-gate` and above, send the next group from its queue in the team plan the user approved straight away, with a one-line notice; ask first only at `ask-each`, or, below `full`, when the group is not the planned one (a rebalance, a re-grouping, a group added since the approval). A small follow-up under `follow_ups: small` and what a standing permission covers need no question at any level (`references/session-registry.md`, Run policy):

1. Pick the group (§0b), build the assignment message (`build-message.py assignment`, §1) into `<scratchpad>/a<k>-<n>.md`.
2. With a board, write an `assign` entry in `mail/sfm~w:a<k>` (assignment id, tasks, branch; the text stays short, the full message goes in the doorbell) and update `board/w:a<k>` (`assignment`, `queue`).
3. Send it, only when the file is complete: `cd <clone> && python3 <plugin root>/skills/dispatch/scripts/message-ready.py <scratchpad>/a<k>-<n>.md --kind assignment && claude -p "$(cat <scratchpad>/a<k>-<n>.md)" --cloud <session_id> </dev/null` (a local agent: `SendMessage` to its `agent_name`).
4. `registry.py … assign --agent a<k> --tasks … --title … --branch …`, a log line, and re-arm the team watch with a new `watch-command` (§4 step 4).
5. Claim it on MySpec's task board: `set_task_status` with the group's `task_ids`, `status: in_progress` and `expected_versions` from `list_tasks`, then `update_tasks` with `assignee_user_id: "me"` (the account running the factory) and `add_labels: ["agent:<name>"]`. The `agent:` label is the ownership signal both plugins honour: the `myspec-mcp:implement` skill never picks up a `[-]` task that carries one, so a collaborator does not build it twice. The manager is still the only writer of `tasks.md`; agents never change a status. Where the task board is off, skip this step.
6. Release what is no longer being built: whenever a group's tasks leave an agent without being done (the group is stopped after a second failure, re-grouped, dropped at a spec change, or left open when the run closes), `set_task_status` them back to `pending`, then `update_tasks` with `assignee_user_id: null` and `remove_labels: ["agent:<name>"]`. A task that moves to a replacement session keeps its claim (same name, same label).

Run the `integrate` skill for each pull request as it becomes ready; merge any ready pull request that depends on no unmerged one straight away. A pushed branch is not a finished assignment: agents keep committing after the first push, so wait for the pull request, or for commits to have stopped. The milestone gate (`integrate` §6) runs when the milestone's last task is `[x]`; during it agents idle unless they already build ahead (§0c), and after it passed (below `whole-plan`: after the user's yes) the same agents get the next milestone's groups (§0b, divided again).

## Channels to a running agent

`references/worker-channels.md` lists every way the manager can talk to, watch, or take over an agent session, with what each one proves. `references/cloud-agent-tools.md` says in which exact scenario to use each of Claude Code's session tools on a cloud agent: check its status, read its session, stop it, rename it, archive it. Read both before improvising a check.

## Relaying between agents

Read each `## Factory report`, each board report and each first push as you see it (the team watch reports pull requests, not pushes). When one agent's output fixes something another agent must match — an internal event payload, a service or subject name, a response wrapper, the unit of an offset, an error `reason` — send that agent the exact facts straight away: a `relay` entry on the board plus a doorbell that repeats it, or without a board the facts themselves, over the direct line (`send_message`) when it is on for that agent, else through the doorbell channel of the `board` skill §5. Record them under `contract_notes` for later assignments (`registry.py … contract <key> "<fact>"`). Couplings found only at integration cost both branches a rework.

## Steering

For a running agent, prefer one follow-up over a new session. A follow-up waits for the agent's running turn to end; when the work must stop now, interrupt first (`references/cloud-agent-tools.md` § Stop work that is going wrong). With a board, write the follow-up as a `steer` (or `answer`, `decision`) entry in `mail/sfm~w:a<k>`, then send the same full text as its doorbell; the agent's cursor and `ack` show it arrived and was acted on. The channel and the reasons are the `board` skill §5's:

- A cloud agent: `claude -p "$(cat <message-file>)" --cloud <session_id> </dev/null`, with the id from the registry. Never `SendMessage` to a cloud session: it left cloud workers waiting on a human until the owner opened them.
- A question to a cloud agent, or a fact it needs, can go over the direct line (`send_message`) when it is on; work, decisions and corrections always go through `claude -p`. Without the direct line, ask through `claude -p` and read the answer with `list_events` (`references/cloud-agent-tools.md` § Talk to an agent directly).
- A local `claude --bg` agent: `SendMessage` to its `agent_name` from `ListAgents`.
- Write every message so the agent can act on it without opening the board or asking back: the assignment it is about, the failing output or review item, what to change, the commands, one push, the report update, the review re-request. Say where the answer goes: the board when there is one, the direct line when it is on, else the pull request, the branch, or one message in its session that starts `answer a<k>-<n>:`.

Record the message and the channel with `registry.py … note --assignment <id> "<text>"` (or `--agent a<k>` for one about the agent itself).

## Replacing an agent

An agent keeps its slot (`a<k>`) and name for the run; its session can be replaced. Read `references/replacing-an-agent.md` when an assignment failed, a session ended or answers out of context, an agent reported `BLOCKED: spec` or asked a spec question, or an agent leaves the team. The limits: one replacement per failed group, one rung higher; a second failure of the same group stops that group; two consecutive failures across the team stop all new assignments until the user decides.
