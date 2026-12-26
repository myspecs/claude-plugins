"""Tests for skills/integrate/scripts/gate.py and spec-scan.py, through their command lines.

gate.py runs against a throwaway repository with a local bare origin and a stub `gh`, so no network is used.
Run from the repository root: python3 -m unittest discover -s tests/myspec-factory -v
Python 3 standard library only.
"""
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(ROOT, "plugins", "myspec-factory", "skills", "integrate", "scripts")
GATE = os.path.join(SCRIPTS, "gate.py")
SCAN = os.path.join(SCRIPTS, "spec-scan.py")

GH_STUB = r"""#!/usr/bin/env python3
import json, os, sys
d = json.load(open(os.environ["GATE_STUB"]))
a = sys.argv[1:]
if a[:2] == ["repo", "view"]:
    print("o/r\tmain\tADMIN")
elif a[:2] == ["pr", "view"]:
    print(json.dumps(d["pr"]))
elif a[:2] == ["api", "graphql"]:
    nodes = [{"isResolved": r} for r in d.get("threads", [])]
    print(json.dumps({"data": {"repository": {"pullRequest": {"reviewThreads": {"totalCount": len(nodes), "nodes": nodes}}}}}))
elif any("/reviews" in x for x in a):
    print("\n".join("\t".join(r) for r in d.get("reviews", [])))
elif any("/rules/branches/" in x for x in a):
    print("[]")
else:
    sys.stderr.write("HTTP 404: Not Found\n"); sys.exit(1)
"""


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="gatetest-")
        self.clone = os.path.join(self.tmp, "clone")
        origin = os.path.join(self.tmp, "origin.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", self.clone], check=True)
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.git("config", "commit.gpgsign", "false")
        self.git("remote", "add", "origin", origin)
        self.commit("src/app.ts", "one")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "-c", "feat")
        self.head = self.commit("src/app.ts", "two")
        bindir = os.path.join(self.tmp, "bin")
        os.makedirs(bindir)
        gh = os.path.join(bindir, "gh")
        with open(gh, "w") as f:
            f.write(GH_STUB)
        os.chmod(gh, os.stat(gh).st_mode | stat.S_IEXEC)
        self.stub = os.path.join(self.tmp, "stub.json")
        self.env = dict(os.environ, PATH=bindir + os.pathsep + os.environ["PATH"], GATE_STUB=self.stub)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *args):
        return subprocess.run(["git", "-C", self.clone, *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, path, text):
        full = os.path.join(self.clone, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", path)
        return self.git("rev-parse", "HEAD")

    def gate(self, *args, state="CLEAN", checks=(), reviews=(), report="- Task: 1"):
        head = self.git("rev-parse", "HEAD")
        with open(self.stub, "w") as f:
            json.dump({"reviews": list(reviews), "pr": {
                "number": 7, "title": "task 1: x", "state": "OPEN", "isDraft": False, "headRefOid": head,
                "headRefName": "feat", "baseRefName": "main", "mergeStateStatus": state, "autoMergeRequest": None,
                "body": "## Factory report\n" + report, "comments": [],
                "statusCheckRollup": [{"__typename": "CheckRun", "name": n, "status": "COMPLETED", "conclusion": c}
                                      for n, c in checks]}}, f)
        r = subprocess.run([sys.executable, GATE, self.clone, "7", *args], capture_output=True, text=True, env=self.env)
        return r.returncode, r.stdout + r.stderr

    def test_reviewer_and_ci_in_use(self):
        ok = [("bot", "APPROVED", self.head)]
        args = ("--reviewer", "bot", "--verified-sha", self.head)
        self.assertEqual(self.gate(*args, reviews=ok, checks=[("test", "SUCCESS")])[0], 0)
        code, out = self.gate(*args, reviews=ok, checks=[("test", "FAILURE")], state="UNSTABLE")
        self.assertEqual(code, 1)
        self.assertIn("gate: FAIL (items 2, 4)", out)
        code, out = self.gate(*args, reviews=[("bot", "APPROVED", "0" * 40)], checks=[("test", "SUCCESS")])
        self.assertIn("gate: FAIL (items 1)", out)

    def test_manager_and_ignored_ci_pass_with_proof(self):
        code, out = self.gate("--reviewer", "manager", "--ci", "ignored", "--verified-sha", self.head,
                              "--check-sha", self.head, checks=[("test", "FAILURE")], state="UNSTABLE")
        self.assertEqual(code, 0, out)
        self.assertNotIn("test=FAILURE", out)

    def test_ignored_ci_needs_proof_that_covers_the_head(self):
        args = ("--reviewer", "manager", "--ci", "ignored", "--check-sha", self.head, "--verified-sha")
        self.assertIn("gate: FAIL (items 2)", self.gate(*args[:4], "--verified-sha", self.head)[1])
        docs = self.commit("README.md", "words")
        self.assertEqual(self.gate(*args, docs)[0], 0)
        code = self.commit("src/app.ts", "three")
        self.assertIn("gate: FAIL (items 2)", self.gate(*args, code)[1])
        self.assertIn("gate: FAIL (items 2, 5)", self.gate(*args, self.head)[1])

    def test_manager_does_not_override_requested_changes_or_blocked(self):
        args = ("--reviewer", "manager", "--ci", "ignored", "--verified-sha", self.head, "--check-sha", self.head)
        self.assertIn("gate: FAIL (items 1)", self.gate(*args, reviews=[("ann", "CHANGES_REQUESTED", self.head)])[1])
        self.assertIn("gate: FAIL (items 4)", self.gate(*args, state="BLOCKED")[1])

    def test_a_report_whose_own_check_still_runs_does_not_pass(self):
        args = ("--reviewer", "manager", "--ci", "ignored", "--verified-sha", self.head, "--check-sha", self.head)
        self.assertIn("gate: FAIL (items 6)", self.gate(*args, report="- Test run: running since 02:10Z")[1])
        self.assertEqual(self.gate(*args, report="- Test run: npm run check -> exit 0, 750 passed (running 3 workers)")[0], 0)

    def test_the_first_exit_code_of_the_own_check_counts(self):
        args = ("--reviewer", "manager", "--ci", "ignored", "--verified-sha", self.head, "--check-sha", self.head)
        red = "- Test run: `npm run check` on abc -> **exit 1**, one test timed out; alone it passed: npx playwright -> exit 0"
        code, out = self.gate(*args, report=red)
        self.assertEqual(code, 1)
        self.assertIn("gate: FAIL (items 6)", out)
        self.assertIn("ended with exit 1", out)
        code, out = self.gate(*args, "--own-check", "exit 1: a.spec.ts hit its limit; the separate check passed", report=red)
        self.assertEqual(code, 0, out)
        self.assertIn("WARN 6 own check: the agent's own full check ended with exit 1; accepted: exit 1: a.spec.ts", out)
        for clean in ("- Test run: `npm run check` -> exit 0. 5 passed", "- **Test run:** x → exit code `0`"):
            code, out = self.gate(*args, report=clean)
            self.assertEqual(code, 0, out)
            self.assertNotIn("own check", out)
        for red in ("npm run check -> exit code: 1; retry -> exit 0", "x -> failed, exit 1; retry -> exit 0",
                    "x (exit 1); alone -> exit 0", "x exited with code 2, then -> exit 0"):
            self.assertIn("gate: FAIL (items 6)", self.gate(*args, report="- Test run: " + red)[1], red)
        code, out = self.gate(*args, report="- Test run: x -> exit 0; the optional benchmark: exit 3")
        self.assertEqual(code, 0, out)
        self.assertIn("also names an exit code that is not 0", out)
        self.assertIn("has no '-> exit <code>'", self.gate(*args, report="- Test run: all good")[1])

    def test_a_running_own_check_needs_a_reason_and_a_separate_check(self):
        args = ("--reviewer", "manager", "--ci", "ignored", "--verified-sha", self.head)
        running = "- Test run: running since 02:10Z"
        code, out = self.gate(*args, "--check-sha", self.head, "--own-check", "still running", report=running)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.gate(*args, "--own-check", "still running", report=running)[0], 2)
        self.assertEqual(self.gate(*args, "--check-sha", self.head, "--own-check", " ", report=running)[0], 2)
        self.assertIn("FAIL (items 6)", self.gate(*args, "--check-sha", self.head, "--own-check", "x",
                                                  report=running + "\n- Open question: y")[1])

    def test_check_sha_without_ignored_ci_is_refused(self):
        self.assertEqual(self.gate("--reviewer", "bot", "--check-sha", self.head)[0], 2)


class SpecScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="scantest-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scan(self, files, *args):
        for name, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.tmp, name)), exist_ok=True)
            with open(os.path.join(self.tmp, name), "w") as f:
                f.write(text)
        r = subprocess.run([sys.executable, SCAN, "--dir", self.tmp, *args], capture_output=True, text=True)
        return r.returncode, r.stdout.splitlines()

    def test_finds_mentions_ranges_and_phrases(self):
        code, lines = self.scan({"solution.md": "Task 16 corrects this.\nThe lock is not built.\nTasks 12-15 share it.\n"
                                                "Task 160 is other.\nAll fine.\n"}, "--tasks", "14,16")
        self.assertEqual(code, 1)
        self.assertEqual([l.split(" ")[0] for l in lines], ["solution.md:1", "solution.md:2", "solution.md:3"])

    def test_skips_history_drafts_and_logs(self):
        code, lines = self.scan({
            "requirements.md": "## Clarifications\n- C1: Task 3 is not yet built.\n"
                               "### Session 2026-12-01\n- C2: Task 3 decided again.\n",
            "tasks.md": "- Merged: PR #1, task 3\nnot yet\n",
            "ada-drafts/solution.md": "Task 3", "factory-run.md": "Task 3"}, "--tasks", "3")
        self.assertEqual((code, lines), (0, ["spec-scan: nothing found"]))

    def test_history_ends_at_a_heading_of_the_same_level(self):
        text = "## Clarifications\n### Session\n- Task 3 again\n## Known Gaps\n- Task 3 left this open\n"
        self.assertEqual(self.scan({"requirements.md": text}, "--tasks", "3"),
                         (1, ["requirements.md:5 task 3: - Task 3 left this open"]))

    def test_bad_input(self):
        self.assertEqual(self.scan({}, "--tasks", "x")[0], 2)


if __name__ == "__main__":
    unittest.main()
