# Independent check

With `policy.ci: ignored`, a change that can break behaviour needs a full check run by someone other than the agent that wrote it (`integrate` §2c). A **checker** does it: a short cloud session, separate from the team, that checks one pull request head and ends. It is not a team agent: it takes no assignment, is not in the registry's `team`, and does not count toward `policy.team_size`. The user agrees to checkers when they choose `ci: ignored`; the question says so. Cloud not allowed: run the full check on this machine only with `local_work: allowed`; otherwise tell the user that the agent's own check is the only proof and let them decide the merge.

**Keep it short.** The check answers one question: does the project's full check pass on this head, and does the change meet its criteria? Set two values in the brief:

- **Time limit**, in minutes, for the whole check: twice what the full check takes in the cloud (the agent's session or an earlier checker shows it) plus 15, between 30 and 90. The checker posts its result as soon as it has one and stops at the limit.
- **Extra checks**: `none`, unless a mistake in this change would be expensive or hard to see later: money, security, stored data and migrations, concurrency, or a contract other work already builds on. Then name one or two exact checks ("load a save file written before this change"), never "test it thoroughly". They run after the full check, take 20 minutes at most, and that time is added to the limit. (Observed: a full check was done after 18 minutes, and tests nobody had asked for held its result back for another 40.)

1. Write the brief below to `<scratchpad>/check-<n>.md`, with the full head sha (`gh pr view <n> --json headRefOid --jq .headRefOid`).
2. Note the time (`date -u +%Y-%m-%dT%H:%M:%SZ`), then start it as the dispatch skill's §3 starts an agent, titled `Check PR #<n>`, with `--model sonnet --effort medium` (`opus`/`medium` when a rung 3 or 4 group wrote the change):
   `cd <clone> && script -q <typescript> claude --cloud "$(cat <scratchpad>/check-<n>.md)" --name "Check PR #<n>" --model sonnet --effort medium --permission-mode auto </dev/null`
3. Record its session id on the assignment: `registry.py … note --assignment <id> "checker <session_id> on <head8>"`.
4. Wait with one background Bash command, `<plugin root>/skills/watch/scripts/check-wait.sh <clone> <n> <full head sha> --since <the time from step 2> --max-minutes <the time limit plus 10>`, with `run_in_background: true` and `timeout: 7200000` (without it a session may stop the wait after 30 minutes). Exit 0 pass, 1 fail, 3 no result: the checker stopped at its limit (`verdict=unfinished`) or never answered. Read its comment or session. When only the limit was too short, start one new checker with a longer one, at most 90; when that brings no result either, ask the user. It ended without a `verdict=` or `check-wait-timeout` line: it was stopped, so look for the comment yourself and start the wait again. Do your own verification (§2) meanwhile, and once that passed give the agent its next assignment (the dispatch skill's §0b and §0c): nobody waits for a checker except the merge.
5. Read the comment. Pass: `registry.py … set --assignment <id> check_sha=<head sha>`. Fail: send the failing output to the agent. Findings are input for your own verification, never a replacement for it.

One checker per head, except when it failed for a reason outside the change (setup, a missing commit): fix the reason and start a new one, with a new `--since`. Do not start one for a head you already know will change.

```markdown
Check pull request #<n> of <owner/repo> at commit <full head sha>. You did not write this change. You only check it: never push, never commit, never edit the pull request, never approve or merge it, never start other work.

Time limit: <minutes> minutes from now for everything; note the time you start (`date -u`). Do only the steps below. No other stress tests, repeated runs, comparisons or tools of your own.

1. `git fetch origin pull/<n>/head && git checkout --detach <full head sha>`. If that commit is not available, stop and report `fail` with the reason.
2. Set up: <setup commands, in order>
3. Run the project's full check once: <command>. If a single test fails, run only that test two more times and report how often it failed; do not run the full check again.
4. Read `git diff <base sha>...<full head sha>` against the acceptance criteria below. Look for criteria without a test that would fail without the change, behaviour nobody asked for, and defects.
5. Extra checks: <none, or the one or two exact checks>. Spend 20 minutes on them at most; one you could not finish is a finding, not a reason to wait.
6. Post your result as soon as these steps are done, or when the time limit is reached: one pull request comment with `gh pr comment <n> --body-file <file>` (or the GitHub MCP tool `add_issue_comment`), exactly in this form, then end your turn:

## Independent check
- Head: <full head sha>
- Verdict: pass | fail | unfinished
- Full check: <command> -> exit <code>, <pass/fail counts>
- Unreliable tests: none | <test: failed x of 3>
- Extra checks: none | <each one, and its result>
- Findings: none | <one line each: file:line, what is wrong, how sure you are>

The verdict is `fail` when the full check does not exit 0 because of this change, or an acceptance criterion is not met. It is `unfinished` when the time limit came before the full check ended or before you had read every criterion; say what is missing. Findings that are only doubts do not make it `fail`.

## Acceptance criteria
<the tasks' acceptance criteria and cited requirement criteria, verbatim>
```
