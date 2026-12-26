# Review of a pull request

Every pull request is reviewed before it merges, whatever CI or a review bot says, and **the manager never reads the diff itself**. It gives the review to a reviewer and keeps the short result. This holds for every size of pull request, at every autonomy level and in light mode. (Observed: a manager that read each diff itself filled its context four times in seven hours.)

What the manager may read itself: the pull request's title, description and Factory report, the list of changed files (`gh pr diff <n> --name-only`, `git diff --stat`), the review's result, and the few lines a finding names (`git show <sha>:<file> | sed -n '<a>,<b>p'`) when it must decide about that finding.

## Who reviews

| Reviewer | When | How |
|---|---|---|
| Subagent of the manager | The default | One `Agent` call with `model` from the dispatch skill's `references/model-and-effort.md` § Manager subagents and `effort: "medium"`, never `fork`. The prompt is one sentence: `Read <absolute path of the message> and do exactly what it says; your final message is the report it asks for.` |
| Cloud session | Subagents are missing or were refused, a subagent failed twice on this head, the diff is too large for one subagent, your context is almost full, or the user asked for it | An active checker, else a new one, chosen, started and recorded as `independent-check.md` § Which checker says; a review counts as one of its five checks. With `ci: required`, below `full`, ask the user before you start a new one |
| Local agent (`claude --bg`) | The same cases, when the cloud is not allowed or refused, and only with `local_work: allowed` | `claude --bg "$(cat <message>)" --name "Review PR #<n>" --model <model> --effort medium --permission-mode auto` in the clone; `claude rm <id>` once its result is recorded |

A reviewer never reviews a change it wrote or helped to write, so an agent of the team is never the reviewer of its own pull request.

## Steps

1. Build the message: `build-message.py review --registry <F> --pr <n> --tasks <N1>,<N2> --by subagent|cloud|local --out <scratchpad>/review-<n>.md`. It fills the template below with the criteria, the decisions, the constitution and the test checklist. Options: `--focus <file>` for what this change makes risky (authorization, concurrency, ordering, what is published before commit) and what is already known; `--compare 41,43` for open pull requests that share a contract with it; `--again-from <verified sha>` with `--findings <file>` after the agent pushed fixes, for a review of the new commits only.
2. Send it. For a subagent, do other work meanwhile. For a cloud or local reviewer, note the time and wait in the background: `<plugin root>/skills/watch/scripts/check-wait.sh <clone> <n> <full head sha> --kind review --since <time> --max-minutes 45`, with `run_in_background: true` and `timeout: 7200000`.
3. Read the result. `pass`: record it at once, `registry.py … set --assignment <id> verified_sha=<full head sha> verified_by=<subagent:<model> | cloud:<session id> | local:<id>>`; the script refuses a `verified_sha` without the reviewer. `fail`: send the findings to the agent. `unfinished`, or no result after ten minutes without progress: discard it and start one more review of the current head; never merge on a missing report.
4. Findings are the reviewer's opinion until you decide. A finding that depends on why the agent did something: ask the agent first (the dispatch skill's `references/cloud-agent-tools.md` § Talk to an agent directly). Behaviour beyond the requirements is a deviation: `integrate` §2 item 5.

**A new head without a new change.** Only documentation changed: nothing to do, the gate accepts it. The branch was only updated with the default branch: compare `git diff origin/<base>...<old head> | git patch-id --stable` with the same command for the new head. The same first value: `set … verified_sha=<new head> verified_by=same-diff`. Different: review again with `--again-from`.

**A review and the full check are two things.** With `ci: ignored`, the separate check (`independent-check.md`) proves that the project works; its reading of the criteria is a second pair of eyes and never replaces the review.

## Template

```markdown
Review pull request #<n> of <owner/repo> at commit <full head sha>. You did not write this change. You only read: never run its tests, builds or programs, never push, commit, edit, approve or merge anything, never start other work.

1. <where and how to read the code>
2. `gh pr view <n> --repo <owner/repo> --json title,body,comments`: the Factory report is at the end of the description, or in the newest comment whose first line is `## Factory report`. It is a claim, not evidence. Its `- Revert checks:` line must name every new or changed test.
3. The change is `git diff <base sha>...<full head sha>`. <what this review covers>
4. For each acceptance criterion below, as the decisions change or explain it: find the code that meets it and the test that names it, and decide from the test code whether that test would fail if the behaviour were broken or reverted. A criterion without such a test is a gap, unless the report says why it cannot be tested automatically.
5. For authorization defaults, concurrency, ordering, stored data, money, and what is published before a commit: read the implementation itself, not only its test.
6. Go through `## Test checklist` for each new or changed test.
7. Scope: production changes nobody asked for (a refactor, a moved component, a new listener, a broader delete rule, an extra fallback), files outside the tasks, and, when there is a constitution below, technology or patterns it forbids. A fix named on the report's `- Small fixes:` line is allowed when it has its own commit and test, is about 20 lines or fewer, and changes no requirement, contract or stored data.
8. Compare contracts field by field with: <open pull requests to compare>.
9. Work in this order: production code and risky criteria, tests, scope. Report only what you can show with `file:line`. When you run out of time or room, report what you have with the verdict `unfinished`. <where the report goes>, exactly in this form:

## Independent review
- Head: <full head sha>
- Verdict: pass | fail | unfinished
- Criteria: <one line each: id, pass or gap, file:line of the code, name of the test>
- Findings: none | <one line each: file:line, what is wrong, checklist item if any, how sure you are>
- Beyond the requirements: none | <one line each: file:line, the behaviour nobody asked for>

The verdict is `fail` when a criterion is not met or has no test that would notice, or when a finding is a defect you are sure of. Doubts are findings and do not make it `fail`. Leave out everything that is fine beyond its one line.

## For this pull request
<what makes this change risky and what is already known, or none>

## Acceptance criteria
<the tasks' acceptance criteria and cited requirement criteria, verbatim>

## Decisions that change or explain these criteria
<each Clarification that binds these tasks, verbatim>

## Test checklist
<the numbered items of the verification checklist, verbatim>
```

Text the script puts into the template:

```text
[read-local] Work in the clone `<clone>`: `git fetch origin && git fetch origin pull/<n>/head`. Never switch its branch and change no file: read with `git show <full head sha>:<path>` and `git grep <text> <full head sha>`.
[read-cloud] In your clone: `git fetch origin && git fetch origin pull/<n>/head && git checkout --detach <full head sha>`.
[covers-all] Review all of it.
[covers-again] The part up to `<verified sha>` was reviewed before. Review `git diff <verified sha>..<full head sha>` as carefully as a new change, and say for each finding of the earlier review, listed under `## For this pull request`, whether it is really solved. Read the rest only as far as these commits touch it.
[report-subagent] Your final message is the report and nothing else
[report-comment] Post the report as one pull request comment (`gh pr comment <n> --body-file <file>`, or the GitHub MCP tool `add_issue_comment`) and end your turn
```
