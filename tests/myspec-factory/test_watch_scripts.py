"""Tests for plugins/myspec-factory/skills/watch/scripts/pr-watch.sh and team-watch.sh.

Stub `gh` and `git fetch` on PATH, so no network is used. Each `gh pr list` call takes the next
line of the scenario (the last one repeats); a line is `STATE PENDING FAILING` or `FAIL`.

Run from the repository root: python3 -m unittest discover -s tests/myspec-factory -v
Python 3 standard library only.
"""
import json
import os
import shutil
import signal
import stat
import subprocess
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPTS = os.path.join(ROOT, "plugins", "myspec-factory", "skills", "watch", "scripts")
PR_WATCH = os.path.join(SCRIPTS, "pr-watch.sh")
TEAM_WATCH = os.path.join(SCRIPTS, "team-watch.sh")
CHECK_WAIT = os.path.join(SCRIPTS, "check-wait.sh")

GH_STUB = r"""#!/usr/bin/env bash
dir="$STUB_DIR"
case "$1 $2" in
  "pr list")
    n=$(cat "$dir/n" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$dir/n"
    total=$(wc -l < "$dir/scenario" | tr -d ' ')
    [ "$n" -gt "$total" ] && n=$total
    line=$(sed -n "${n}p" "$dir/scenario")
    [ "$line" = FAIL ] && exit 1
    [ "$line" = NONE ] && exit 0
    set -- $line
    failing=${3:-}; [ "$failing" = - ] && failing=""
    printf '7\037abcdef1234567890\037%s\037false\037REVIEW_REQUIRED\037%s\037%s\037feat/x\n' "$1" "$failing" "$2" ;;
  "repo view") echo o/r ;;
  "pr view") while [ $# -gt 1 ]; do shift; [ "$1" = --jq ] && exec jq -r "$2" "$dir/comments.json"; done ;;
  "api --paginate") echo "bot APPROVED abcdef1234567890" ;;
  *) exit 0 ;;
esac
"""

GIT_STUB = r"""#!/usr/bin/env bash
case "$1" in
  fetch) exit 0 ;;
  for-each-ref) exit 0 ;;
  *) exec "$REAL_GIT" "$@" ;;
esac
"""


class WatchScriptsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="watchtest-")
        self.bin = os.path.join(self.tmp, "bin")
        self.clone = os.path.join(self.tmp, "clone")
        os.makedirs(self.bin)
        real_git = shutil.which("git")
        subprocess.run([real_git, "init", "-q", self.clone], check=True)
        for name, body in (("gh", GH_STUB), ("git", GIT_STUB)):
            path = os.path.join(self.bin, name)
            with open(path, "w") as f:
                f.write(body)
            os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
        self.env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ["PATH"],
                        STUB_DIR=self.tmp, REAL_GIT=real_git, PR_WATCH_MIN_INTERVAL="1")
        self.state = os.path.join(self.tmp, "state")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def scenario(self, *lines):
        with open(os.path.join(self.tmp, "scenario"), "w") as f:
            f.write("\n".join(lines) + "\n")
        try:
            os.remove(os.path.join(self.tmp, "n"))
        except FileNotFoundError:
            pass

    def pr_watch(self, *extra, run_for=None):
        """Run pr-watch.sh; return (exit code or None if it was stopped, lines without the time)."""
        args = [PR_WATCH, self.clone, "task 1", "--since", "2026-11-15T00:00:00Z",
                "--interval", "1", *extra]
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, env=self.env)
        try:
            out, _ = p.communicate(timeout=run_for or 30)
            code = p.returncode
        except subprocess.TimeoutExpired:
            p.terminate()
            out, _ = p.communicate()
            code = None
        return code, [l.split(" ", 1)[1] for l in out.splitlines() if l.strip()]

    def test_shrinking_pending_count_is_silent(self):
        self.scenario("OPEN 5", "OPEN 4", "OPEN 3", "OPEN 0", "MERGED 0")
        code, lines = self.pr_watch()
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 4, lines)
        self.assertTrue(lines[0].endswith("pending=5"))
        self.assertTrue(lines[1].endswith("pending=0"))
        self.assertIn("state=MERGED", lines[2])
        self.assertEqual(lines[3], "done: PR #7 state=MERGED")

    def test_new_failing_check_prints(self):
        self.scenario("OPEN 3", "OPEN 2 lint", "MERGED 0 lint")
        code, lines = self.pr_watch()
        self.assertEqual(code, 0)
        self.assertIn("failing=[lint] pending=2", lines[1])

    def test_state_restart_replays_nothing(self):
        self.scenario("OPEN 3")
        _, first = self.pr_watch("--state", self.state, run_for=4)
        self.assertEqual(len(first), 1, first)
        self.scenario("OPEN 2")
        _, again = self.pr_watch("--state", self.state, run_for=4)
        self.assertEqual(again, [])

    def test_merged_done_not_replayed_on_restart(self):
        self.scenario("MERGED 0")
        code, first = self.pr_watch("--state", self.state)
        self.assertEqual((code, first[-1]), (0, "done: PR #7 state=MERGED"))
        self.scenario("MERGED 0")
        code, again = self.pr_watch("--state", self.state)
        self.assertEqual((code, again), (0, []))

    def test_single_failure_is_silent_and_recovery_reprints_nothing(self):
        self.scenario("OPEN 0", "FAIL", "OPEN 0", "MERGED 0")
        code, lines = self.pr_watch()
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 3, lines)
        self.assertNotIn("github-unreachable", " ".join(lines))

    def test_outage_prints_once(self):
        self.scenario("OPEN 0", "FAIL", "FAIL", "FAIL", "OPEN 0", "MERGED 0")
        code, lines = self.pr_watch()
        self.assertEqual(code, 0)
        self.assertEqual(sum(l.startswith("github-unreachable") for l in lines), 1, lines)
        self.assertEqual(sum("state=OPEN" in l for l in lines), 1, lines)

    def test_ignored_ci_prints_no_check_changes(self):
        self.scenario("OPEN 5", "OPEN 2 lint", "OPEN 0 lint", "MERGED 0 lint")
        code, lines = self.pr_watch("--ci-ignored", "--reviewer", "manager", "--rerequest")
        self.assertEqual((code, len(lines)), (0, 3), lines)
        self.assertTrue(lines[0].endswith("failing=[] pending=0 ci=ignored"))

    def test_once_ends_at_each_change(self):
        self.scenario("OPEN 3")
        code, lines = self.pr_watch("--once", "--state", self.state)
        self.assertEqual((code, len(lines)), (0, 1), lines)
        self.scenario("OPEN 3", "OPEN 2", "OPEN 0")
        code, lines = self.pr_watch("--once", "--state", self.state)
        self.assertEqual((code, len(lines)), (0, 1), lines)
        self.assertTrue(lines[0].endswith("pending=0"))
        code, lines = self.pr_watch("--once", "--state", self.state, "--max-minutes", "0")
        self.assertEqual((code, lines), (3, ["no-change after 0 minutes"]))
        code, lines = self.pr_watch("--once", "--state", self.state, "--max-minutes", "00", "--interval", "08")
        self.assertEqual((code, lines), (3, ["no-change after 0 minutes"]))

    def test_check_wait_reads_only_trusted_results_for_the_head(self):
        head, other = "a" * 40, "b" * 40

        def comment(sha, verdict, who="OWNER", at="2026-12-24T10:00:00Z", full="npm run check -> exit 0, 5 passed"):
            return {"authorAssociation": who, "createdAt": at, "url": "u",
                    "body": f"## Independent check\r\n- Head: {sha}\r\n- Verdict: {verdict}\r\n- Full check: {full}\r\n"}

        def wait(*comments, args=()):
            with open(os.path.join(self.tmp, "comments.json"), "w") as f:
                json.dump({"comments": list(comments)}, f)
            return subprocess.run([CHECK_WAIT, self.clone, "7", head, "--interval", "1", "--max-minutes", "0", *args],
                                  capture_output=True, text=True, env=self.env, timeout=20).returncode

        self.assertEqual(wait(comment(head, "pass")), 0)
        self.assertEqual(wait(comment(head, "unfinished")), 3)
        for full in ("npm run check -> exit 1, 3 failed. **There is no exit 0 run.**", "npm run check -> exit 01", "ok"):
            self.assertEqual(wait(comment(head, "pass", full=full)), 3, full)
        self.assertEqual(wait(comment(head, "pass", full="npm run check -> exit 0")), 0)
        self.assertEqual(wait(comment(head, "pass"), comment(head, "fail", at="2026-12-24T11:00:00Z")), 1)
        self.assertEqual(wait(comment(other, "pass"), comment(head, "pass", who="NONE")), 3)
        old_fail = comment(head, "fail")
        since = ("--since", "2026-12-24T10:30:00Z")
        self.assertEqual(wait(old_fail, args=since), 3)
        self.assertEqual(wait(old_fail, comment(head, "pass", at="2026-12-24T11:00:00Z"), args=since), 0)
        self.assertEqual(wait(old_fail, args=("--since", "yesterday")), 2)
        self.assertEqual(wait(comment(head, "pass"), args=("--max-minutes", "08")), 0)

    def test_check_wait_says_how_long_the_result_took(self):
        head = "a" * 40

        def wait(verdict, full, *args):
            with open(os.path.join(self.tmp, "comments.json"), "w") as f:
                json.dump({"comments": [{"authorAssociation": "OWNER", "createdAt": "2026-12-24T10:17:40Z", "url": "u",
                           "body": f"## Independent check\n- Head: {head}\n- Verdict: {verdict}\n- Full check: x -> {full}\n"}]}, f)
            r = subprocess.run([CHECK_WAIT, self.clone, "7", head, "--interval", "1", "--max-minutes", "0", *args],
                               capture_output=True, text=True, env=self.env, timeout=20)
            return r.returncode, r.stdout.strip().split("verdict=")[1]

        since = ("--since", "2026-12-24T10:00:00Z")
        self.assertEqual(wait("pass", "exit 0", *since), (0, "pass minutes=17 u"))
        self.assertEqual(wait("pass", "exit 1", *since), (3, "pass full-check=not-clean minutes=17 u"))
        self.assertEqual(wait("fail", "exit 1", *since), (1, "fail minutes=17 u"))
        self.assertEqual(wait("pass", "exit 0"), (0, "pass u"))

    def test_check_wait_for_a_review_ignores_checks(self):
        head = "a" * 40

        def wait(title, verdict, *args):
            with open(os.path.join(self.tmp, "comments.json"), "w") as f:
                json.dump({"comments": [{"authorAssociation": "OWNER", "createdAt": "2026-12-24T10:17:40Z", "url": "u",
                           "body": f"## Independent {title}\n- Head: {head}\n- Verdict: {verdict}\n"}]}, f)
            return subprocess.run([CHECK_WAIT, self.clone, "7", head, "--interval", "1", "--max-minutes", "0", *args],
                                  capture_output=True, text=True, env=self.env, timeout=20).returncode

        review = ("--kind", "review")
        self.assertEqual([wait("review", v, *review) for v in ("pass", "fail", "unfinished")], [0, 1, 3])
        self.assertEqual((wait("check", "pass", *review), wait("review", "pass"), wait("review", "pass", "--kind", "x")), (3, 3, 2))

    def registry(self, **assignment):
        path = os.path.join(self.tmp, "factory-sessions.json")
        with open(path, "w") as f:
            json.dump({"team": [{"agent": "a1", "assignments": [dict({"id": "a1-1", "pr": 7}, **assignment)]}]}, f)
        return path

    def test_nothing_is_printed_before_the_pull_request(self):
        self.scenario("NONE", "NONE", "OPEN 0", "MERGED 0")
        code, lines = self.pr_watch()
        self.assertEqual((code, len(lines)), (0, 3), lines)
        self.assertIn("PR #7 state=OPEN", lines[0])
        self.scenario("NONE", "OPEN 0", "MERGED 0")
        code, lines = self.pr_watch("--branches")
        self.assertEqual((code, len(lines)), (0, 4), lines)
        self.assertTrue(lines[0].endswith("no PR yet"), lines)

    def test_own_merge_is_silent_and_a_foreign_one_is_not(self):
        for known in ({"status": "merged"}, {"status": "pr-open", "merge_sha": "abc"}):
            self.scenario("OPEN 0", "MERGED 0")
            code, lines = self.pr_watch("--registry", self.registry(**known))
            self.assertEqual((code, len(lines)), (0, 1), lines)
        path = self.registry(status="pr-open")
        self.scenario("OPEN 0", "MERGED 0")
        code, lines = self.pr_watch("--registry", path)
        self.assertEqual((code, lines[-1]), (0, "done: PR #7 state=MERGED"))
        self.assertEqual(len(lines), 3, lines)
        self.scenario("CLOSED 0")   # a pull request closed without a merge is always told
        code, lines = self.pr_watch("--registry", self.registry(status="merged"))
        self.assertEqual((code, lines[-1]), (0, "done: PR #7 state=CLOSED"))
        r = subprocess.run([PR_WATCH, self.clone, "task 1", "--registry", path + ".none"],
                           capture_output=True, text=True, env=self.env, timeout=10)
        self.assertEqual(r.returncode, 2)

    def test_bad_interval_is_refused(self):
        # An empty value is refused by bash's ${2:?} (exit 1); malformed ones by the check (exit 2).
        for bad in ("90s", "1.5", ""):
            r = subprocess.run([PR_WATCH, self.clone, "task 1", "--interval", bad],
                               capture_output=True, text=True, env=self.env, timeout=10)
            self.assertIn(r.returncode, (1, 2) if bad == "" else (2,), bad)
            r = subprocess.run([TEAM_WATCH, self.clone, "--interval", bad, "A a1-1|task 1|2026-11-15T00:00:00Z"],
                               capture_output=True, text=True, env=self.env, timeout=10)
            self.assertIn(r.returncode, (1, 2) if bad == "" else (2,), bad)

    def test_team_watch_tags_lines_and_leaves_no_children(self):
        self.scenario("OPEN 3")
        p = subprocess.Popen([TEAM_WATCH, self.clone, "--interval", "1", "--fresh",
                              "Ada a1-1|task 1|2026-11-15T00:00:00Z",
                              "Linus a2-1|task 2|2026-11-15T00:00:00Z"],
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=self.env)
        time.sleep(4)
        p.send_signal(signal.SIGTERM)
        out, _ = p.communicate(timeout=10)
        self.assertIn("[Ada a1-1] branches=", out)
        self.assertIn("[Linus a2-1] branches=", out)
        time.sleep(6)  # children notice the missing parent within one 5-second step
        ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
        self.assertNotIn(self.clone, ps)

    def test_team_watch_accepts_the_command_the_registry_prints(self):
        folder = os.path.join(self.clone, ".specs", "b")
        os.makedirs(folder)
        path = os.path.join(folder, "factory-sessions.json")
        with open(path, "w") as f:
            json.dump({"bundle": "b", "policy": {"ci": "ignored", "reviewer": "manager"}, "team": [
                {"agent": "a1", "name": "Ada", "worker_id": "w:a1.r2", "assignments": [
                    {"id": "a1-1", "tasks": "1,2", "status": "running", "assigned_at": "2026-11-15T00:00:00Z"}]}]}, f)
        registry = os.path.join(ROOT, "plugins", "myspec-factory", "skills", "dispatch", "scripts", "registry.py")
        command = subprocess.run(["python3", registry, "--file", path, "watch-command"],
                                 capture_output=True, text=True, check=True).stdout.strip()
        self.scenario("MERGED 0")
        r = subprocess.run(command + " --interval 1", shell=True, capture_output=True, text=True, env=self.env, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("[Ada a1-1] done: PR #7 state=MERGED", r.stdout)


if __name__ == "__main__":
    unittest.main()
