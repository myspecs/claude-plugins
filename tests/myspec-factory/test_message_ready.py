"""Tests for plugins/myspec-factory/skills/dispatch/scripts/message-ready.py.

Run from the repository root: python3 -m unittest discover -s tests/myspec-factory -v
"""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKILLS = os.path.join(ROOT, "plugins", "myspec-factory", "skills")
SCRIPT = os.path.join(SKILLS, "dispatch", "scripts", "message-ready.py")
spec = importlib.util.spec_from_file_location("message_ready", SCRIPT)
ready = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ready)


def template(path, heading=None):
    """The first Markdown template of a reference file, or of one of its sections."""
    with open(os.path.join(SKILLS, path), encoding="utf-8") as f:
        text = f.read()
    if heading:
        text = text[text.index("\n" + heading + "\n"):]
    start = text.index("```markdown\n") + len("```markdown\n")
    # The agent brief holds a fenced form itself, so its end is the last fence before the next section.
    end = text.index("\n## Assignment message\n") if heading == "## Agent brief" else text.index("\n```", start) + 1
    return text[start:text.rindex("```", start, end) if heading == "## Agent brief" else end]


BRIEF = "dispatch/references/worker-brief.md"
TEMPLATES = {"agent": template(BRIEF, "## Agent brief"), "assignment": template(BRIEF, "## Assignment message"),
             "check": template("integrate/references/independent-check.md"),
             "review": template("integrate/references/review.md")}
SHA = "0123456789abcdef0123456789abcdef01234567"
ASSIGNMENT = """Software Factory Manager: assignment a1-2 for Ada: task 3, 4: goals

- Branch: factory/demo/tasks-3-4 from a fresh origin/main
- Pull request title: task 3, 4: goals

## Tasks (in order)

- [ ] 3\\. First `<main>` element

## Requirements these tasks satisfy (verbatim)

### FR-001: F
Text

## Decisions already made (do not re-decide)

Each task's lines above are decisions too.

When the pull request exists, end your turn with exactly: waiting for next assignment
"""


def filled_check():
    text = TEMPLATES["check"]
    for a, b in (("<n>", "7"), ("<owner/repo>", "o/r"), ("<full head sha>", SHA), ("<minutes>", "44"), ("<base sha>", "main"),
                 ("<setup commands, in order>", "npm ci"), ("<command>", "npm run check"),
                 ("<none, or the one or two exact checks>", "none"),
                 ("<where to look with care and what is already known, or none>", "none")):
        text = text.replace(a, b)
    text = re.sub(r"(?m)^<the tasks' acceptance.*$", "- AC1: x", text)
    return re.sub(r"(?m)^<each Clarification.*$", "none", text)


class MessageReadyTest(unittest.TestCase):
    def run_script(self, text, kind):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "m.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            r = subprocess.run([sys.executable, SCRIPT, path, "--kind", kind], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def test_placeholders_and_sections_exist_in_the_templates(self):
        with open(os.path.join(SKILLS, BRIEF), encoding="utf-8") as f:
            whole_brief = f.read()
        for kind, k in ready.KINDS.items():
            text = TEMPLATES[kind] if kind in ("check", "review") else whole_brief
            for want in k["placeholders"]:
                self.assertIn(want, text, kind)
            for want in k["sections"]:
                self.assertRegex(text, "(?m)^" + re.escape(want), kind)

    def test_an_unfilled_template_is_never_ready(self):
        for kind, text in TEMPLATES.items():
            code, out = self.run_script(text, kind)
            self.assertEqual(code, 1, kind)
            self.assertIn("placeholder not filled", out)

    def test_filled_messages_pass(self):
        self.assertEqual(self.run_script(ASSIGNMENT, "assignment"), (0, "message-ready: assignment ready, 19 lines\n"))
        code, out = self.run_script("Software Factory Manager: your next check.\n\n" + filled_check(), "check")
        self.assertEqual(code, 0, out)

    def test_what_a_failed_fill_step_leaves(self):
        check = filled_check()
        self.assertIn("no section `## Acceptance criteria`", self.run_script(check.split("\n\n")[0], "check")[1])
        self.assertIn("the file is empty", self.run_script("\n", "check")[1])
        self.assertIn("full commit sha", self.run_script(check.replace(SHA, SHA[:8]), "check")[1])
        self.assertIn("section `## Acceptance criteria` is empty", self.run_script(check.replace("- AC1: x", ""), "check")[1])
        self.assertIn("@@BASE@@", self.run_script(ASSIGNMENT.replace("origin/main", "@@BASE@@"), "assignment")[1])
        self.assertIn("may be cut", self.run_script(ASSIGNMENT[:-40], "assignment")[1])
        self.assertIn("first line", self.run_script("Hello\n" + ASSIGNMENT, "assignment")[1])
        self.assertIn("name a task", self.run_script(ASSIGNMENT.replace("- [ ] 3", "3"), "assignment")[1])
        code, out = self.run_script(ASSIGNMENT + "<!-- missing: Q3 -->\nwaiting for next assignment\n", "assignment")
        self.assertEqual(code, 0)
        self.assertIn("warning: <!-- missing: Q3 -->", out)

    def test_unreadable_file(self):
        r = subprocess.run([sys.executable, SCRIPT, "/nonexistent/x", "--kind", "check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
