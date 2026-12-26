"""Tests for plugins/myspec-factory/skills/dispatch/scripts/registry.py, through its command line.

Run from the repository root: python3 -m unittest discover -s tests/myspec-factory -v
Python 3 standard library only, like the script.
"""
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.environ.get("REGISTRY_SCRIPT") or os.path.join(
    ROOT, "plugins", "myspec-factory", "skills", "dispatch", "scripts", "registry.py")


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.makedirs(os.path.join(self.tmp.name, ".specs", "b"))
        self.file = os.path.join(self.tmp.name, ".specs", "b", "factory-sessions.json")
        with open(self.file, "w") as f:
            json.dump({"project_id": "p", "bundle": "b", "team": []}, f)

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmd(self, *args, ok=True):
        r = subprocess.run([sys.executable, SCRIPT, "--file", self.file, *args],
                           capture_output=True, text=True)
        if ok:
            self.assertEqual(r.returncode, 0, f"{args}: {r.stderr}")
        return r

    def data(self):
        with open(self.file) as f:
            return json.load(f)

    def add(self, agent, *extra):
        return self.run_cmd("add-agent", "--agent", agent, "--path", "cloud-cli", "--session-id",
                            f"session_{agent}_{len(self.data()['team'])}", "--url", "u",
                            "--started-at", "2026-11-06T10:00:00Z", *extra)

    def test_finished_sessions_over_all_bundles(self):
        def agent(slot, sid, status, *jobs, **extra):
            return dict({"agent": slot, "title": f"Ada ({slot})", "session_id": sid, "status": status,
                         "assignments": [{"id": f"{slot}-{n}", "status": s, "pr": pr} for n, (s, pr) in enumerate(jobs, 1)]}, **extra)
        os.makedirs(os.path.join(self.tmp.name, ".specs", "old"))
        with open(os.path.join(self.tmp.name, ".specs", "old", "factory-sessions.json"), "w") as f:
            json.dump({"bundle": "old", "team": [
                agent("a1", "session_1", "retired", ("merged", 4), ("merged", 6)),
                agent("a2", "session_2", "idle", ("merged", 5)),
                agent("a3", "session_3", "retired", ("merged", 7), archived_at="2026-12-26T03:00:00Z"),
                agent("a4", "local-4", "retired", ("merged", 8)),
                agent("a5", "session_live", "retired", ("merged", 9))]}, f)
        with open(self.file, "w") as f:
            json.dump({"bundle": "b", "team": [
                agent("a1", "session_live", "running", ("running", None)),
                agent("a2", "session_6", "replaced", ("merged", 10)),
                agent("a3", "session_7", "replaced", ("pr-open", 11))]}, f)
        r = self.run_cmd("finished-sessions")
        self.assertEqual(r.stdout.splitlines(), ["Ada (a1): session_1 | old a1 | PRs 4, 6", "Ada (a2): session_6 | b a2 | PRs 10"])
        self.assertEqual(len(r.stderr.splitlines()), 2)   # the working session_live is no news
        for sid in ("session_2", "session_7"):
            self.assertIn(sid, r.stderr)
        self.run_cmd("agent", "--agent", "a2", "archived_at=2026-12-26T03:00:00Z")
        self.assertNotIn("session_6", self.run_cmd("finished-sessions").stdout)

    def finished(self, **bundles):
        """finished-sessions for bundles given as lists of (session id, agent status, [(assignment status, pr)], extra)."""
        for bundle, team in bundles.items():
            os.makedirs(os.path.join(self.tmp.name, ".specs", bundle), exist_ok=True)
            with open(os.path.join(self.tmp.name, ".specs", bundle, "factory-sessions.json"), "w") as f:
                json.dump({"bundle": bundle, "team": [
                    dict({"agent": f"a{i}", "title": f"Ada (a{i})", "session_id": sid, "status": status, "assignments": [
                        {"id": f"a{i}-{n}", "status": s, "pr": pr} for n, (s, pr) in enumerate(jobs, 1)]}, **extra)
                    for i, (sid, status, jobs, extra) in enumerate(team, 1)]}, f)
        r = self.run_cmd("finished-sessions")
        return r.stdout, r.stderr

    def test_a_session_with_open_work_in_any_bundle_is_never_printed(self):
        done, still = [("merged", 4)], [("pr-open", 9)]
        for old, new in ((done, still), (still, done)):
            out, err = self.finished(old=[("session_1", "retired", old, {})], b=[("session_1", "retired", new, {})])
            self.assertEqual(out, "")
            self.assertIn("pr-open", err)
        out, _ = self.finished(old=[("session_1", "retired", done, {"archived_at": "2026-12-26T03:00:00Z"})],
                               b=[("session_1", "retired", done, {})])
        self.assertEqual(out, "")   # archived under one entry is archived

    def test_an_ended_agent_of_this_run_is_named_and_a_working_one_is_not(self):
        for status, lines in (("ended", 1), ("running", 0), ("idle", 0)):
            out, err = self.finished(b=[("session_1", status, [("failed", None)], {})])
            self.assertEqual((out, len(err.splitlines())), ("", lines), status)

    def test_work_that_never_merged_is_kept_for_a_check_by_hand(self):
        for jobs in ([("failed", None)], [("merged", 4), ("failed", None)], [("reassigned", 7)], [("someday", 8)]):
            out, err = self.finished(b=[("session_1", "replaced", jobs, {})])
            self.assertEqual(out, "", jobs)
            self.assertIn("check by hand", err)
            self.assertIn(jobs[-1][0], err)
        self.assertIn("session_1", self.finished(b=[("session_1", "replaced", [("merged", 4)], {})])[0])

    # run rules and a missing registry
    def test_policy_creates_the_registry_and_keeps_rules_for_the_next_run(self):
        self.file = os.path.join(self.tmp.name, ".specs", "new", "factory-sessions.json")
        self.assertEqual(self.run_cmd("policy-defaults", ok=False).returncode, 1)
        self.run_cmd("policy", "ci=ignored", "reviewer=manager", "team_size=3")
        self.assertEqual((self.data()["bundle"], self.data()["policy"]["ci"]), ("new", "ignored"))
        self.file = os.path.join(self.tmp.name, ".specs", "next", "factory-sessions.json")
        self.assertEqual(self.run_cmd("policy-defaults").stdout.split(), ["ci=ignored", "reviewer=manager"])
        self.assertFalse(os.path.exists(self.file))

    def test_plugin_change_is_told_until_the_rules_were_read(self):
        log = os.path.join(self.tmp.name, ".specs", "b", "factory-run.md")
        self.assertEqual(self.run_cmd("plugin", ok=False).returncode, 3)   # a registry of an older version
        self.assertIn("PLUGIN CHANGED", self.run_cmd("log", "--run-log", log, "x").stdout)
        self.assertIn("PLUGIN CHANGED", self.run_cmd("policy", "team_size=1").stdout)
        self.add("a1")
        r = self.run_cmd("assign", "--agent", "a1", "--tasks", "1", "--title", "t", "--branch", "b")
        self.assertNotIn("PLUGIN", r.stdout)   # its output is the assignment id
        self.assertIn("PLUGIN CHANGED", r.stderr)
        self.assertNotIn("PLUGIN", self.run_cmd("name", "--agent", "a2").stdout)
        self.run_cmd("plugin", "--read")
        self.assertIn("unchanged", self.run_cmd("plugin").stdout)
        self.assertNotIn("PLUGIN", self.run_cmd("log", "--run-log", log, "y").stdout)
        self.assertEqual(subprocess.run([sys.executable, SCRIPT, "new-key"], capture_output=True).returncode, 0)

    def test_new_registry_starts_with_the_installed_version(self):
        self.file = os.path.join(self.tmp.name, ".specs", "new", "factory-sessions.json")
        self.assertNotIn("PLUGIN", self.run_cmd("init").stdout)
        self.assertEqual(self.run_cmd("plugin").returncode, 0)

    def test_policy_refuses_unknown_values(self):
        self.assertEqual(self.run_cmd("policy", "ci=off", ok=False).returncode, 2)
        self.assertNotIn("policy", self.data())

    def test_autonomy_and_follow_up_values(self):
        self.run_cmd("policy", "autonomy=whole-plan", "follow_ups=small")
        self.assertEqual(self.data()["policy"], {"autonomy": "whole-plan", "follow_ups": "small"})
        self.assertEqual(self.run_cmd("policy", "follow_ups=all", ok=False).returncode, 2)

    def test_standing_permissions_are_kept_for_the_next_run(self):
        text = "merge without asking when gate.py passes, but ask before new assignments"
        self.run_cmd("plugin", "--read")
        self.assertEqual(self.run_cmd("permit", text).stdout, f"1. {text}\n")
        self.run_cmd("permit", text)
        self.run_cmd("permit", "start  milestone 2\nwithout asking")
        self.assertEqual(self.data()["policy"]["permissions"], [text, "start milestone 2 without asking"])
        self.assertIn(f"policy.permission 1. {text}\n", self.run_cmd("show").stdout)
        here, self.file = self.file, os.path.join(self.tmp.name, ".specs", "next", "factory-sessions.json")
        self.assertEqual(self.run_cmd("policy-defaults").stdout,
                         f"permission={text}\npermission=start milestone 2 without asking\n")
        self.file = here
        self.run_cmd("permit", "--remove", "1")
        self.assertEqual(self.run_cmd("permit", "--remove", "1").stdout, "no standing permissions\n")
        self.assertEqual(self.run_cmd("policy-defaults", ok=False).returncode, 1)

    def test_saved_permissions_change_only_through_permit(self):
        shared = os.path.join(self.tmp.name, ".specs", "factory-policy.json")

        def saved():
            with open(shared) as f:
                return json.load(f)["permissions"]

        self.run_cmd("permit", "start milestone 2")
        self.run_cmd("permit", "merge without asking")
        old, self.file = self.file, os.path.join(self.tmp.name, ".specs", "next", "factory-sessions.json")
        # A new run that takes over nothing can still remove a declined one, and adding one keeps the others.
        self.assertEqual(self.run_cmd("permit", "--remove", "start  milestone 2").stdout, "no standing permissions\n")
        self.assertEqual(saved(), ["merge without asking"])
        self.run_cmd("permit", "add small tasks")
        self.assertEqual(self.data()["policy"]["permissions"], ["add small tasks"])
        self.assertEqual(saved(), ["merge without asking", "add small tasks"])
        # The older run still lists the removed one; its other rules must not bring it back.
        self.file = old
        self.run_cmd("policy", "ci=ignored")
        self.assertEqual(saved(), ["merge without asking", "add small tasks"])
        self.assertEqual(self.run_cmd("permit", "--remove", "never given", ok=False).returncode, 1)

    def test_permit_refusals(self):
        for args in ((), ("x", "--remove", "1"), (" ",), ("--remove", " "), ("wss://h/x",)):
            self.assertEqual(self.run_cmd("permit", *args, ok=False).returncode, 2, args)
        self.assertEqual(self.run_cmd("permit", "--remove", "1", ok=False).returncode, 1)
        self.assertEqual(self.run_cmd("policy", 'permissions=["x"]', ok=False).returncode, 2)
        self.assertNotIn("policy", self.data())

    def test_environment_choice_alone_is_no_saved_answer(self):
        path = os.path.join(self.tmp.name, ".specs", "factory-policy.json")
        with open(path, "w") as f:
            json.dump({"cloud_env": "default"}, f)
        self.assertEqual(self.run_cmd("policy-defaults", ok=False).returncode, 1)
        self.run_cmd("policy", "ci=ignored")
        with open(path) as f:
            self.assertEqual(json.load(f), {"cloud_env": "default", "ci": "ignored"})

    def test_missing_registry(self):
        self.file = os.path.join(self.tmp.name, ".specs", "new", "factory-sessions.json")
        self.assertEqual(self.run_cmd("show", ok=False).returncode, 1)
        self.assertEqual(self.run_cmd("name", "--agent", "a1").stdout.split("\t")[0], "Ada")
        self.assertFalse(os.path.exists(self.file))
        self.run_cmd("init", "--project-id", "p1")
        with open(os.path.join(ROOT, "plugins", "myspec-factory", ".claude-plugin", "plugin.json")) as f:
            version = json.load(f)["version"]
        self.assertEqual(self.data(), {"project_id": "p1", "bundle": "new", "team": [], "plugin_version": version})
        self.file = os.path.join(self.tmp.name, "elsewhere", "x.json")
        self.assertEqual(self.run_cmd("init", ok=False).returncode, 1)

    # names
    def test_default_name_follows_the_slot(self):
        self.assertEqual(self.run_cmd("name", "--agent", "a3").stdout.split("\t")[0], "Grace")
        self.add("a3")
        self.add("a1")
        names = {e["agent"]: (e["name"], e["title"]) for e in self.data()["team"]}
        self.assertEqual(names, {"a3": ("Grace", "Grace (a3)"), "a1": ("Ada", "Ada (a1)")})

    def test_parallel_names_and_adds_never_collide_or_get_lost(self):
        slots = [f"a{k}" for k in range(1, 13)]
        with ThreadPoolExecutor(len(slots)) as pool:
            names = list(pool.map(lambda s: self.run_cmd("name", "--agent", s).stdout.split("\t")[0], slots))
        self.assertEqual(len(set(names)), len(slots))
        with ThreadPoolExecutor(len(slots)) as pool:
            results = list(pool.map(lambda s: subprocess.run(
                [sys.executable, SCRIPT, "--file", self.file, "add-agent", "--agent", s, "--path", "cloud-cli",
                 "--session-id", f"session_{s}", "--url", "u", "--started-at", "t"],
                capture_output=True, text=True), slots))
        self.assertTrue(all(r.returncode == 0 for r in results), [r.stderr for r in results])
        team = self.data()["team"]
        self.assertEqual(sorted(e["agent"] for e in team), sorted(slots))
        self.assertEqual(sorted(e["name"] for e in team), sorted(names))

    def test_name_rules(self):
        self.add("a1")
        self.assertEqual(self.run_cmd("add-agent", "--agent", "a2", "--name", "Ada", "--path", "p",
                                      "--session-id", "s", "--url", "u", "--started-at", "t", ok=False).returncode, 2)
        self.assertEqual(self.run_cmd("add-agent", "--agent", "a2", "--name", "grace", "--path", "p",
                                      "--session-id", "s", "--url", "u", "--started-at", "t", ok=False).returncode, 2)
        # A replacement keeps the slot's name, and a different name is refused.
        self.assertEqual(self.run_cmd("name", "--agent", "a1", "--replace").stdout.strip(), "Ada\tAda (a1.r2)\tw:a1.r2")
        self.assertEqual(self.run_cmd("add-agent", "--agent", "a1", "--replace", "--name", "Bob", "--path", "p",
                                      "--session-id", "s", "--url", "u", "--started-at", "t", ok=False).returncode, 2)

    # replacement
    def test_replace_merges_the_queue(self):
        self.add("a1", "--queue", "1,2", "3", "4")
        self.add("a1", "--replace", "--queue", "4", "9")
        team = self.data()["team"]
        self.assertEqual(team[0]["status"], "replaced")
        self.assertEqual(team[0]["queue"], [])
        self.assertEqual(team[1]["worker_id"], "w:a1.r2")
        self.assertEqual(team[1]["queue"], ["4", "9", "1,2", "3"])

    def test_whois_rejects_a_replaced_session(self):
        self.add("a1")
        self.add("a1", "--replace")
        old, new = self.data()["team"]
        self.assertEqual(self.run_cmd("whois", "--from", "w:a1", "--key", old["worker_key"], ok=False).returncode, 1)
        self.run_cmd("whois", "--from", "w:a1.r2", "--key", new["worker_key"])
        self.assertEqual(self.run_cmd("whois", "--from", "w:a1.r2", "--key", "bad", ok=False).returncode, 1)

    # queues and assignments
    def test_assign_pops_the_queue_and_move_rebalances(self):
        self.add("a1", "--queue", "1,2", "3")
        self.add("a2")
        out = self.run_cmd("assign", "--agent", "a1", "--tasks", "1, 2", "--title", "t", "--branch", "b").stdout
        self.assertIn("a1-1", out)
        self.run_cmd("move", "--group", "3", "--to", "linus")
        a1, a2 = self.data()["team"]
        self.assertEqual(a1["queue"], [])
        self.assertEqual(a2["queue"], ["3"])
        self.assertEqual(a1["status"], "running")
        self.assertEqual(self.run_cmd("move", "--group", "1,2", "--to", "a2", ok=False).returncode, 1)

    def test_assignment_selectors(self):
        self.add("a1")
        self.run_cmd("assign", "--agent", "a1", "--tasks", "1,2", "--title", "t", "--branch", "b")
        self.run_cmd("set", "--assignment", "2", "pr=7")
        self.run_cmd("set", "--assignment", "pr:7", "verified_sha=abc", "verified_by=subagent:sonnet")
        self.run_cmd("assign", "--agent", "Ada", "--tasks", "2", "--title", "t", "--branch", "b2")
        # Task 2 is now carried by two live assignments: refuse rather than guess.
        self.assertEqual(self.run_cmd("set", "--assignment", "2", "status=merged", ok=False).returncode, 1)
        self.run_cmd("set", "--assignment", "a1-2", "status=pr-open")
        self.run_cmd("note", "--assignment", "last", "x")
        asg = self.data()["team"][0]["assignments"]
        self.assertEqual((asg[0]["pr"], asg[0]["verified_sha"]), (7, "abc"))
        self.assertEqual((asg[1]["status"], asg[1]["notes"].endswith("x")), ("pr-open", True))

    def test_a_review_names_who_read_the_diff(self):
        self.add("a1")
        self.run_cmd("assign", "--agent", "a1", "--tasks", "1", "--title", "t", "--branch", "b")
        own = self.data()["team"][0]["session_id"]
        for bad in ((), ("verified_by=manager",), ("verified_by=subagent:fork",), ("verified_by=same-diff",),
                    ("verified_by=null",), (f"verified_by=cloud:{own}",)):
            r = self.run_cmd("set", "--assignment", "a1-1", "verified_sha=abc", *bad, ok=False)
            self.assertEqual(r.returncode, 2, bad)
        self.assertIsNone(self.data()["team"][0]["assignments"][0]["verified_sha"])
        self.run_cmd("set", "--assignment", "a1-1", "verified_sha=abc", "verified_by=subagent:opus")
        self.run_cmd("set", "--assignment", "a1-1", "verified_sha=def", "verified_by=same-diff")
        self.run_cmd("set", "--assignment", "a1-1", "verified_sha=null")

    def test_pr_selector_prefers_the_live_assignment(self):
        self.add("a1")
        self.run_cmd("assign", "--agent", "a1", "--tasks", "1", "--title", "t", "--branch", "b")
        self.run_cmd("set", "--assignment", "a1-1", "pr=10", "status=failed")
        self.add("a1", "--replace")
        self.run_cmd("assign", "--agent", "a1", "--tasks", "1", "--title", "t", "--branch", "b")
        self.run_cmd("set", "--assignment", "a1-2", "pr=10")
        self.run_cmd("set", "--assignment", "pr:10", "verified_sha=def", "verified_by=cloud:session_9x")
        old, new = self.data()["team"]
        self.assertIsNone(old["assignments"][0]["verified_sha"])
        self.assertEqual(new["assignments"][0]["verified_sha"], "def")

    # guards
    def test_watch_command_lists_every_open_assignment(self):
        self.assertEqual(self.run_cmd("watch-command", ok=False).returncode, 1)
        self.add("a1")
        self.add("a2")
        for agent, tasks in (("a1", "1"), ("a2", "30, 31"), ("a1", "4")):
            self.run_cmd("assign", "--agent", agent, "--tasks", tasks, "--title", "t", "--branch", "b",
                         "--assigned-at", "2026-11-06T10:00:00Z")
        self.run_cmd("set", "--assignment", "a1-1", "status=merged")
        self.run_cmd("policy", "ci=required", "reviewer=some-bot")
        args = shlex.split(self.run_cmd("watch-command").stdout)
        self.assertTrue(os.access(args[0], os.X_OK), args[0])
        root = os.path.realpath(self.tmp.name)
        self.assertEqual([os.path.realpath(args[1]), args[2], os.path.realpath(args[3])],
                         [root, "--registry", os.path.realpath(self.file)])
        self.assertEqual(args[4:], ["--reviewer", "some-bot", "--rerequest",
                                    "Ada a1-2|task 4|2026-11-06T10:00:00Z",
                                    "Linus a2-1|task 30, 31|2026-11-06T10:00:00Z"])

    def test_watch_command_follows_the_run_rules(self):
        self.add("a1")
        self.run_cmd("assign", "--agent", "a1", "--tasks", "1", "--title", "t", "--branch", "b",
                     "--assigned-at", "2026-11-06T10:00:00Z")
        self.run_cmd("policy", "ci=ignored", "reviewer=manager")
        spec = "Ada a1-1|task 1|2026-11-06T10:00:00Z"

        def options(*extra):
            return shlex.split(self.run_cmd("watch-command", *extra).stdout)[4:]
        self.assertEqual(options(), ["--ci-ignored", spec])
        self.run_cmd("artifact", "--url", "https://claude.ai/artifacts/x", "--published-at", "2026-11-06T10:00:00Z")
        self.assertEqual(options("--fresh"), ["--ci-ignored", "--tick", "10", "--fresh", spec])
        self.assertEqual(options("--tick", "0"), ["--ci-ignored", spec])
        self.run_cmd("set", "--assignment", "a1-1", "status=pr-open")   # nobody works: no tick
        self.assertEqual(options("--branches"), ["--ci-ignored", "--branches", spec])
        data = self.data()
        del data["team"][0]["assignments"][0]["assigned_at"]
        with open(self.file, "w") as f:
            json.dump(data, f)
        r = self.run_cmd("watch-command", ok=False)
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertIn("a1-1", r.stderr)

    def test_stream_urls_are_refused(self):
        self.add("a1")
        r = self.run_cmd("agent", "--agent", "a1", "url=wss://x/realtime/v1/stream/abc", ok=False)
        self.assertEqual(r.returncode, 2)
        with open(self.file) as f:
            self.assertNotIn("wss://", f.read())

    def test_rung_must_be_on_the_ladder(self):
        r = self.run_cmd("add-agent", "--agent", "a1", "--path", "p", "--session-id", "s", "--url", "u",
                         "--started-at", "t", "--model", "sonnet", "--effort", "high", ok=False)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
