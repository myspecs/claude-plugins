"""Tests for plugins/myspec-factory/skills/setup/scripts/cloud-env.py, through its command line.

Run from the repository root: python3 -m unittest discover -s tests/myspec-factory -v
Python 3 standard library only.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "plugins", "myspec-factory", "skills", "setup", "scripts", "cloud-env.py")


class CloudEnvTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clone = os.path.join(self.tmp.name, "clone")
        self.home = os.path.join(self.tmp.name, "home")
        subprocess.run(["git", "init", "-q", self.clone], check=True)
        with open(os.path.join(self.clone, ".gitignore"), "w") as f:
            f.write(".claude/settings.local.json\n.specs/\n")
        self.choice = os.path.join(self.clone, ".specs", "factory-policy.json")
        self.local = os.path.join(self.clone, ".claude", "settings.local.json")

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def run_cmd(self, *args):
        r = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True,
                           env=dict(os.environ, CLAUDE_CONFIG_DIR=self.home,
                                    XDG_CONFIG_HOME=self.home, GIT_CONFIG_GLOBAL=os.devnull))  # a global gitignore may cover the file
        self.assertNotIn("SECRET", r.stdout + r.stderr)
        return r

    def test_set_keeps_other_settings_and_never_prints_them(self):
        before = {"env": {"T": "SECRET"}, "remote": {"x": 1}, "outputStyle": "é"}
        self.put(self.local, json.dumps(before))
        os.chmod(self.local, 0o600)
        self.assertEqual(self.run_cmd("set", self.clone, "env_01A").returncode, 0)
        with open(self.local) as f:
            after = json.load(f)
        self.assertEqual(after.pop("remote"), {"x": 1, "defaultEnvironmentId": "env_01A"})
        self.assertEqual(after, {"env": before["env"], "outputStyle": "é"})
        self.assertEqual(os.stat(self.local).st_mode & 0o777, 0o600)

    def test_show_order_and_ignored_self_hosted_id(self):
        self.assertEqual(self.run_cmd("show", self.clone).stdout, "effective none\n")
        self.put(os.path.join(self.home, "settings.json"), '{"remote": {"defaultEnvironmentId": "env_user"}}')
        self.put(self.local, '{"remote": {"defaultEnvironmentId": "ccpool_x1"}}')
        self.assertTrue(self.run_cmd("show", self.clone).stdout.endswith("effective env_user (user)\n"))
        self.run_cmd("set", self.clone, "env_local")
        self.assertTrue(self.run_cmd("show", self.clone).stdout.endswith("effective env_local (local)\n"))

    def test_unrecognised_id_hides_lower_layers(self):
        self.put(os.path.join(self.home, "settings.json"), '{"remote": {"defaultEnvironmentId": "env_user"}}')
        self.put(self.local, '{"remote": {"defaultEnvironmentId": "env_SECRET-b"}}')
        self.assertEqual(self.run_cmd("show", self.clone).stdout, "local: unrecognised id\nuser env_user\n"
                         "effective unknown (local: unrecognised id)\n")

    def test_keeping_the_default_is_remembered(self):
        self.put(self.choice, '{"ci": "ignored"}')
        self.assertEqual(self.run_cmd("set", self.clone, "default").returncode, 0)
        self.assertEqual(self.run_cmd("show", self.clone).stdout, "effective none\nchoice default\n")
        self.assertFalse(os.path.exists(self.local))
        with open(self.choice) as f:
            self.assertEqual(json.load(f), {"ci": "ignored", "cloud_env": "default"})
        self.run_cmd("set", self.clone, "env_a")
        self.assertEqual(self.run_cmd("show", self.clone).stdout, "local env_a\neffective env_a (local)\n")
        with open(self.choice) as f:
            self.assertEqual(json.load(f), {"ci": "ignored"})
        self.assertEqual(self.run_cmd("set", self.clone, "default").returncode, 1)  # a saved id would still win

    def test_default_is_refused_while_a_settings_file_names_an_environment(self):
        project, user = os.path.join(self.clone, ".claude", "settings.json"), os.path.join(self.home, "settings.json")
        for path, layer in ((project, "project"), (user, "user")):
            self.put(path, '{"remote": {"defaultEnvironmentId": "env_x"}}')
            r = self.run_cmd("set", self.clone, "default")
            self.assertEqual(r.returncode, 1)
            self.assertIn(f"the {layer} settings", r.stderr)
            self.assertFalse(os.path.exists(self.choice))
            os.unlink(path)
        self.put(project, '{"remote": {"defaultEnvironmentId": "ccpool_x"}}')  # Claude Code ignores this one
        self.assertEqual(self.run_cmd("set", self.clone, "default").returncode, 0)
        self.assertIn("choice default\n", self.run_cmd("show", self.clone).stdout)
        self.put(user, '{"remote": {"defaultEnvironmentId": "env_x"}}')  # named later: the choice no longer holds
        self.assertTrue(self.run_cmd("show", self.clone).stdout.endswith("effective env_x (user)\n"))

    def test_default_needs_an_ignored_file(self):
        self.put(os.path.join(self.clone, ".gitignore"), "")
        self.assertEqual(self.run_cmd("set", self.clone, "default").returncode, 1)
        self.assertFalse(os.path.exists(self.choice))

    def test_refusals_write_nothing(self):
        self.assertEqual(self.run_cmd("set", self.clone, "ccpool_x1").returncode, 1)
        self.assertEqual(self.run_cmd("set", self.clone, "prod").returncode, 2)
        self.assertFalse(os.path.exists(self.local))
        self.put(self.local, '{"env": {"T": "SECRET"')
        self.assertEqual(self.run_cmd("set", self.clone, "env_a").returncode, 1)
        with open(self.local) as f:
            self.assertEqual(f.read(), '{"env": {"T": "SECRET"')
        self.put(os.path.join(self.clone, ".gitignore"), "")
        self.put(self.local, "{}")
        self.assertEqual(self.run_cmd("set", self.clone, "env_a").returncode, 1)


if __name__ == "__main__":
    unittest.main()
