# Independent check

With `policy.ci: ignored`, a change that can break behaviour needs a full check run by someone other than the agent that wrote it (`integrate` §2c). A **checker** does it: a short cloud session, separate from the team, that checks one pull request head and ends. It is not a team agent: it takes no assignment, is not in the registry's `team`, and does not count toward `policy.team_size`. The user agrees to checkers when they choose `ci: ignored`; the question says so. Cloud not allowed: run the full check on this machine only with `local_work: allowed`; otherwise tell the user that the agent's own check is the only proof and let them decide the merge.

This has not been run in a factory yet. At the first checker of a run, look at its session once and note in `factory-run.md` whether it did what this file says.

1. Write the brief below to `<scratchpad>/check-<n>.md`, with the full head sha (`gh pr view <n> --json headRefOid --jq .headRefOid`).
2. Note the time (`date -u +%Y-%m-%dT%H:%M:%SZ`), then start it as the dispatch skill's §3 starts an agent, titled `Check PR #<n>`, with `--model sonnet --effort medium` (`opus`/`medium` when a rung 3 or 4 group wrote the change):
   `cd <clone> && script -q <typescript> claude --cloud "$(cat <scratchpad>/check-<n>.md)" --name "Check PR #<n>" --model sonnet --effort medium --permission-mode auto </dev/null`
3. Record its session id on the assignment: `registry.py … note --assignment <id> "checker <session_id> on <head8>"`.
4. Wait with one background Bash command, `<plugin root>/skills/watch/scripts/check-wait.sh <clone> <n> <full head sha> --since <the time from step 2>`, with `run_in_background: true` and `timeout: 7200000` (without it a session may stop the wait after 30 minutes). Exit 0 pass, 1 fail, 3 no result in time (read the session, start one new checker, then ask the user). It ended without a `verdict=` or `check-wait-timeout` line: it was stopped, so look for the comment yourself and start the wait again. Do your own verification (§2) meanwhile.
5. Read the comment. Pass: `registry.py … set --assignment <id> check_sha=<head sha>`. Fail: send the failing output to the agent. Findings are input for your own verification, never a replacement for it.

One checker per head, except when it failed for a reason outside the change (setup, a missing commit): fix the reason and start a new one, with a new `--since`. Do not start one for a head you already know will change.

```markdown
Check pull request #<n> of <owner/repo> at commit <full head sha>. You did not write this change. You only check it: never push, never commit, never edit the pull request, never approve or merge it, never start other work.

1. `git fetch origin pull/<n>/head && git checkout --detach <full head sha>`. If that commit is not available, stop and report `fail` with the reason.
2. Set up: <setup commands, in order>
3. Run the project's full check once: <command>. If a single test fails, run only that test two more times and report how often it failed; do not run the full check again.
4. Read `git diff <base sha>...<full head sha>` against the acceptance criteria below. Look for criteria without a test that would fail without the change, behaviour nobody asked for, and defects.
5. Post one pull request comment with `gh pr comment <n> --body-file <file>` (or the GitHub MCP tool `add_issue_comment`), exactly in this form, then end your turn:

## Independent check
- Head: <full head sha>
- Verdict: pass | fail
- Full check: <command> -> exit <code>, <pass/fail counts>
- Unreliable tests: none | <test: failed x of 3>
- Findings: none | <one line each: file:line, what is wrong, how sure you are>

The verdict is `fail` when the full check does not exit 0 because of this change, or an acceptance criterion is not met. Findings that are only doubts do not make it `fail`.

## Acceptance criteria
<the tasks' acceptance criteria and cited requirement criteria, verbatim>
```
