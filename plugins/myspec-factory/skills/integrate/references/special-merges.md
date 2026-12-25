# Special merges

Cases of the `integrate` skill that most pull requests never meet. Section numbers (`§3`) are that skill's; `scripts/` and `references/` are its directories.

## Stacked pull requests

- **Stacked pull requests.** An assignment that builds on the agent's own unmerged pull request starts from that branch (its message has `## Stacked on PR #<p>`, the assignment `stacked_on=<p>@<parent head sha>`). When the child's pull request opens against the parent's branch, link the two into a native GitHub stack in the clone: `gh stack link <p> <n>` (it creates the stack, or adds `<n>` on top of `<p>`'s). Where the repository has no stacked pull requests (setup checks), leave them chained by base branch and merge them one at a time with `gh pr merge`, parent first. When the parent gets new commits (a review round), ask the child's agent to rebase on them; every rebase and force-push is the agent's, never yours. When a parent merges without its child (the child was not ready), GitHub retargets the child to the base, but the child still carries the parent's original commits: right after the parent's post-merge runs, send the child's agent its assignment's rebase recipe with the parent's final head sha. Then check that `git diff origin/<base>...<new head>` holds only the child's files, record the new `verified_sha` once checked, and wait for CI and a fresh approval on that head.
- **A native GitHub stack merges as one unit.** `gh pr merge` does not work on a pull request in a stack (the gate's first line names `stack #<s>`). Run the gate on every open pull request of the stack from the bottom up, stop at the first that fails, and merge the passing ones together with `gh stack merge <highest passing PR> --yes --squash` (all or nothing; it merges everything below that pull request). It has no head-sha guard, so right after, compare each merged pull request's head (`gh pr view <n> --json headRefOid`) with its `verified_sha`; a head you had not verified merged unverified code: tell the user at once and verify it now. If the base uses a merge queue, `gh stack merge` queues the stack instead, a form of auto-merge: do not run it; ask the owner. This path has not been run end to end in a factory yet: on the first stack merge of a run, show the user each command's output.

## Reported defect in merged code

When an agent or verifier finds a confirmed defect in code that already merged (for example a test that fails against shipped code, pinned with `it.skip` or `it.fails`):

1. File a GitHub issue for it, or link the existing one, and cite it next to the pinned test.
2. Merge the pinning pull request if it is otherwise ready; the skipped test documents the bug. The pin alone is not a reason to hold it, and a Factory report `DEFECT:` line (the agent brief's protocol for this case) does not count as a `BLOCKED:` line for gate item 6.
3. Add a fix task in a new `## Milestone <next>` section of `tasks.md` (headings and numbering per §4c), depending on the pinning task.
4. Queue the fix task on the least-loaded agent whose rung fits it (`dispatch` §0b). At `full` and `whole-plan`, assign it after one notice to the owner; at the other levels, ask first.
