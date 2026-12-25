#!/usr/bin/env python3
"""Show or save the cloud environment that `claude --cloud` uses for one clone (the setup skill, section 3).

Usage: cloud-env.py show <clone>
       cloud-env.py set <clone> <env_...>
       cloud-env.py set <clone> default

Works on one settings key, remote.defaultEnvironmentId, and never prints anything else: settings files hold secrets.
`show` prints one line per settings file that has the key, then the one that counts:
  local|project|user <id>
  effective <id> (<layer>)   |   effective none   |   effective unknown (<layer>: unrecognised id)
  choice default             only when the user chose to keep the account's default environment for this clone,
                             and no settings file names another one (then that one counts, and the choice is moot)
An id that is not env_... or ccpool_... is reported without its value; what Claude Code does with it is not documented.
Local (.claude/settings.local.json) wins over project (.claude/settings.json), then user (~/.claude/settings.json).
An organisation's managed settings win over all of them and are not read here. A self-hosted ccpool_ id in local or
project settings is ignored by Claude Code, so it is shown as ignored.
`set` writes the key into <clone>/.claude/settings.local.json and keeps every other setting. It refuses a ccpool_ id
(pass --environment when starting an agent instead), a file that is not valid JSON, and a file git does not ignore.
`set <clone> default` changes no settings file: it records the answer as "cloud_env": "default" in
<clone>/.specs/factory-policy.json, so nobody asks again. Saving an environment id later removes it. It is refused
while any of the three settings files names an environment, because agents would start in that one.
Exit codes: 0 done, 1 refused or unreadable, 2 usage error.
"""
import json
import os
import re
import subprocess
import sys
import tempfile


UNKNOWN = "unrecognised id"  # shown instead of the value


def die(msg, code=1):
    print(f"cloud-env: {msg}", file=sys.stderr)
    sys.exit(code)


def read(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        die(f"{path} is not readable JSON; fix it by hand first")  # never echo the content or the parser's excerpt
    if not isinstance(data, dict):
        die(f"{path} is not a JSON object")
    return data


def env_id(data):
    remote = data.get("remote")
    v = remote.get("defaultEnvironmentId") if isinstance(remote, dict) else None
    if v is None:
        return None
    return v if isinstance(v, str) and re.fullmatch(r"(env|ccpool)_\w+", v) else UNKNOWN


def layers(clone):
    """The settings files that name an environment, the winning one first: (layer, id, ignored)."""
    home = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
    for layer, path in (("local", os.path.join(clone, ".claude", "settings.local.json")),
                        ("project", os.path.join(clone, ".claude", "settings.json")),
                        ("user", os.path.join(home, "settings.json"))):
        v = env_id(read(path))
        if v:
            yield layer, v, v.startswith("ccpool_") and layer != "user"


def show(clone):
    effective = None
    for layer, v, ignored in layers(clone):
        if v == UNKNOWN:
            print(f"{layer}: {UNKNOWN}")
            effective = effective or f"unknown ({layer}: {UNKNOWN})"
            continue
        print(f"{layer} {v}" + (" (ignored: self-hosted ids do not work in this file)" if ignored else ""))
        if not ignored and effective is None:
            effective = f"{v} ({layer})"
    print(f"effective {effective or 'none'}")
    if effective is None and read(choice_path(clone)).get("cloud_env") == "default":
        print("choice default")


def choice_path(clone):
    return os.path.join(clone, ".specs", "factory-policy.json")  # shared with registry.py, which keeps unknown keys


def ignored_by_git(clone, path):
    return subprocess.run(["git", "-C", clone, "check-ignore", "-q", path]).returncode == 0


def save_choice(clone, keep_default):
    path = choice_path(clone)
    data = read(path)
    if keep_default:
        if not ignored_by_git(clone, path):
            die(f"git does not ignore {path}; add .specs/ to .gitignore first")
        named = next((layer for layer, _, ignored in layers(clone) if not ignored), None)
        if named:
            die(f"the {named} settings name an environment, and agents would start in that one (see `show`); save "
                "the id to use with `set <clone> <env_...>`, or the user removes remote.defaultEnvironmentId there")
        data["cloud_env"] = "default"
    elif data.pop("cloud_env", None) is None:
        return
    write(path, data)
    if keep_default:
        print(f"saved the choice to keep the default environment in {path}")


def save(clone, value):
    if value == "default":
        return save_choice(clone, True)
    if value.startswith("ccpool_"):
        die("a self-hosted environment is ignored in this file; start agents with --environment " + value)
    if not re.fullmatch(r"env_\w+", value):
        die(f"not an environment id: {value!r} (expected env_... or default)", 2)
    path = os.path.join(clone, ".claude", "settings.local.json")
    if not ignored_by_git(clone, path):
        die(f"git does not ignore {path}; add .claude/settings.local.json to .gitignore first")
    data = read(path)
    if "remote" in data and not isinstance(data["remote"], dict):
        die(f"`remote` in {path} is not an object; fix it by hand first")
    data.setdefault("remote", {})["defaultEnvironmentId"] = value
    write(path, data)
    print(f"saved {value} in {path}")
    save_choice(clone, False)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    target = os.path.realpath(path)  # keep a symlinked settings file a symlink
    fd, tmp = tempfile.mkstemp(prefix=".settings.", suffix=".tmp", dir=os.path.dirname(target))  # mode 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        if os.path.exists(target):
            os.chmod(tmp, os.stat(target).st_mode & 0o7777)
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def main():
    a = sys.argv[1:]
    if not ((len(a) == 2 and a[0] == "show") or (len(a) == 3 and a[0] == "set")):
        print(__doc__, file=sys.stderr)
        return 2
    clone = os.path.abspath(a[1])
    if not os.path.isdir(os.path.join(clone, ".git")) and not os.path.isfile(os.path.join(clone, ".git")):
        die(f"{clone} is not the root of a git clone", 2)
    show(clone) if a[0] == "show" else save(clone, a[2])
    return 0


if __name__ == "__main__":
    sys.exit(main())
