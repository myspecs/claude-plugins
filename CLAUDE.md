# Agent Instructions

Guidelines for developing and maintaining the plugins in this marketplace.

## Plugin structure

```
plugins/<plugin-name>/
├── .claude-plugin/
│   └── plugin.json           # metadata: name, description, version, author, license, keywords
├── .mcp.json                 # optional: MCP servers this plugin registers
├── skills/
│   └── <skill-name>/
│       ├── SKILL.md          # frontmatter (name, description) + instructions
│       └── references/*.md   # optional supporting docs
├── README.md
└── LICENSE
```

Only `plugin.json` goes inside `.claude-plugin/`. Skills, commands, agents, hooks, and `.mcp.json` live at the plugin root.

## Version management

- Bump the version in `plugin.json` on every change to plugin files other than `README.md` or `LICENSE`. That includes SKILL.md files, reference docs, `.mcp.json`, and `plugin.json` itself. Patch for edits to existing skills; minor for a new skill or a new MCP server; major for a breaking change to how users invoke the plugin.
- Reason: Claude Code caches plugins per version under `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/`. An unbumped change is never picked up by `/plugin update`.
- Semantic versioning `MAJOR.MINOR.PATCH`; documentation-only edits to README or LICENSE need no bump.

## Marketplace registration

Every plugin must be listed in `.claude-plugin/marketplace.json`:

```json
{ "name": "my-plugin", "source": "./plugins/my-plugin" }
```

The marketplace `name` is `myspec`, so plugin ids are `<plugin>@myspec`. User-facing installation and troubleshooting live in `README.md`; keep development guidance here and do not repeat it there.

## Documentation requirements

READMEs are for users; this file is for developing the plugins. Do not repeat content between them.

- Root `README.md`: what each plugin does, how to install and update them in Claude Code, and troubleshooting.
- Plugin `README.md`: Overview, Features, Prerequisites, Installation (marketplace add, install, restart, sign-in, verify, update or remove), Components, Usage examples, Configuration, Troubleshooting, License. Write in plain language.
- Troubleshooting in READMEs covers problems a user can see and fix. Internal quirks that skills already handle (CLI flag conflicts, TTY wrappers, branch prefixes, session title rewrites) go in the skill's `references/` or in the conventions below, not in a README.
- Local development (installing from a path, validating) is covered under Validation below.

`SKILL.md` frontmatter:

```yaml
---
name: skill-name
description: What the skill does, then the kinds of request and the errors that should trigger it.
---
```

Skill names are lowercase with hyphens and do not repeat the plugin name. Only each plugin's `setup` skill is a slash command (`/<plugin>:setup`, `user-invocable: true`); every other skill sets `user-invocable: false` in its frontmatter and is started by Claude from its description. Set the key explicitly in every new skill. A description says what the skill does, then the kinds of request and the exact error strings that should start it. Name each kind of request once instead of listing similar phrases, and put the most important triggers first: Claude Code cuts long descriptions in its skill list. Put long tables and verbatim formats in `references/` and link them from SKILL.md.

## MCP server integration

- Declare servers in `.mcp.json` at the plugin root:

  ```json
  { "mcpServers": { "myspec": { "type": "stdio", "command": "npx", "args": ["-y", "@myspec/mcp-server"] } } }
  ```

- Never put credentials or `${ENV}` references to credentials in plugin config. Stdio servers inherit the environment of the shell that launched Claude Code, so users export tokens there.
- Tools from a plugin server are named `mcp__plugin_<plugin>_<server>__<tool>`; for this plugin, `mcp__plugin_myspec-mcp_myspec__<tool>`. State the prefix once per SKILL.md and use bare tool names elsewhere.

## MySpec facts

- npm package `@myspec/mcp-server`, bin `myspec-mcp`. `latest` is the stable release; `next` is a prerelease from every merge to main. Requires Node 22+.
- Skills and READMEs target the production MySpec platform only (`auth.myspec.dev`, `app.myspec.dev`). Do not document dev or staging environments, `--user-auth-url`, or `MYSPEC_USER_AUTH_URL` in any skill, reference or README.
- CLI: `serve` (default), `auth login [--org <slug>] [--paste]` (alias `login`), `auth logout` (alias `logout`; keeps a file-based `apiToken`), `auth status` (non-interactive; exit 2 when signed out), `reverse --root <dir>`, `--version`. Which release added which tools, and the current `latest`: `plugins/myspec-mcp/skills/implement/references/mcp-tools.md`.
- Environment: `MYSPEC_API_TOKEN` (0.3.0+), `MYSPEC_DOWNLOAD_ROOT`, `MYSPEC_ACCESS_TOKEN` (`reverse` only).
- State: `~/.myspec/settings.json` (non-secret), `~/.myspec/oauth_creds.json` (mode 0600).
- Spec file paths on the platform are rooted at `specs/` or `openspec/` with at most three directory levels below the root. `download_spec_file` mirrors them under `.specs/` locally.
- `update_spec_file` takes `expected_version` (the `content_version` from the read the body was based on).
- The platform parses every checkbox in a `tasks` file into its task board and writes statuses with `set_task_status` (`[ ]` pending, `[-]` in progress, `[x]` done); planning fields (assignee, priority, labels, cycle, dates, relationships) live on the board (`update_tasks`). The task tools fail with "the task board is turned off" where the board is off.
- Decision tools (1.1.7+): `record_decision`, `list_decisions`, `get_decision`, `update_decision` (takes `expected_version`). Decisions are never deleted, only superseded; MySpec chat decisions are read-only.
- Artifacts are versioned multi-file bundles (website prototypes) per project; specs link them with `[Name](artifacts/<slug>)`. No artifact or task events exist on the project stream.
- Source of truth for tool behaviour: `projects/mcp-server/src/server/tools/*.ts` in the myspec-monorepo; document formats: the `.prompty` templates under `projects/ai-agent/src/modules/agentic-workflow/workflows/*/prompts/templates/`.

## Validation

Before committing:

```bash
python3 -m json.tool .claude-plugin/marketplace.json
python3 -m json.tool plugins/myspec-mcp/.claude-plugin/plugin.json
python3 -m json.tool plugins/myspec-mcp/.mcp.json
claude plugin validate --strict .
claude plugin validate --strict plugins/myspec-mcp
claude plugin validate --strict plugins/myspec-factory
python3 -m unittest discover -s tests/myspec-factory -v   # the factory scripts
```

`claude plugin validate` does not inspect `output-styles/`; check those by activating the style in a headless probe (`--settings` does not apply it; use `.claude/settings.local.json` in a scratch repo).

Then install locally (`/plugin marketplace add /path/to/claude-plugins`, `/plugin install myspec-mcp@myspec`), restart, and confirm `/mcp` shows `myspec` connected and the skills appear.

## Git workflow

- Conventional commits: `feat:`, `fix:`, `docs:`, `refactor:`, `chore:`.
- Mention the version bump in the commit body when one is included.
- Commit and push only when asked.

## SDD conventions the plugin defines

The platform emits `- [ ]`, parses every checkbox into its task board, and owns status writes. Keep every skill consistent with these rules:

- Status changes go through `set_task_status` with `expected_versions` from `list_tasks`: `[-]` when work starts, `[x]` when it is verified done. Only when the task board is off, edit the marker with `update_spec_file` and `expected_version`. No markers other than `[ ]`, `[-]`, `[x]`, and no checkbox lines that are not tasks (the board would count them).
- Extra information goes in indented sub-bullets under a task (`- Clarification:`, `- Progress:`, `- Merged:`) or in trailing sections (`## Clarifications` in requirements.md, `## Milestone N: Convergence` in tasks.md; a `## Branch Plan` written by myspec-factory 1.x is still read, each lane as one group, but never written). Never new annotation lines or inline markers.
- Local, gitignored state lives in `.specs/<bundle>/progress.md`.
- Analysis is read-only; remediation needs approval and is append-only.
- The user's answers to spec questions are recorded through the `decisions` skill, in addition to the spec write-back. Every skill that asks a spec question points to it.
- Commits happen only when the user opts in at the start of a loop.

## myspec-factory conventions

How the manager and its team of agents behave lives in the output style and the skills. This section lists only what a change must keep intact; when one of these rules changes, update every file that states it.

- The output style is never `force-for-plugin` (users opt in) and is always referenced as `myspec-factory:Software Factory Manager`; the bare name does not resolve.
- Safety rules every skill keeps: auto-merge is never enabled in any form (per-pull-request Auto-fix is fine; it never merges); merges happen only under the run `policy` or by the user, through the ready-to-merge gate (`integrate` §3); `gate.py` runs before every merge and before every question that asks for one, also without CI or a reviewer; nothing installs, builds, tests or starts before the run rules are answered; no agent starts and nothing is assigned until the spec gate passes (the one exception: a spec-drafting job the user agreed to, `dispatch` §4b); the manager is the only writer of `tasks.md` and of task statuses (`set_task_status`; agents never change one); every question to the user goes through `AskUserQuestion`, and one that closes unanswered is never taken as a yes (the output style, An unanswered question is not an answer); no autonomy level, `follow_ups` value or standing permission lifts any of these.
- One source of truth per topic; other files point to it instead of restating it: task grouping and weights (`dispatch` §0), team size, division and rebalancing (`dispatch` §0b), replacing an agent (`dispatch`, Replacing an agent), agent paths and cloud mechanics (`dispatch/references/cloud-vs-local.md`), Claude Code's session tools on cloud agents, with the scenario for each (`dispatch/references/cloud-agent-tools.md`; the agents' own share is restated in the brief's `## Session tools`, because agents have no plugin), the agent brief and assignment message (`dispatch/references/worker-brief.md`), the registry (`dispatch/references/session-registry.md`), agent model and effort (`dispatch/references/model-and-effort.md`), the run rules, what `ci: ignored` and `reviewer: manager` mean, what `whole-plan` covers and where it stops, and what counts as a small follow-up (`dispatch/references/session-registry.md`, Run policy), building ahead of a milestone gate (`dispatch` §0c), preparing the next bundle (`dispatch` §0e), starting the separate check early and checking two pull requests together (`integrate/references/independent-check.md`), when a milestone gate passed (`integrate/references/milestone-gate.md`), light mode (the output style), choosing the cloud environment (`dispatch/references/cloud-vs-local.md`; saved per clone in `.claude/settings.local.json` through `setup/scripts/cloud-env.py`, which never prints another setting; the choice to keep the account's default is `cloud_env` in `.specs/factory-policy.json`, a file `registry.py` also writes, so each script keeps the other's keys), the review of a pull request (`integrate/references/review.md`), the independent check with its time limit, and when a checker is used again or finished (`integrate/references/independent-check.md`), archiving finished agent and checker sessions (`dispatch/references/cloud-agent-tools.md` § Close a finished session; `registry.py finished-sessions` lists the agents'), tasks that must reach a number (`plan` §1e: room, tries, fallback; `dispatch` §0d: sharing the tries), restarting the manager for an update (`dispatch/references/session-registry.md`, Restart the manager), when the manager reads the rules again (the same file, Read the rules again; `registry.py` compares `plugin_version` with `plugin.json` and prints `PLUGIN CHANGED`), the factory board (the `board` skill).
- The team model: a fixed team (`policy.team_size`) of long-lived, named agent sessions whose session title is the agent's name (never the AI-generated one), one assignment (group, branch, pull request) in progress at a time and at most three open per agent, the next stacked on the agent's own unmerged pull request only when it builds on it (a native GitHub stack, merged as one unit with `gh stack merge` after `gate.py` passes on each of its pull requests); the manager keeps the queues and sends each next assignment through the doorbell channel (`claude -p … --cloud <id>`; `SendMessage` only for local `claude --bg` agents). Agent-tool subagents are never team agents. Only an assignment message from the manager adds tasks to an agent's work (the authority rule in `protocol.md` and `worker-brief.md`).
- Cross-skill contracts that change together: pull-request titles `task N1, N2, …:`, `task N:` (matched by `pr-watch.sh` and `integrate`; `lane L:` is read only for 1.x pull requests); agent names and session titles (`<name> (a<k>)`, `.r2` for a replacement; `registry.py`'s `NAMES` and `name` subcommand, `dispatch` §3a, the shift prompt, the board's `name`/`agent_title`); the agent brief's first line `factory <bundle> agent <name> (a<k>)` and the assignment message's first line `Software Factory Manager: assignment a<k>-<n> for <name>: …`; agent worker ids `w:a<k>` (`.r2` for a replacement session) and assignment ids `a<k>-<n>` (`registry.py`, the board protocol and template, the brief); the registry's `team` layout (`registry.py`, `session-registry.md`); the `assign` message kind (`protocol.md`, `sample-calls.md`, the brief, the template); the `## Factory report` format (brief, `integrate`); the direct line (the brief's `Direct line:` line and `## Session tools`, and `cloud-agent-tools.md` § Talk to an agent directly): the first line `<name> (a<k>) to Software Factory Manager: <kind> a<k>-<n>:`, its kinds, and the rule that `send_message` never carries an assignment, a decision or a correction; the board's database layout (`board` skill `references/protocol.md`, `references/sample-calls.md`, `templates/factory-board.html`, and the brief's `## Factory board` section); the run rules `ci`, `reviewer`, `small_fixes`, `follow_ups`, `autonomy`, `permissions`, `local_work`, `run_mode` (`registry.py`'s `POLICY_VALUES`, `session-registry.md`, the brief's Repository lines, `gate.py --ci/--reviewer/--check-sha`, `pr-watch.sh --ci-ignored`); the `## Independent check` comment, its verdicts and its `- Full check: … -> exit <code>` line (`independent-check.md`, `check-wait.sh`); the draft pull request with `- Test run: running since …` that an agent opens before its own full check under `ci: ignored`, and `draft=false` as the sign that it passed, or that the manager marked it ready because the separate check passed first (`gate.py --own-check`, which reads the first exit code of the report's `- Test run:` line) (`worker-brief.md`, `independent-check.md`, `integrate` §1, `watch` §3, `gate.py`'s draft check); the title prefix, label and options that `registry.py watch-command` prints and `team-watch.sh` accepts; the `## Target` section and the trial job with its first line `Software Factory Manager: trials for a<j>-<n>, for <name>` (`worker-brief.md`, `dispatch` §0d, and the authority rule in `protocol.md`: it adds no task); the `HOLD:` first line and the brief's `## Release hold` and `## Stacked on PR #<p>` sections, also used for work built ahead of a milestone gate (`worker-brief.md`, `dispatch` §0c, `integrate` §3, `milestone-gate.md`, `gate.py`, and the authority exception in `protocol.md`); the model and effort ladder (`model-and-effort.md`, `registry.py`'s `LADDER`, and the shift prompt in `shift` step 4, which restates it because a routine has no plugin); `sonnet` never runs above `medium` effort.
- Registry state, including the team, assignments, queues, the board link, run key and worker keys, is written through `skills/dispatch/scripts/registry.py`, never by hand; board data is written with `ArtifactData` as the `board` skill shows. Stream token URLs are never stored anywhere; keep `registry.py`'s refusal of them.
- Monitors use the tested scripts in `skills/watch/scripts/`; skills never describe hand-written loops, and the manager never types the `team-watch.sh` command (`registry.py watch-command` prints it). A script prints `github-unreachable` for a failed GitHub call, and skills treat it as unknown state. Test script changes against a real repository before committing (`bash -n`, then a run against a merged pull request and a finished merge commit; `team-watch.sh` with one merged and one open pull request and `--tick 1`, checking no `pr-watch.sh` is left running after it is killed).
- Token economy: every manager wake-up re-reads its whole context (hundreds of thousands of tokens late in a run), so the watch scripts print only transitions the manager acts on (never a pending-check count, anything before the pull request exists, or a merge the registry already records), the team is watched by one `team-watch.sh` Monitor, post-merge runs by a background Bash command, the event feed stays open only while the spec can change, the board is read on ticks and loop steps rather than on every watch line, an agent's session is checked only in the scenarios of `dispatch/references/cloud-agent-tools.md` (a status before a transcript), detail that only some runs need lives in a `references/` file with a short stub under its old heading, and every manager `Agent` call passes `model` (`model-and-effort.md` § Manager subagents; never `fork`). Keep these when changing a skill or script.
- Task ownership is one signal across both plugins: the factory claims an assignment's tasks with `[-]`, assignee "me" and an `agent:<name>` label, and releases them (pending, unassigned, label removed) when they leave an agent undone; `myspec-mcp:implement` never picks up a `[-]` task with an `agent:` label or another assignee.
- Task statuses go through `set_task_status` (`[-]` when an assignment starts, `[x]` right after the merge), with `tasks-mark.py --done` only as the fallback where the task board is off. `Merged:` notes and spec corrections are written once per milestone (`integrate` §4; `tasks-mark.py --merged-from` reads the registry); a `- Clarification:` is written at once, because agents build from it.
- The manager never reads a pull request's diff itself: a subagent does by default, else a cloud session or a local agent (`integrate/references/review.md`, the one source). `registry.py` refuses a `verified_sha` without `verified_by`; keep that refusal.
- The merge gate and the document edits use the tested scripts in `skills/integrate/scripts/` (`gate.py`, `migration-check.py`, `tasks-mark.py`, `clarify.py`, `spec-scan.py`; Python 3 standard library). `gate.py`, `migration-check.py` and `spec-scan.py` are read-only and never check out or switch branches; the document scripts change only the local copy, which is still uploaded with `expected_version`. Test changes with `python3 -m py_compile`, then `gate.py` against a merged and an open pull request, `migration-check.py` against a throwaway repository with a migration that sorts first, and the document scripts on copies of real bundle files (the result must match a hand edit byte for byte).
- Test a factory board change on a throwaway board with a `claude --bg` agent given two assignments in a row (`claude -p` sessions have no Artifact tools), then delete the board.
- Test `build-brief.py` on real bundles of both id styles: ids unique in the document, and ids numbered per capability with short names (`AR-RIV-001`); it never drops an id without a message.
- `build-brief.py` copies the standard subsections of a proposal's `## Technical Solution` and names the others; try a change on proposals with other headings too. `message-ready.py` runs before every brief, assignment, check and review message is sent; its placeholders and sections must exist in `worker-brief.md`, `independent-check.md` and `review.md` (a test compares them), so change the template and the script together.
- `build-message.py` builds those messages from the same reference files at run time, so their text lives only there: the Markdown templates, and the `[key]` lines in the `text` block of `independent-check.md` and `review.md`. It stops when a line it fills is gone. After a change to one of these files, run its tests and build each kind once from a real bundle. Skills never tell the manager to fill a template by hand or to write a generator.
- `check-wait.sh` prints `minutes=`, which goes into `.specs/check-sessions.md` as `last:` and sets the next check's time limit (`independent-check.md`).
- Refer to the other plugin's skills by name (`myspec-mcp:implement`), never by relative path; plugins are cached in separate version directories.

## Writing style for skills

- Instructions are for Claude: imperative, with explicit stop conditions. State the goal, the constraints and how to check the result. Use ordered steps and exact commands only where the order or the command matters (sign-in, merges, writes with `expected_version`, cloud session commands).
- Interactive commands (browser login, long-running bridges) are handed to the user, not run in a foreground Bash call.
- Never instruct Claude to force a write by omitting `expected_version`.
- A skill writes to a target repository's `CLAUDE.md` or `AGENTS.md` only inside its own plugin's block: `<!-- <plugin name>:start -->` … `<!-- <plugin name>:end -->`, one `- Key: value` line, no heading. It never writes inside another plugin's block or outside its markers, replaces its block in place, and writes and commits only with the user's agreement.
- A block holds only what must survive across sessions and clones and cannot be rediscovered: `myspec-mcp` → ``- Project: <name> (`<id>`)``, `myspec-factory` → `- Board: <url>`. Everything else is rediscovered each session (bundle, reviewer, required checks) or is a preference asked per run (the factory `policy`), and stays in gitignored `.specs/` or memory.
