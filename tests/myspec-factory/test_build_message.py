"""Tests for plugins/myspec-factory/skills/dispatch/scripts/build-message.py, through its command line.

Every message is built from the real templates, so a template change that the script cannot fill fails here.
Run from the repository root: python3 -m unittest discover -s tests/myspec-factory -v
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "plugins", "myspec-factory", "skills", "dispatch", "scripts", "build-message.py")
HEAD, BASE, OTHER = "a" * 40, "b" * 40, "c" * 40
TASKS = """# Tasks

## Milestone 1: Core

- [ ] 1\\. First task
  - Acceptance Criteria:
    - it works, see Q1
  - _Requirements: FR-001_

- [ ] 2\\. Second task
  - _Requirements: FR-001_
"""
REQUIREMENTS = """# Requirements

### FR-001: Works
- AC1: WHEN x THEN y

## Clarifications

| Id | Question | Answer |
|---|---|---|
| Q1 | How? | Like this |
"""
CONSTITUTION = "# C\n\n## Technology Constraints\n- Only Go\n\n## Architecture\n- a\n\n## Testing\n- t\n\n## Coding Standards\n- s\n\n## Security\n- x\n"
PART = """Why this matters.

- Do not change `docs/`.

## Facts from the current code
- `f()` is the only caller.

## Target
- Limits: under 5 s
- You may change: the cache size
- Tries: at most 3. Fallback: none yet.
"""
POLICY = {"reviewer": "manager", "ci": "ignored", "small_fixes": "separate"}


class BuildMessageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, ".specs", "demo")
        os.makedirs(self.dir)
        self.reg = os.path.join(self.dir, "factory-sessions.json")
        self.out = os.path.join(self.tmp.name, "out.md")
        self.write(os.path.join(self.dir, "tasks.md"), TASKS)
        self.write(os.path.join(self.dir, "requirements.md"), REQUIREMENTS)
        self.registry([])
        self.run_ok("values", "repo=o/r", "default_branch=main", "setup=npm ci", "test=npm test", "lint=npm run lint",
                    "full_check=npm run check", "full_check_minutes=20", "--note", "Work in `app/`.")

    def write(self, path, text):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def registry(self, team, **more):
        self.write(self.reg, json.dumps({"bundle": "demo", "team": team, "policy": POLICY, **more}))

    def run_cmd(self, cmd, *args):
        extra = [] if cmd == "values" else ["--out", self.out]
        r = subprocess.run([sys.executable, SCRIPT, cmd, "--registry", self.reg, *extra, *args], capture_output=True, text=True)
        text = ""
        if os.path.exists(self.out):
            with open(self.out, encoding="utf-8") as f:
                text = f.read()
        return r, text

    def run_ok(self, *args):
        r, text = self.run_cmd(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r.stdout + r.stderr, text

    def fails(self, code, want, *args):
        r, _ = self.run_cmd(*args)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        self.assertIn(want, r.stdout + r.stderr)

    ADA = [{"agent": "a1", "name": "Ada", "worker_id": "w:a1", "status": "running", "assignments": [{"id": "a1-1", "tasks": "9"}]}]
    AGENT = ("agent", "--agent", "a1", "--tasks", "1", "--title", "first")

    def test_agent_brief_without_reviewer_ci_and_board(self):
        out, text = self.run_ok(*self.AGENT, "--part", self.write(os.path.join(self.tmp.name, "p.md"), PART))
        self.assertIn("brief of Ada (a1) with a1-1", out)
        self.assertTrue(text.startswith("factory demo agent Ada (a1)\n\nYou are Ada (agent a1)"))
        for want in ("- Setup: npm ci\n", "- Reviewer: none, the Software Factory Manager reviews.", "- CI: ignored. GitHub", "- Small fixes: not allowed\n",
                     "- Direct line: none\n- Work in `app/`.\n", "- Full check: npm run check (about 20 minutes)", "## Never merge\n",
                     "## Assignment a1-1: first\n\n- Branch: factory/demo/task-1 from a fresh origin/main\n", "1. **Assertion before the action.**",
                     "| Q1 | How? | Like this |", "- After each try, keep one line", "`BLOCKED: spec - task 1: <the limits"):
            self.assertIn(want, text)
        for gone in ("## Factory board\n", "## Turn on Auto-fix", "Request the review at once", "<reviewer>", "(verifier only", "Blocked rule: ",
                     "## Constitution", "This is your next assignment", "a<k>"):
            self.assertNotIn(gone, text)

    def test_agent_brief_with_reviewer_board_and_constitution(self):
        self.write(os.path.join(self.dir, "constitution.md"), CONSTITUTION)
        self.write(os.path.join(self.dir, "solution.md"), "# S\n")
        self.write(self.reg, json.dumps({"bundle": "demo", "team": [], "artifact": {"url": "https://claude.ai/b", "run_key": "rk1"},
                                         "policy": {"reviewer": "bot", "ci": "required", "small_fixes": "same-pr"}}))
        self.fails(2, "--worker-key", *self.AGENT)
        _, text = self.run_ok(*self.AGENT, "--worker-key", "wk1", "--direct-line", "session_1")
        for want in ("- Reviewer: bot\n", "- CI: used\n", "--add-reviewer bot", "- Small fixes: allowed in the same pull request\n",
                     "- Direct line: session_1\n", "- Board: https://claude.ai/b\n", "You are `w:a1` and your key is `wk1`", "`rk1`",
                     "## Turn on Auto-fix", "## Constitution (binding)\n\n### Technology Constraints\n- Only Go"):
            self.assertIn(want, text)
        self.assertNotIn("Without a reviewer, a round", text)

    def test_assignment_message(self):
        self.registry(self.ADA, contract_notes={"api": "GET /x (#3)"})
        two = ("assignment", "--agent", "Ada", "--tasks", "1,2", "--title", "both")
        self.fails(2, "--blocked-rule", *two)
        _, text = self.run_ok(*two, "--blocked-rule", "self", "--stacked", f"57:feat/x:{OTHER}", "--hold", "milestone 1 gate passed")
        self.assertTrue(text.startswith("Software Factory Manager: assignment a1-2 for Ada: task 1, 2: both\n"))
        for want in ("- Branch: factory/demo/tasks-1-2 from `feat/x`", "- Blocked rule: only itself: commit", "\n- api: GET /x (#3)\n",
                     f"(PR #57, head `{OTHER}`)", "`HOLD: merge only after milestone 1 gate passed`"):
            self.assertIn(want, text)
        self.assertTrue(text.rstrip().endswith("waiting for next assignment"))
        self.fails(1, "writes itself", *two, "--blocked-rule", "after", "--part", self.write(os.path.join(self.tmp.name, "p.md"), "## Tasks (in order)\nx\n"))
        self.fails(1, "- Limits:", *two, "--blocked-rule", "after", "--part", self.write(os.path.join(self.tmp.name, "p.md"), "## Target\nfast\n"))

    CHECK = ("check", "--pr", "7", "--head", HEAD, "--base", BASE, "--tasks", "1")

    def test_check_message_and_its_time_limit(self):
        out, text = self.run_ok(*self.CHECK)
        self.assertIn("time limit 55 minutes (the full check takes 20); wait with --max-minutes 65", out)
        self.assertTrue(text.startswith(f"Check pull request #7 of o/r at commit {HEAD}. "))
        for want in (f"`git diff {BASE}...{HEAD}`", "exactly this one command: npm run check.", "- AC1: WHEN x THEN y", "| Q1 | How? | Like this |"):
            self.assertIn(want, text)
        self.write(os.path.join(self.tmp.name, ".specs", "check-sessions.md"),
                   "- Check r (c1): session_1 | sonnet/medium | checks: 5 | last: 60 min | finished\n- Check r (c2): session_2 | sonnet/medium | checks: 1 | last: 12 min | active\n")
        self.assertIn("time limit 34 minutes (the last check took 12)", self.run_ok(*self.CHECK)[0])
        out, text = self.run_ok(*self.CHECK, "--reused", "--extra-check", "load an old save", "--combined-pr", "6", "--other-head", OTHER)
        self.assertIn("time limit 54 minutes", out)
        self.assertTrue(text.startswith("Software Factory Manager: your next check."))
        for want in ("5. Extra checks: load an old save.", "`git fetch origin pull/6/head", f"merge --no-edit {OTHER}`", f"- Combined with: PR #6 at {OTHER}, tree"):
            self.assertIn(want, text)
        self.fails(2, "full 40-character sha", "check", "--pr", "7", "--head", "abc", "--base", BASE, "--tasks", "1")

    def test_check_of_the_default_branch(self):
        _, text = self.run_ok("check", "--default-branch", "--head", HEAD)
        self.assertTrue(text.startswith(f"Check the default branch `main` of o/r at commit {HEAD}. "))
        self.assertIn("not a comment", text)
        self.assertNotRegex(text, r"pull/|gh pr comment|git diff")
        self.fails(2, "--pr, or --default-branch", "check")

    def test_review_message_for_each_reviewer(self):
        review = ("review", "--pr", "7", "--head", HEAD, "--base", BASE, "--tasks", "1")
        _, text = self.run_ok(*review, "--by", "subagent", "--compare", "8,#9")
        for want in (f"Review pull request #7 of o/r at commit {HEAD}. ", f"Work in the clone `{self.tmp.name}`",
                     "Your final message is the report and nothing else", "field by field with: #8, #9.", "17. **Verifier hygiene**"):
            self.assertIn(want, text)
        self.fails(2, "go together", *review, "--by", "cloud", "--again-from", OTHER)
        focus = self.write(os.path.join(self.tmp.name, "f.md"), "1. wrong limit")
        _, text = self.run_ok(*review, "--by", "cloud", "--again-from", OTHER, "--findings", focus)
        for want in ("git checkout --detach", f"`git diff {OTHER}..{HEAD}`", "Findings of the earlier review:\n1. wrong limit", "gh pr comment 7"):
            self.assertIn(want, text)

    def test_values(self):
        self.assertIn("note 1: Work in `app/`.", self.run_ok("values")[0])
        self.run_ok("values", "--remove-note", "1", "lint=null")
        out = self.run_ok("values")[0]
        self.assertNotIn("note 1", out)
        self.fails(1, 'lint="..."', *self.AGENT)
        self.fails(2, "unknown key", "values", "x=1")
        self.fails(2, "stream URL", "values", "test=wss://x")

    def test_no_placeholder_of_the_script_is_left(self):
        self.registry(self.ADA)
        for args in (self.CHECK, ("check", "--default-branch", "--head", HEAD), ("assignment", "--agent", "a1", "--tasks", "1", "--title", "t"),
                     ("review", "--pr", "7", "--head", HEAD, "--base", BASE, "--tasks", "1", "--by", "local")):
            text = self.run_ok(*args)[1]
            self.assertFalse(re.findall(r"<(?:default branch|main|name|bundle|n|p|first|other sha|verified sha)>", text), args)


if __name__ == "__main__":
    unittest.main()
