# Independent check

With `policy.ci: ignored`, a change that can break behaviour needs a full check run by someone other than the agent that wrote it (`integrate` §2c). A **checker** does it: a cloud session, separate from the team, that checks one pull request head at a time and is used again for the next one. It is not a team agent: it takes no assignment, is not in the registry's `team`, and does not count toward `policy.team_size`. The user agrees to checkers when they choose `ci: ignored`; the question says so. Cloud not allowed: run the full check on this machine only with `local_work: allowed`; otherwise tell the user that the agent's own check is the only proof and let them decide the merge.

**Keep it short.** The check answers one question: does the project's full check pass on this head, and does the change meet its criteria? Set two values in the brief:

- **Time limit**, in minutes, for the whole check: twice what the last separate check really took (the `last:` value in `.specs/check-sessions.md`), plus 10. Without one, twice what the full check takes in the agent's session, plus 15. Always between 30 and 90. A limit left at 90 from the first day hides a checker that hangs for an hour. The checker posts its result as soon as it has one and stops at the limit.
- **Extra checks**: `none`, unless a mistake in this change would be expensive or hard to see later: money, security, stored data and migrations, concurrency, or a contract other work already builds on. Then name one or two exact checks ("load a save file written before this change"), never "test it thoroughly". They run after the full check, take 20 minutes at most, and that time is added to the limit. (Observed: a full check was done after 18 minutes, and tests nobody had asked for held its result back for another 40.) A check that repeats a slow command on the base commit to compare the two: first look for the output of an earlier check of the same files, in the same session or on its pull request, and give that; otherwise its extra time is what the command takes, not 20 minutes. (Observed: a 20-minute simulation of the base did not fit, and the whole check ended `unfinished`.)

1. Build the brief with the dispatch skill's script, never by hand and never with a generator of your own: `python3 <plugin root>/skills/dispatch/scripts/build-message.py check --registry <F> --pr <n> --tasks <N1>,<N2> --out <scratchpad>/check-<n>.md [--reused] [--extra-check "<one exact check>"] [--focus <file>] [--combined-pr <first> | --combined-base]`. It fills the template below with the current head, the setup and full-check commands (`values`), the criteria and the decisions, and works out the time limit from `.specs/check-sessions.md`; it prints the limit and the `--max-minutes` for step 4. `--focus`: where to look with care, what is already known, and decisions sent to the agent that are not on MySpec yet.
2. Choose the checker: § Which checker, below. Note the time (`date -u +%Y-%m-%dT%H:%M:%SZ`), then check the file and send it in one command, so that a brief whose fill step failed is never sent: `python3 <plugin root>/skills/dispatch/scripts/message-ready.py <scratchpad>/check-<n>.md --kind check && <the send command below>`. `NOT READY`: fix the file; never send it by hand. (Observed: a fill script failed, and the checker got the first paragraph only.)
   - A checker you reuse: `cd <clone> && claude -p "$(cat <scratchpad>/check-<n>.md)" --cloud <session_id> </dev/null`, with a brief built with `--reused`.
   - A new one, only when none can be reused: as the dispatch skill's §3 starts an agent, `cd <clone> && script -q <typescript> claude --cloud "$(cat <scratchpad>/check-<n>.md)" --name "Check <repository> (c<k>)" --model sonnet --effort medium --permission-mode auto </dev/null` (`opus`/`medium` when any group still to be checked in this bundle is on rung 3 or 4, because a session keeps its model). `<k>` is the next free number in `.specs/check-sessions.md`.
3. Record it: `registry.py … note --assignment <id> "checker <session_id> on <head8>"`, and the checker's line in `.specs/check-sessions.md` (§ Which checker). When the result is there, put the `minutes=` value of the wait's line on it as `last:`.
4. Wait with one background Bash command, `<plugin root>/skills/watch/scripts/check-wait.sh <clone> <n> <full head sha> --since <the time from step 2> --max-minutes <the time limit plus 10>`, with `run_in_background: true` and `timeout: 7200000` (without it a session may stop the wait after 30 minutes). Exit 0 pass, 1 fail, 3 no proof: the checker stopped at its limit (`verdict=unfinished`), its full check did not exit 0 (`verdict=pass full-check=not-clean`, step 5), or it never answered. Read its comment or session. When only the time was too short, for the whole check or for an extra check, send one more check with more of it, at most 90 minutes in all; when that brings no result either, ask the user. It ended without a `verdict=` or `check-wait-timeout` line: it was stopped, so look for the comment yourself and start the wait again. Have the pull request reviewed (`review.md`) meanwhile, and once that passed and the pull request is no longer a draft, give the agent its next assignment (the dispatch skill's §0b and §0c): nobody waits for a checker except the merge, and the merge waits for nobody else (§ The separate check passes first).
5. Read the comment. Exit 0: `registry.py … set --assignment <id> check_sha=<head sha>`. `full-check=not-clean`: the checker believes the failures have nothing to do with the change, which is an opinion, so leave `check_sha` unset until one of these shows it: another full check on this same head exits 0 (the agent's own, seen in its session output, or one more by a checker), or the same tests fail the same way in a full check on the base commit. A failed test that passes when it runs alone shows only that it is unreliable. Neither: send the output to the agent, or ask the user. Note what you accepted and why on the assignment (`registry.py … note`). Fail: send the failing output to the agent. Findings are input for the review, never a replacement for it.
6. Leave the checker open for the next check. Archive it only when § Which checker says it is finished.

One check per head, except when it failed for a reason outside the change (setup, a missing commit): fix the reason and send it again, with a new `--since`. Do not check a head you already know will change.

## Which checker

A checker that already set the project up starts sooner, and a new session for every pull request fills the user's session list. So keep one checker and use it again, for the next pull request, a new head after a fix, and the check of the default branch. It stays independent: it never writes code, and never checks a change it helped to write.

`.specs/check-sessions.md` in the clone lists them, one line each: `- <session title>: <session_id> | <model>/<effort> | checks: <n> | last: <minutes> min | active` (or `finished`). A line without these fields is an older one-time checker (`Check PR #<n>`): treat it as active, with one check done and the model its run log names, or `sonnet` when it names none.

Take the first active checker, in this order: one that checked this pull request, one that checked this bundle, any other of this repository. It must meet all of these:

- it is not archived, and fewer than five checks were sent to it (each one fills its context);
- its model is enough for this change (`opus` for a rung 3 or 4 group);
- its last check ended with a result, and it kept to its brief. A failed verdict is a result; a checker that never answered, hit a setup problem it could not solve, or ran more than it was told is finished;
- it is not checking anything now. When its running check ends within about ten minutes, wait for it; otherwise use or start a second one. Never more than two active at a time, and never two checks in one session at once.

The brief of a reused checker starts with the `[reused]` text below (`build-message.py check --reused`).

The message fails because the session is missing or archived, or the wait ends without any answer: mark the line `finished` and start a new checker. A checker is finished after its fifth check, or as said above; then archive it as the dispatch skill's `references/cloud-agent-tools.md` § Close a finished session, Checkers says. When the bundle closes, one active checker stays for the next bundle; the others are finished.

```markdown
Check pull request #<n> of <owner/repo> at commit <full head sha>. You did not write this change. You only check it: never push, never commit, never edit the pull request, never approve or merge it, never start other work.

Time limit: <minutes> minutes from now for everything; note the time you start (`date -u`). Do only the steps below. No other stress tests, repeated runs, comparisons or tools of your own.

1. `git fetch origin && git fetch origin pull/<n>/head && git checkout --detach <full head sha>`. If that commit is not available, stop and report `fail` with the reason.
2. Set up: <setup commands, in order>
3. Run the project's full check once, as exactly this one command: <command>. Do not split it into parts, do not start a second run or anything else heavy beside it: that overloads the machine, takes longer and makes good tests fail. Wait for its end in this same turn: nothing wakes you when a background command ends after your turn. When it takes longer than one command may run, start it in the background with its output and its exit code written to files, and wait for the exit code file with repeated short waits; do steps 4 and 5 meanwhile only when they do not slow it down. If a single test fails, run only that test two more times and report how often it failed; do not run the full check again.
4. Read `git diff <base sha>...<full head sha>` against the acceptance criteria below, as the decisions under them change or explain them; where the two differ, the decision wins. Read `## For this check` first. Look for criteria without a test that would fail without the change, behaviour nobody asked for, and defects.
5. Extra checks: <none, or the one or two exact checks>. Spend 20 minutes on them at most. Do not wait for one you could not finish: say so, and the verdict is `unfinished`.
6. Post your result as soon as these steps are done, or when the time limit is reached: one pull request comment with `gh pr comment <n> --body-file <file>` (or the GitHub MCP tool `add_issue_comment`), exactly in this form, then end your turn:

## Independent check
- Head: <full head sha>
- Verdict: pass | fail | unfinished
- Full check: <command> -> exit <code>, <pass/fail counts>
- Unreliable tests: none | <test: failed x of 3>
- Extra checks: none | <each one, and its result>
- Findings: none | <one line each: file:line, what is wrong, how sure you are>

The verdict is `fail` when the full check does not exit 0 because of this change, or an acceptance criterion is not met. It is `unfinished` when the full check, an extra check from step 5, or the reading of every criterion did not get done; say what is missing. Write the full check's real exit code, also when you think its failures have nothing to do with this change. Findings that are only doubts do not make it `fail`.

## For this check
<where to look with care and what is already known, or none>

## Acceptance criteria
<the tasks' acceptance criteria and cited requirement criteria, verbatim>

## Decisions that change or explain these criteria
<each Clarification that binds these tasks, verbatim, with its id, newest last; "none" when there are none>
```

Text the script puts into the template (`build-message.py check`):

```text
[reused] Software Factory Manager: your next check. It replaces the pull request, commit, time limit and criteria of the earlier one; an earlier result proves nothing about this commit. First stop every process your earlier checks left running, and make sure `git status --short` is empty: discard leftovers of your own runs, ignored files included (build output, caches, test reports, a local test database: `git clean -ndX` lists them; keep only installed dependencies). In step 2 run every setup command again, because dependencies may have changed; one that finds nothing to do is quick.
[combined-pr] Then run `git fetch origin pull/<first>/head && git -c user.name=check -c user.email=check@localhost merge --no-edit <other sha>`. This local merge is the only commit you may make. It conflicts: stop and report `fail`. Add the line `- Combined with: PR #<first> at <other sha>, tree <output of git rev-parse HEAD^{tree}>` to your result.
[combined-base] Then run `git fetch origin <default branch> && git -c user.name=check -c user.email=check@localhost merge --no-edit <other sha>`. This local merge is the only commit you may make. It conflicts: stop and report `fail`. Add the line `- Combined with: <default branch> at <other sha>, tree <output of git rev-parse HEAD^{tree}>` to your result.
[branch-first] Check the default branch `<default branch>` of <owner/repo> at commit <full head sha>. You only check it: never push, never commit, never open, edit or merge a pull request, never start other work.
[branch-fetch] `git fetch origin <default branch> && git checkout --detach <full head sha>`. If that commit is not available, stop and report `fail` with the reason.
[branch-read] There is no diff to read in this check. Read `## For this check` first.
[branch-report] Report as soon as these steps are done, or when the time limit is reached: your last message in this session, not a comment, exactly in this form:
```

## Start it while the agent's own check runs

With `ci: ignored` an agent opens its pull request as a draft with `- Test run: running since <time>` and runs its full check then (the brief's Definition of done, step 7). Such a draft, without a `HOLD:` or `BLOCKED:` first line, is complete code: start its review (`review.md`) and, when §2c asks for one, the check of its head right away, so everything runs at the same time. Whichever ends first, read its real result: the exit code after `->` on the agent's `- Test run:` line, never a search for "exit 0" anywhere in the text. (Observed: a line said `exit 1` and then named one test that passed alone with exit 0; a command that looked for "exit 0" let the merge through.) `gate.py` item 6 reads that line; do not write a check of your own.

- The agent's check fails and it pushes a fix: the running checker is worth nothing. Stop its wait (TaskStop) and its session (`interrupt_session` where this session has it; otherwise let it end at its limit), ignore its result, and send the next check only when the agent's own check has passed. One early start per pull request, so a weak pull request costs one wasted check at most.
- The last pull request of a milestone, or of the bundle, gets its separate check early even when §2c would accept the agent's own check, when its branch is up to date with the default branch: the gate then finds its full check already done (`milestone-gate.md` step 1).

### The separate check passes first

A second full run of the same files adds nothing, so do not hold the merge for the agent's own one. (Observed: merges waited 5 to 23 minutes for it after the separate check had passed.) When the separate check passed with exit 0 on the head (`check_sha` set), or a combined one covers it (the tree is the same, below), and the review passed:

1. Look at the end of the agent's session once (`list_events`). Its check already shows a failing test: go to "is not clean" below. No such tool in this session, or nothing about a failure: go on.
2. `gh pr ready <n>`, then the gate with `--own-check "still running; separate check <comment url> passed on <head8>"`, then merge. Not for a pull request whose first line is `HOLD:` or `BLOCKED:`.
3. Tell the agent in its next message (its next assignment, or a short one when it has none): "PR #<n> merged on the separate check. Stop your full check of it if it still runs, and leave its report as it is."

The agent's own check is not clean although the separate one passed: read which tests failed. The gate fails until you decide. When the same files passed in the separate check and the failed test is unreliable (it passes alone, or it ran into a time limit), pass `--own-check "<exit code, the test, why it is not this change>"`, note the same on the assignment, and record the test for the regression task. When you cannot say why it failed, or it touches what this change does, it goes back to the agent.

This holds only where §2c asks for a separate check. For text, styles, documentation or tests alone the agent's own check is the proof, and the merge waits for it.

## Two pull requests ready at about the same time

The second one must be tested together with the first (gate item 7), so checking it alone first means checking it twice. (Observed: 53 minutes alone, then 29 more with the first one merged in.) When both change the same areas, decide which merges first (§3), check that one as usual, and for the second:

- The first merges within about ten minutes: wait, update the second (`gh pr update-branch <n>`), and have the new head checked.
- Otherwise check the second already combined with the first (`--combined-pr <first>`). The checker merges the first one's head locally and adds a `- Combined with:` line to its result; it still reads the second pull request's own diff alone.
- The default branch moved in the same areas after the pull request branched: the same way, with `--combined-base`. It saves an update of the branch before the check; the update comes after the result.
- A combined result proves nothing about the second one alone, so leave `check_sha` unset and note `combined with #<first>: tree <tree sha>` on the assignment. After the first merged, update the second, fetch its new head, and compare `git rev-parse <new head>^{tree}` with the tree in the result. The same: set `check_sha` to the new head. Different (the first got another commit, something else merged): have the new head checked again.
