"""Tests for plugins/myspec-factory/skills/dispatch/scripts/build-brief.py, through its command line.

Run from the repository root: python3 -m unittest discover -s tests/myspec-factory -v
"""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "plugins", "myspec-factory", "skills", "dispatch", "scripts", "build-brief.py")

TASKS = """# Implementation Tasks: Demo

## Overview

The requirement ids use these short names: RIV is Rival Captain and CNT is Rival Content.

## Milestone 1: Core

- [ ] 1\\. First task
  - Clarification: Use the values of R2. See R4 to R6. HTTP2 and AC1 are no decisions.
  - _Dependencies: none_
  - _Requirements: AR-RIV-001, AR-CNT-001_

- [-] 2\\. Second task, in progress
  - _Requirements: AR-XX-001_

- [ ] 3\\. Third task
  - _Requirements: AR-001_
"""

REQS = """# Requirements Delta: Demo

## Rival Captain

### AR-001: One rival
Captain text. See R7.
- AC1: The game SHALL have one rival

## Rival Content

### AR-001: Rivals as data
Content text.
- AC1: The content SHALL hold rivals

## Clarifications

- **R1 — Not cited**. First.
- **R2 — Values** (Rival Captain AR-001). Second.
  - Values of option A.

| Strategy | A |
|---|---|
| x | 1 |

- **R4 — Four**. Text.
- **R5 — Five**. Text.
- **R6 — Six**. Text.

Loose text ends the note.

- **R7 — Only the requirement cites it**. Text.
"""


class BuildBriefTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.write(TASKS, REQS)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, tasks, reqs):
        for name, text in (("tasks.md", tasks), ("requirements.md", reqs)):
            with open(os.path.join(self.tmp.name, name), "w", encoding="utf-8") as f:
                f.write(text)

    def build(self, tasks, *extra):
        r = subprocess.run([sys.executable, SCRIPT, "--bundle-dir", self.tmp.name, "--tasks", tasks, *extra],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout, r.stderr

    def test_short_names_from_the_bundle(self):
        out, err = self.build("1")
        self.assertIn("<!-- AR-RIV-001: Rival Captain -->\n### AR-001: One rival", out)
        self.assertIn("<!-- AR-CNT-001: Rival Content -->\n### AR-001: Rivals as data", out)
        self.assertNotIn("missing", out + err)

    def test_unknown_short_name_is_named_and_can_be_given(self):
        out, err = self.build("2")   # also: a task in progress is found
        self.assertIn("<!-- missing: AR-XX-001 -->", out)
        self.assertIn("--capabilities XX=<name>", err)
        out, err = self.build("2", "--capabilities", "XX=Rival Content")
        self.assertIn("Content text.", out)
        self.assertNotIn("Captain text.", out)

    def test_a_task_in_progress_is_not_copied_into_the_task_before_it(self):
        self.assertNotIn("Second task", self.build("1")[0])

    def test_ambiguous_id_copies_every_match_and_warns(self):
        out, err = self.build("3")
        self.assertIn("Captain text.", out)
        self.assertIn("Content text.", out)
        self.assertIn("several capabilities", err)
        out, err = self.build("1", "--requirements", "Rival Captain:AR-001")
        self.assertEqual(out.count("Captain text."), 1)

    def test_list_notes_ranges_and_what_is_left_out(self):
        out, err = self.build("1")
        for text in ("- **R2 — Values**", "  - Values of option A.", "| x | 1 |", "**R4", "**R5", "**R6"):
            self.assertIn(text, out)
        self.assertNotIn("Loose text", out)
        self.assertNotIn("**R1 ", out)
        self.assertNotIn("**R7", out)
        self.assertIn("not copied: R7", out)
        self.assertIn("R7", err)
        self.assertIn("**R7", self.build("1", "--clarifications", "R7")[0])

    def test_decision_table_still_works(self):
        table = "\n## Clarifications\n\n| Id | Decision |\n|---|---|\n| Q1 | one |\n| Q2 | two |\n| Q12 | twelve |\n"
        self.write("## Milestone 1: M\n\n- [ ] 1\\. T, see Q2 and Q12, Q9\n  - _Requirements: FR-001_\n",
                   "## Functional\n\n### FR-001: F\nText\n" + table)
        out, err = self.build("1", "--clarifications", "Q3")
        self.assertIn("| Id | Decision |\n|---|---|\n| Q2 | two |\n| Q12 | twelve |", out)
        self.assertNotIn("| Q1 | one |", out)
        self.assertIn("<!-- missing: Q3 -->", out)
        self.assertIn("Q9", err)

    def proposal(self, solution):
        with open(os.path.join(self.tmp.name, "proposal.md"), "w", encoding="utf-8") as f:
            f.write("# Change Proposal: Demo\n\n## Why\nBecause.\n\n## Technical Solution\n\nIntro.\n\n" + solution
                    + "\n## Impact\n\n### Data at risk\nImpact text.\n")

    def test_solution_excerpts_from_the_proposal(self):
        self.proposal("### Library/Framework Changes\n\nNo library changes.\n\n### Core-flow changes\nFlow text, see R7.\n\n"
                      "```mermaid\nflowchart TD\n```\n\n### Data Model / DB Schema Changes\nModel text.\n\n#### Fields\nField text.\n\n"
                      "### API Breaking Changes\nNone. The version changes.\n\n### Session lifecycle\nLife text.\n")
        out, err = self.build("1")
        for text in ("## Solution excerpts (verbatim from proposal.md)\n\n### Core-flow changes", "flowchart TD", "Field text.",
                     "None. The version changes.", "<!-- subsections of the Technical Solution not copied: Session lifecycle -->"):
            self.assertIn(text, out)
        for text in ("No library changes", "Impact text", "Life text", "Because."):
            self.assertNotIn(text, out)
        self.assertIn("Session lifecycle", err)
        self.assertIn("not copied: R7", out)

    def test_solution_excerpts_can_be_chosen_or_left_out(self):
        self.proposal("### Core Flow Changes\nFlow text.\n\n### Session lifecycle\nLife text.\n")
        out, err = self.build("1", "--solution", "session,nothing like it")
        self.assertIn("Life text.", out)
        self.assertNotIn("Flow text.", out)
        self.assertIn("'nothing like it'", err)
        self.assertNotIn("Solution", self.build("1", "--no-solution")[0])

    def test_a_comment_in_a_code_block_is_no_heading(self):
        self.proposal("### Data Model\n```yaml\n# users table\nid: int\n```\nAfter the block.\n\n"
                      "~~~sql\n## not a heading\n~~~\n\n### API Breaking Changes\nThe field goes away.\n")
        out, err = self.build("1")
        for text in ("# users table\nid: int\n```\nAfter the block.", "## not a heading", "The field goes away."):
            self.assertIn(text, out)
        self.assertNotIn("Impact text", out)
        self.assertNotIn("nothing is copied", err)

    def test_a_code_block_that_is_never_closed_hides_nothing(self):
        self.proposal("### Data Model\n```yaml\nid: int\n\n### API Breaking Changes\nThe field goes away.\n")
        out = self.build("1")[0]
        self.assertIn("The field goes away.", out)
        self.assertNotIn("Impact text", out)

    def test_a_solution_that_gives_no_excerpt_is_named(self):
        self.proposal("Only prose.\n")
        self.assertIn("has no ### subsections", self.build("1")[1])
        with open(os.path.join(self.tmp.name, "proposal.md"), "w") as f:
            f.write("# P\n\n## Design\n\n### Data Model\nText.\n")
        self.assertIn("no ## Technical Solution heading", self.build("1")[1])
        self.assertNotIn("nothing is copied", self.build("1", "--no-solution")[1])
        self.proposal("### Data Model\nNone.\n")
        self.assertNotIn("nothing is copied", self.build("1")[1])

    def test_no_proposal_no_section_and_a_hand_written_solution_is_named(self):
        self.assertNotIn("Solution excerpts", self.build("1")[0])
        with open(os.path.join(self.tmp.name, "design.md"), "w") as f:
            f.write("# Design\n")
        self.assertIn("design.md: nothing is copied", self.build("1")[1])


if __name__ == "__main__":
    unittest.main()
