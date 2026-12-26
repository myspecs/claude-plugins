#!/usr/bin/env python3
"""Check a filled message before it is sent to a cloud session, so a half-filled one never goes out.

Usage: message-ready.py <file> --kind agent|assignment|check|review
  agent        the agent brief (references/worker-brief.md § Agent brief), with its first assignment
  assignment   a later assignment message (same file, § Assignment message)
  check        a checker's brief (the integrate skill's references/independent-check.md), new or reused checker
  review       a reviewer's message (the integrate skill's references/review.md)

Put it in front of the send command, joined with &&, so that a failure stops the send:
  message-ready.py <file> --kind check && claude -p "$(cat <file>)" --cloud <session_id> </dev/null

It looks for what a failed fill step leaves behind: a missing or empty section, a wrong first line, a missing
ending, a placeholder of the template (`<owner/repo>`) or of a script of your own (`@@BASE@@`). It does not judge
the content. A `<!-- missing: ... -->` comment of build-brief.py is only a warning.
Exit codes: 0 ready (one line), 1 not ready (one line per problem), 2 usage error. Python 3 standard library only.
"""
import argparse
import re
import sys

TASKS = ("## Tasks (in order)", "## Requirements these tasks satisfy (verbatim)",
         "## Decisions already made (do not re-decide)")
ENDING = "waiting for next assignment"
ASSIGNMENT_PLACEHOLDERS = (
    "a<k>-<n>", ": <summary>", "factory/<bundle>/", "origin/<main>", "task <N1>", "PR #<p>", "<parent branch>",
    "<parent head sha>", "<the condition", "<per task, as the manager decided", "<setup, test or lint commands",
    "<from the registry's contract_notes", "<responsibilities, key interfaces", "<endpoints or entities",
    "<each owner Clarification", "<task block verbatim", "<each limit, with today's value",
)
# For each kind: the first line, the sections that must have content, the text it must contain (what it is,
# pattern), and the template's placeholders. Each placeholder and section must exist in the template (tested).
KINDS = {
    "agent": {
        "first": (r"factory \S+ agent .+ \(a\d+(\.r\d+)?\)", "factory <bundle> agent <name> (a<k>)"),
        "sections": ("## Repository", "## Working on several assignments", "## Test rules", "## Definition of done",
                     "## Factory report", "## Self-check before the PR", "## Where the Factory report goes",
                     "## Session tools", "## If you cannot finish", "## Assignment a") + TASKS,
        "text": (("the never-merge rule", r"(?i)never merge"), (f"how to end a turn (`{ENDING}`)", ENDING), ("a task", r"(?m)^\s*- \[[ xX-]\] "),
                 ("the branch", r"(?m)^- Branch: \S"), ("the pull request title", r"(?m)^- Pull request title: \S")),
        # The standing rules name "PR #<p>" and "a<k>-<n>" on purpose, so those two are no sign of a failed fill here.
        "placeholders": (
            "<owner/repo>", "default branch: <main>", "including installs of sibling and shared packages and toolchain setup): <commands>",
            "Run tests with: <command>", "Lint / typecheck with: <command>", "<login of the review bot",
            "<used, or: ignored", "<the one command, or the ordered list", "<allowed in the same pull request",
            "<the Software Factory Manager's session id", "You are <name>", "<bullets>", "<the numbered items of",
            "<board url>", "<worker id>", "<worker key>", "<run key>") + tuple(
            x for x in ASSIGNMENT_PLACEHOLDERS if x not in ("a<k>-<n>", "PR #<p>")),
        "ending": None,
    },
    "assignment": {
        "first": (r"Software Factory Manager: assignment a\d+-\d+ for .+: task \S.*",
                  "Software Factory Manager: assignment a<k>-<n> for <name>: task <N>: <summary>"),
        "sections": TASKS,
        "text": (("a task", r"(?m)^\s*- \[[ xX-]\] "), ("the branch", r"(?m)^- Branch: \S"),
                 ("the pull request title", r"(?m)^- Pull request title: \S")),
        "placeholders": ASSIGNMENT_PLACEHOLDERS,
        "ending": ENDING,
    },
    "check": {
        "first": None,
        "sections": ("## Independent check", "## Acceptance criteria"),
        "text": (("what to check, with a full commit sha", r"(?m)^Check .+ at commit [0-9a-f]{40}\b"),
                 # The template's own heading, or build-brief.py's one level down.
                 ("the decisions behind the criteria", r"(?m)^#{2,3} Decisions (that change or explain|already made)"),
                 ("the time limit", r"(?m)^Time limit: \d+ minutes"),
                 ("all six steps", r"(?ms)^1\. .*^2\. .*^3\. .*^4\. .*^5\. .*^6\. ")),
        "placeholders": (
            "pull request #<n>", "pull/<n>/", "gh pr comment <n>", "<owner/repo>", "<full head sha>", "<minutes>",
            "<setup commands, in order>", "exactly this one command: <command>", "<base sha>",
            "<none, or the one or two exact checks>", "<the tasks' acceptance criteria", "<each Clarification that binds",
            "<where to look with care"),
        "ending": None,
    },
    "review": {
        "first": (r"Review pull request #\d+ of \S+ at commit [0-9a-f]{40}\. .*", "Review pull request #<n> of <owner/repo> at commit <full head sha>. ..."),
        "sections": ("## Independent review", "## For this pull request", "## Acceptance criteria",
                     "## Decisions that change or explain", "## Test checklist"),
        "text": (("all nine steps", r"(?ms)^1\. .*^5\. .*^9\. "), ("the range to review", r"git diff [0-9a-f]{40}\.\.\.[0-9a-f]{40}")),
        "placeholders": (
            "pull request #<n>", "<owner/repo>", "<full head sha>", "<base sha>", "<where and how to read the code>",
            "<what this review covers>", "<where the report goes>", "<open pull requests to compare>",
            "<what makes this change risky", "<the tasks' acceptance criteria", "<each Clarification that binds",
            "<the numbered items of"),
        "ending": None,
    },
}


def outside_code(text):
    """The text without fenced blocks: the report form in the agent brief keeps its placeholders."""
    out, fence = [], None
    for line in text.splitlines():
        mark = re.match(r"\s*(`{3,}|~{3,})", line)
        if mark and fence is None:
            fence = mark.group(1)
        elif mark and mark.group(1).startswith(fence) and line.strip() == mark.group(1):
            fence = None
        elif fence is None:
            out.append(line)
    return "\n".join(out), fence is not None


def problems_of(text, kind):
    k = KINDS[kind]
    if not text.strip():
        return ["the file is empty"]
    found = []
    lines = text.splitlines()
    plain, open_fence = outside_code(text)
    if open_fence:
        found.append("a code block is never closed")
    if k["first"] and not re.fullmatch(k["first"][0], lines[0].strip()):
        found.append(f"the first line is not `{k['first'][1]}`: {lines[0][:100]!r}")
    heads = [i for i, ln in enumerate(lines) if ln.startswith("## ")]
    for want in k["sections"]:
        at = [i for i in heads if lines[i].startswith(want)]
        if not at:
            found.append(f"no section `{want}`")
        elif all(not "".join(lines[i + 1:next((h for h in heads if h > i), len(lines))]).strip() for i in at):
            found.append(f"the section `{want}` is empty")
    for what, pattern in k["text"]:
        if not re.search(pattern, text):
            found.append(f"it does not name {what}")
    for ph in k["placeholders"]:
        if ph in plain:
            found.append(f"placeholder not filled: {ph}")
    for mark in sorted(set(re.findall(r"@@\w+@@", text))):
        found.append(f"placeholder not filled: {mark}")
    last = next(ln for ln in reversed(lines) if ln.strip())
    if k["ending"] and k["ending"] not in last:
        found.append(f"the last line does not tell the agent to end its turn with `{k['ending']}`; the text may be cut")
    return found


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("file")
    p.add_argument("--kind", required=True, choices=sorted(KINDS))
    a = p.parse_args()
    try:
        with open(a.file, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"message-ready: cannot read {a.file}: {e}", file=sys.stderr)
        return 1
    for m in re.findall(r"<!-- missing: .*? -->", text):
        print(f"message-ready: warning: {m}", file=sys.stderr)
    found = problems_of(text, a.kind)
    for f in found:
        print(f"message-ready: NOT READY: {f}")
    if found:
        return 1
    print(f"message-ready: {a.kind} ready, {len(text.splitlines())} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
