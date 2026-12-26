#!/usr/bin/env python3
"""Build the messages the manager sends to cloud sessions and reviewers from the plugin's own templates.

The text comes from the installed plugin every time (references/worker-brief.md, and the integrate skill's
references/independent-check.md, review.md and verification-checklist.md), so a run never keeps an old copy.
The spec parts come from build-brief.py, word for word. Python 3 standard library only.

Usage (F is .specs/<bundle>/factory-sessions.json; its folder is the bundle's local copy):
  build-message.py values --registry F [key=value ...] [--note "text"] [--remove-note N]
        what every message of this repository needs, kept in .specs/message-values.json and printed.
        keys: repo (owner/name), default_branch (both read from git when missing), setup, test, lint, full_check
        (the commands), full_check_minutes (what it takes in a cloud session). --note adds a line to the
        `## Repository` section of every agent brief (project folder, unreliable tests, ...); "null" clears a key
  build-message.py agent      --registry F --agent a1 --tasks 1,2 --title "summary" --out FILE [--replace]
                              [--worker-key K] [--direct-line SESSION_ID] [assignment options]
        the agent brief with its first assignment. --worker-key: the key for the factory board, needed only when
        the run has one. --replace: the brief of a replacement session
  build-message.py assignment --registry F --agent a1 --tasks 3,4 --title "summary" --out FILE [options]
        a later assignment. Options, also for `agent`:
        --part FILE         what only you know about these tasks, in Markdown. Text before its first `## ` goes
                            under the assignment's list (the purpose, limits, files another agent changes); its
                            sections (`## Stop and report`, `## Target`, `## Facts from the current code`, ...)
                            follow `## What already shipped`, in your order. A `## Target` needs your lines
                            `- Limits:`, `- You may change:` and `- Tries:`; the fixed lines are added
        --blocked-rule      after (a stuck task blocks the ones after it that depend on it), self (only itself),
                            or your own sentence; needed for a group of tasks
        --extra-commands    commands of a project the agent brief does not list
        --stacked P:BRANCH:SHA    built on the unmerged pull request P, its branch and head
        --hold "condition"  a release hold
        --id a1-3           default: the agent's next free number, so build before `registry.py assign`
        --branch NAME       default: factory/<bundle>/tasks-<N1>-<N2>
        `## What already shipped` comes from the registry's contract_notes, unless --part has that section
  build-message.py check      --registry F --pr N --tasks 1,2 --out FILE [--reused] [--extra-check "..." ...]
                              [--focus FILE] [--minutes M] [--combined-pr N | --combined-base] [--head SHA] [--base SHA]
        a checker's brief. --default-branch instead of --pr checks the default branch's head (a milestone gate).
        The time limit: twice the newest `last: <m> min` in .specs/check-sessions.md plus 10, else twice
        full_check_minutes plus 15, always 30 to 90; plus 20 (or --extra-minutes) with --extra-check
  build-message.py review     --registry F --pr N --tasks 1,2 --by subagent|cloud|local --out FILE [--focus FILE]
                              [--compare 41,43] [--again-from SHA --findings FILE] [--head SHA] [--base SHA]
        a reviewer's message
All but `values` also take build-brief.py's --requirements, --clarifications, --capabilities, --solution and
--no-solution. Every message is checked with message-ready.py before the script ends.
Exit codes: 0 written and ready, 1 something is missing (the reason on stderr), 2 usage error.
"""
import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILLS = os.path.normpath(os.path.join(HERE, "..", ".."))
BRIEF = os.path.join(SKILLS, "dispatch", "references", "worker-brief.md")
CHECK = os.path.join(SKILLS, "integrate", "references", "independent-check.md")
REVIEW = os.path.join(SKILLS, "integrate", "references", "review.md")
CHECKLIST = os.path.join(SKILLS, "integrate", "references", "verification-checklist.md")
VALUE_KEYS = ("repo", "default_branch", "setup", "test", "lint", "full_check", "full_check_minutes")
SHIPPED = "## What already shipped (use it, do not rebuild it)"
OWN_SECTIONS = ("## Tasks (in order)", "## Requirements these tasks", "## Decisions already made", "## Solution excerpts",
                "## Stacked on PR", "## Release hold", "## Constitution")

_spec = importlib.util.spec_from_file_location("factory_registry", os.path.join(HERE, "registry.py"))
registry = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(registry)


def die(msg, code=1):
    print(f"build-message: {msg}", file=sys.stderr)
    sys.exit(code)


def note(msg):
    print(f"build-message: {msg}", file=sys.stderr)


def read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        die(f"cannot read {path}: {e}")


def swap(text, old, new):
    """Replace a text the template must have. A template that lost it stops the build instead of going out wrong."""
    if old not in text:
        die(f"the template no longer has {old!r}; build-message.py and the reference file must change together")
    return text.replace(old, new)


def template(path, heading, until=None):
    """The ```markdown block after a heading. `until`: the next heading, for a block that holds fences itself."""
    text = read(path)
    at = text.find(f"\n{heading}\n") if heading else 0
    start = text.find("```markdown\n", at)
    if at < 0 or start < 0:
        die(f"no template under {heading!r} in {path}")
    start += len("```markdown\n")
    if until:
        end = text.rfind("\n```\n", start, text.index(f"\n{until}\n", start) + 1)
    else:
        end = text.find("\n```", start)
    return text[start:end + 1]


def variants(path):
    """{key: text} of the `[key] text` lines in the reference file's ```text block."""
    m = re.search(r"(?s)```text\n(.*?)\n```", read(path))
    return dict(re.findall(r"(?m)^\[([\w-]+)\] (.*)$", m.group(1))) if m else {}


def set_line(text, prefix, value):
    """Give the first line that starts with `prefix` its value (the report form further down repeats some names)."""
    pat = re.compile(r"(?m)^" + re.escape(prefix) + r"[^\n]*$")
    if not pat.search(text):
        die(f"the template has no line starting with {prefix!r}")
    return pat.sub(lambda m: f"{prefix} {value}", text, count=1)


def other_choice(text, prefix):
    """The wording after ", or: " in a template line such as `- CI: <used, or: ignored. ...>`."""
    m = re.search(r"(?m)^" + re.escape(prefix) + r" <.*?, or: (.*)>$", text)
    if not m:
        die(f"the template line {prefix!r} has no second wording")
    return m.group(1)


def cut_section(text, heading):
    pat = re.compile(r"(?ms)^" + re.escape(heading) + r"[^\n]*\n.*?(?=^## |\Z)")
    if not pat.search(text):
        die(f"the template has no section {heading!r}")
    return pat.sub("", text, count=1)


def git(root, *args):
    r = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


# --- repository values -------------------------------------------------------------------------------------------

def values_path(registry_file):
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(registry_file))), "message-values.json")


def load_values(registry_file):
    path = values_path(registry_file)
    vals = {}
    if os.path.exists(path):
        try:
            vals = json.loads(read(path))
        except ValueError as e:
            die(f"{path} is not JSON: {e}")
    root = registry.repo_root(registry_file)
    if not vals.get("repo"):
        m = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", git(root, "remote", "get-url", "origin"))
        vals["repo"] = m.group(1) if m else None
    if not vals.get("default_branch"):
        vals["default_branch"] = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").partition("/")[2] or None
    return vals


def need(vals, *keys):
    missing = [k for k in keys if not vals.get(k)]
    if missing:
        die(f"unknown: {', '.join(missing)}. Set it once: build-message.py values --registry <F> {missing[0]}=\"...\"")


def cmd_values(a):
    vals = load_values(a.registry)
    for k, v in registry.pairs(a.pairs):
        if k not in VALUE_KEYS:
            die(f"unknown key {k!r}; allowed: {', '.join(VALUE_KEYS)}", 2)
        if k == "full_check_minutes" and v != "null" and not v.isdigit():
            die("full_check_minutes must be whole minutes", 2)
        registry.guard(v)
        vals[k] = None if v == "null" else int(v) if k == "full_check_minutes" else v
    notes = vals.get("notes") or []
    if a.remove_note is not None:
        if not 1 <= a.remove_note <= len(notes):
            die(f"there is no note {a.remove_note}", 2)
        notes.pop(a.remove_note - 1)
    if a.note:
        registry.guard(a.note)
        notes.append(a.note)
    vals["notes"] = notes
    if a.pairs or a.note or a.remove_note is not None:
        with open(values_path(a.registry), "w", encoding="utf-8") as f:
            json.dump(vals, f, indent=2, ensure_ascii=False)
            f.write("\n")
    for k in VALUE_KEYS:
        print(f"{k}={vals.get(k) if vals.get(k) is not None else '(missing)'}")
    for i, n in enumerate(notes, 1):
        print(f"note {i}: {n}")
    return 0


# --- spec parts --------------------------------------------------------------------------------------------------

def spec_parts(a, *extra):
    """{heading: section text} of build-brief.py for the tasks, its messages passed on."""
    cmd = [sys.executable, os.path.join(HERE, "build-brief.py"), "--bundle-dir",
           os.path.dirname(os.path.abspath(a.registry)), "--tasks", a.tasks, *extra]
    for opt in ("requirements", "clarifications", "capabilities", "solution"):
        if getattr(a, opt) and not (opt == "solution" and "--no-solution" in extra):
            cmd += [f"--{opt}", getattr(a, opt)]
    if a.no_solution and "--no-solution" not in extra:
        cmd.append("--no-solution")
    r = subprocess.run(cmd, capture_output=True, text=True)
    sys.stderr.write(r.stderr)
    if r.returncode:
        sys.exit(r.returncode)
    return split_sections(r.stdout)[1]


def split_sections(text):
    """(text before the first `## `, [(heading, section text with its heading)]); fenced lines are no headings."""
    intro, out, fence = [], [], None
    for line in text.splitlines():
        mark = re.match(r"\s*(`{3,}|~{3,})", line)
        if mark and fence is None:
            fence = mark.group(1)
        elif mark and mark.group(1).startswith(fence) and line.strip() == mark.group(1):
            fence = None
        elif fence is None and line.startswith("## "):
            out.append((line.strip(), []))
        (out[-1][1] if out else intro).append(line)
    return "\n".join(intro).strip(), [(h, "\n".join(ls).strip()) for h, ls in out]


def demoted(section, keep_heading=True):
    """The section one heading level lower, so it fits under another `## ` heading."""
    out, fence = [], False
    for i, line in enumerate(section.splitlines()):
        if re.match(r"\s*(```|~~~)", line):
            fence = not fence
        if i == 0 and not keep_heading:
            continue
        out.append("#" + line if not fence and re.match(r"#{1,5} ", line) else line)
    return "\n".join(out).strip()


def criteria(a, *extra):
    """(criteria text, decisions text, constitution or "") for a check or a review."""
    parts = spec_parts(a, "--no-solution", *extra)
    pick = lambda start: [s for h, s in parts if h.startswith(start)]
    crit = [demoted(s) for s in pick("## Tasks") + pick("## Requirements")]
    dec = "\n\n".join(demoted(s, keep_heading=False) for s in pick("## Decisions")) or "none"
    return "\n\n".join(crit), dec, "\n\n".join(demoted(s) for s in pick("## Constitution"))


def checklist(for_agents):
    items = re.findall(r"(?m)^\d+\. \*\*.*$", read(CHECKLIST))
    if not items:
        die(f"no numbered items in {CHECKLIST}")
    return "\n".join(i for i in items if not (for_agents and "(verifier only" in i))


# --- assignments -------------------------------------------------------------------------------------------------

def tasks_of(a):
    return registry.norm_group(a.tasks).split(",")


def next_id(data, slot):
    return f"{slot}-{1 + sum(len(e.get('assignments') or []) for e in data['team'] if e.get('agent') == slot)}"


def target_section(section, ids):
    for want in ("- Limits:", "- You may change:", "- Tries:"):
        if want not in section:
            die(f"the `## Target` section of --part has no line `{want}`")
    block = template(BRIEF, "## Sections an assignment adds when they apply")
    fixed = re.search(r"(?ms)^## Target\n(.*?)(?=^## )", block).group(1).strip().splitlines()
    start = next((i for i, ln in enumerate(fixed) if ln.startswith("- Tries:")), None)
    if start is None:
        die("the template's `## Target` has no `- Tries:` line")
    add = [ln.replace("<N>", ", ".join(ids)) for ln in fixed[start + 1:] if ln[:24] not in section]
    return "\n".join([section] + add)


def assignment_text(a, data, vals, name, slot):
    ids = tasks_of(a)
    aid = a.id or next_id(data, slot)
    if not re.fullmatch(re.escape(slot) + r"-\d+", aid):
        die(f"--id must look like {slot}-3", 2)
    bundle = data.get("bundle") or os.path.basename(os.path.dirname(os.path.abspath(a.registry)))
    main, many = vals["default_branch"], len(ids) > 1
    listed = f"task {', '.join(ids)}: {a.title}"
    text = template(BRIEF, "## Assignment message")
    head, _, rest = text.partition("\n<!-- build-brief.py emits")
    if not rest:
        die("the assignment template lost its build-brief.py comment")
    ending = rest.strip().splitlines()[-1]
    rules = re.search(r"(?m)^- Blocked rule: .*$", head)
    wording = re.findall(r'"([^"]+)"', rules.group(0)) if rules else []
    if len(wording) != 2:
        die("the assignment template's blocked rule has no two wordings")
    if many and not a.blocked_rule:
        die("--blocked-rule is needed for a group: after, self, or your own sentence", 2)
    rule = {"after": wording[0], "self": wording[1]}.get(a.blocked_rule, a.blocked_rule)
    head = swap(head, "a<k>-<n>", aid)
    head = swap(head, "<name>", name)
    head = swap(head, "task <N1>, <N2>, …: <summary>", listed)
    branch = a.branch or f"factory/{bundle}/task{'s' if many else ''}-{'-'.join(ids)}"
    stacked = None
    if a.stacked:
        stacked = a.stacked.split(":")
        if len(stacked) != 3 or not stacked[0].isdigit() or not re.fullmatch(r"[0-9a-f]{7,40}", stacked[2]):
            die("--stacked takes <pull request>:<its branch>:<its head sha>", 2)
    head = set_line(head, "- Branch:", f"{branch} from " + (f"`{stacked[1]}` (`## Stacked on PR #{stacked[0]}` below)"
                                                           if stacked else f"a fresh origin/{main}"))
    if many:
        head = set_line(head, "- Blocked rule:", rule)
    else:
        head = re.sub(r"(?m)^- Blocked rule: .*\n", "", head)
        head = swap(head, "- One commit per task, in the order below.", "- One commit for the task.")
    head = set_line(head, "- Extra commands for this assignment:", a.extra_commands or "none")

    intro, own = split_sections(read(a.part)) if a.part else ("", [])
    for h, _ in own:
        if h.startswith(OWN_SECTIONS):
            die(f"--part has the section `{h}`, which this script writes itself")
    shipped = [s for h, s in own if h.startswith("## What already shipped")]
    if not shipped:
        notes = data.get("contract_notes") or {}
        shipped = [SHIPPED + "\n" + ("\n".join(f"- {k}: {v}" for k, v in notes.items()) or "Nothing from this run yet.")]
    body = [head.strip()] + ([intro] if intro else [])
    body += [s for _, s in spec_parts(a, "--no-constitution")] + shipped
    body += [target_section(s, ids) if h.startswith("## Target") else s for h, s in own if not h.startswith("## What already shipped")]
    block = template(BRIEF, "## Sections an assignment adds when they apply")
    if stacked:
        s = re.search(r"(?ms)^## Stacked on PR.*?(?=^## )", block).group(0).strip()
        for old, new in (("<p>", stacked[0]), ("<parent branch>", stacked[1]), ("<parent head sha>", stacked[2]),
                         ("<default branch>", main)):
            s = swap(s, old, new)
        body.append(s)
    if a.hold:
        s = re.search(r"(?ms)^## Release hold.*\Z", block).group(0).strip()
        s = re.sub(r'<the condition, for example [^>]*?(?:<[^>]*>[^<>]*)*>', lambda m: a.hold, s)
        body.append(swap(s, "<the condition>", a.hold))
    return "\n\n".join(body + [ending]) + "\n", aid


def cmd_assignment(a):
    data, vals = registry.load(a.registry), load_values(a.registry)
    need(vals, "default_branch")
    e = data["team"][registry.find_agent(data, a.agent)]
    text, aid = assignment_text(a, data, vals, e["name"], e["agent"])
    return finish(a, "assignment", text, f"{aid} for {e['name']}", 250)


def cmd_agent(a):
    data = registry.load(a.registry, create=True)
    vals, pol = load_values(a.registry), data.get("policy") or {}
    need(vals, "repo", "default_branch", "setup", "test", "lint", "full_check")
    for k in ("reviewer", "ci", "small_fixes"):
        if not pol.get(k):
            die(f"the run rule {k} is not set (registry.py policy {k}=...)")
    if not registry.AGENT_RE.match(a.agent):
        die("--agent must be a1, a2, ... (the team slot)", 2)
    live = [e for e in data["team"] if e.get("agent") == a.agent and e.get("status") != "replaced"]
    if bool(live) != a.replace:
        die(f"agent {a.agent} " + ("has a live session; pass --replace for its replacement" if live else "has no session to replace"), 2)
    name, suffix = registry.pick_name(data, a.agent), registry.worker_suffix(data, a.agent)
    bundle = data.get("bundle") or os.path.basename(os.path.dirname(os.path.abspath(a.registry)))
    t = template(BRIEF, "## Agent brief", until="## Assignment message")
    t = t[:t.index("\n## Assignment a<k>-1:")]
    t = re.sub(r"(?m)^<!--.*-->\n", "", t)
    manager, ignored = pol["reviewer"] == "manager", pol["ci"] == "ignored"
    # The run rules, in the template's own words.
    t = set_line(t, "- Reviewer:", other_choice(t, "- Reviewer:") if manager else pol["reviewer"])
    t = set_line(t, "- CI:", other_choice(t, "- CI:") if ignored else "used")
    t = set_line(t, "- Small fixes:", "allowed in the same pull request" if pol["small_fixes"] == "same-pr" else other_choice(t, "- Small fixes:"))
    t = re.sub(r"(?m)^- Setup \(every step[^\n]*$", "- Setup:", t)
    for prefix, key in (("- Setup:", "setup"), ("- Run tests with:", "test"), ("- Lint / typecheck with:", "lint"), ("- Full check:", "full_check")):
        minutes = vals.get("full_check_minutes") if key == "full_check" else None
        t = set_line(t, prefix, str(vals[key]) + (f" (about {minutes} minutes)" if minutes else ""))
    t = set_line(t, "- Direct line:", "\n".join([a.direct_line or "none"] + [f"- {n}" for n in vals.get("notes") or []]))
    if manager:
        t, n1 = re.subn(r"(?m)^8\. Request the review at once.*\n", "", t)
        t, n2 = re.subn(r"(?m)^After the pull request exists, watch it until it is approved\..*\n", "", t)
    else:
        t, n1 = re.subn(r"(?m)^Without a reviewer, a round is .*\n", "", t)
        t, n2 = swap(t, "<reviewer>", pol["reviewer"]), 1
    if not (n1 and n2):
        die("the agent brief template lost a line about the reviewer; build-message.py and worker-brief.md must change together")
    if manager and ignored:
        t = cut_section(t, "## Turn on Auto-fix")
    # The constitution, for a greenfield bundle.
    const = [s for h, s in spec_parts(argparse.Namespace(**{**vars(a), "no_solution": True})) if h.startswith("## Constitution")]
    t = cut_section(t, "## Constitution (binding)").replace("## Test rules", (const[0] + "\n\n" if const else "") + "## Test rules", 1)
    board = data.get("artifact") if pol.get("run_mode") != "light" else None
    if board and a.worker_key:
        for old, new in (("<board url>", board["url"]), ("<worker id>", f"w:{suffix}"), ("<worker key>", a.worker_key), ("<run key>", board["run_key"])):
            t = swap(t, old, new)
    elif board:
        die("this run has a factory board: pass --worker-key (registry.py new-key)", 2)
    else:
        t = cut_section(t, "## Factory board")
    t = re.sub(r"(?m)^<the numbered items of the verification checklist.*$", lambda m: checklist(True), t)
    for old, new in (("<name> (a<k>)", f"{name} ({suffix})"), ("<name>", name), ("a<k>", a.agent), ("<bundle>", bundle),
                     ("<owner/repo>", vals["repo"]), ("<main>", vals["default_branch"]), ("<default branch>", vals["default_branch"])):
        t = swap(t, old, new)
    t = t.replace("<owner>/<repo>", vals["repo"])
    first, aid = assignment_text(a, data, vals, name, a.agent)
    # In the brief the assignment has no first line and no "This is your next assignment" paragraph.
    listing = first[first.index("\n- Branch: ") + 1:]
    text = f"{t.rstrip()}\n\n## Assignment {aid}: {a.title}\n\n{listing}"
    return finish(a, "agent", text, f"brief of {name} ({suffix}) with {aid}", 400)


# --- checks and reviews ------------------------------------------------------------------------------------------

def pull_request(a, vals, root):
    """Head and base of the pull request, from the options or from GitHub."""
    if a.head and a.base:
        return a.head, a.base
    r = subprocess.run(["gh", "pr", "view", str(a.pr), "--repo", vals["repo"], "--json", "headRefOid,baseRefOid,state"],
                       capture_output=True, text=True, cwd=root)
    if r.returncode:
        die(f"cannot read pull request {a.pr} from GitHub; pass --head and --base: {r.stderr.strip()[-200:]}")
    d = json.loads(r.stdout)
    if d["state"] != "OPEN":
        note(f"warning: pull request #{a.pr} is {d['state']}")
    return a.head or d["headRefOid"], a.base or d["baseRefOid"]


def full_sha(sha, what):
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        die(f"{what} must be a full 40-character sha, got {sha!r}", 2)
    return sha


def branch_head(root, vals):
    out = git(root, "ls-remote", "origin", f"refs/heads/{vals['default_branch']}").split()
    return out[0] if out else die("cannot read the default branch from origin; pass --head")


def time_limit(a, vals):
    extra = (a.extra_minutes if a.extra_minutes is not None else 20) if a.extra_check else 0
    if a.minutes:
        return a.minutes, "given"
    path = os.path.join(os.path.dirname(values_path(a.registry)), "check-sessions.md")
    last = re.findall(r"(?m)^- .*\blast: (\d+) min", read(path)) if os.path.exists(path) else []
    if last:
        base, why = 2 * int(last[-1]) + 10, f"the last check took {last[-1]}"
    elif vals.get("full_check_minutes"):
        base, why = 2 * vals["full_check_minutes"] + 15, f"the full check takes {vals['full_check_minutes']}"
    else:
        die("no `last: <m> min` in .specs/check-sessions.md and no full_check_minutes value: set one, or pass --minutes")
    return min(90, max(30, base)) + extra, why + (f", {extra} for the extra check" if extra else "")


def cmd_check(a):
    vals, root = load_values(a.registry), registry.repo_root(a.registry)
    need(vals, "repo", "default_branch", "setup", "full_check")
    if bool(a.pr) == a.default_branch:
        die("pass --pr, or --default-branch", 2)
    if a.pr and not a.tasks:
        die("--tasks is needed with --pr", 2)
    if a.default_branch and (a.combined_pr or a.combined_base):
        die("--combined-pr and --combined-base are for a pull request", 2)
    var, t = variants(CHECK), template(CHECK, None)
    say = lambda key: var.get(key) or die(f"no [{key}] text in {CHECK}")
    if a.default_branch:
        head, base = full_sha(a.head or branch_head(root, vals), "--head"), None
        t = t.replace(t.splitlines()[0], say("branch-first"), 1)
        for n, key in ((1, "branch-fetch"), (4, "branch-read"), (6, "branch-report")):
            t, hit = re.subn(rf"(?m)^{n}\. .*$", lambda m: f"{n}. {say(key)}", t, count=1)
            hit or die(f"the check template has no step {n}")
    else:
        head, base = pull_request(a, vals, root)
        full_sha(head, "--head"), full_sha(base, "--base")
        t = swap(swap(t, "<n>", str(a.pr)), "<base sha>", base)
    if a.combined_pr or a.combined_base:
        if a.combined_pr:
            other = a.other_head or pull_request(argparse.Namespace(pr=a.combined_pr, head=None, base=None), vals, root)[0]
            more = swap(say("combined-pr"), "<first>", str(a.combined_pr))
        else:
            other, more = a.other_head or branch_head(root, vals), say("combined-base")
        more = swap(more, "<other sha>", full_sha(other, "--other-head"))
        t = re.sub(r"(?m)^1\. .*$", lambda m: f"{m.group(0)} {more}", t, count=1)
    minutes, why = time_limit(a, vals)
    crit, dec = criteria(a, "--no-constitution")[:2] if a.tasks else (
        "- The project's full check exits 0 on this commit.", "none")
    for old, new in (("<owner/repo>", vals["repo"]), ("<full head sha>", head), ("<minutes>", str(minutes)),
                     ("<setup commands, in order>", vals["setup"]), ("exactly this one command: <command>", f"exactly this one command: {vals['full_check']}"),
                     ("- Full check: <command>", f"- Full check: {vals['full_check']}"),
                     ("<none, or the one or two exact checks>", "; ".join(a.extra_check or []) or "none"),
                     ("<where to look with care and what is already known, or none>", read(a.focus).strip() if a.focus else "none"),
                     ("<the tasks' acceptance criteria and cited requirement criteria, verbatim>", crit)):
        t = swap(t, old, new)
    t = t.replace("<default branch>", vals["default_branch"])
    t = re.sub(r"(?m)^<each Clarification that binds.*$", lambda m: dec, t)
    if a.reused:
        t = f"{say('reused')}\n\n{t}"
    code = finish(a, "check", t, f"check of {'#' + str(a.pr) if a.pr else vals['default_branch']} at {head[:8]}", None)
    print(f"head={head}\ntime limit {minutes} minutes ({why}); wait with --max-minutes {minutes + 10}")
    return code


def cmd_review(a):
    vals, root = load_values(a.registry), registry.repo_root(a.registry)
    need(vals, "repo", "default_branch")
    if bool(a.again_from) != bool(a.findings):
        die("--again-from and --findings go together", 2)
    var, t = variants(REVIEW), template(REVIEW, "## Template")
    say = lambda key: var.get(key) or die(f"no [{key}] text in {REVIEW}")
    head, base = pull_request(a, vals, root)
    full_sha(head, "--head"), full_sha(base, "--base")
    crit, dec, const = criteria(a)
    focus = [read(a.focus).strip()] if a.focus else []
    if a.findings:
        focus.append("Findings of the earlier review:\n" + read(a.findings).strip())
    for old, new in (
            ("<where and how to read the code>", say("read-cloud" if a.by == "cloud" else "read-local").replace("<clone>", root)),
            ("<what this review covers>", say("covers-again").replace("<verified sha>", full_sha(a.again_from, "--again-from")) if a.again_from else say("covers-all")),
            ("<where the report goes>", say("report-subagent" if a.by == "subagent" else "report-comment")),
            ("<n>", str(a.pr)), ("<owner/repo>", vals["repo"]), ("<base sha>", base), ("<full head sha>", head),
            ("<open pull requests to compare>", ", ".join(f"#{n.strip().lstrip('#')}" for n in a.compare.split(",")) if a.compare else "none"),
            ("<what makes this change risky and what is already known, or none>", "\n\n".join(focus) or "none"),
            ("<the numbered items of the verification checklist, verbatim>", checklist(False)),
            ("<the tasks' acceptance criteria and cited requirement criteria, verbatim>", crit),
            ("<each Clarification that binds these tasks, verbatim>", dec + (f"\n\n{const}" if const else ""))):
        t = swap(t, old, new)
    code = finish(a, "review", t, f"review of #{a.pr} at {head[:8]}", None)
    print(f"head={head}")
    return code


def finish(a, kind, text, what, most):
    registry.guard(text)
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    lines = len(text.splitlines())
    if most and lines > most:
        note(f"warning: {lines} lines, more than about {most}: shorten --part, or name only the needed --solution sections")
    code = subprocess.run([sys.executable, os.path.join(HERE, "message-ready.py"), a.out, "--kind", kind]).returncode
    print(f"{'wrote' if not code else 'NOT READY, do not send:'} {a.out} ({what})")
    return code


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    reg = argparse.ArgumentParser(add_help=False)
    reg.add_argument("--registry", required=True)
    spec = argparse.ArgumentParser(add_help=False)
    for opt in ("requirements", "clarifications", "capabilities", "solution"):
        spec.add_argument(f"--{opt}")
    spec.add_argument("--no-solution", action="store_true")
    spec.add_argument("--out", required=True)
    asg = argparse.ArgumentParser(add_help=False)
    for opt in ("agent", "tasks", "title"):
        asg.add_argument(f"--{opt}", required=True)
    for opt in ("part", "blocked-rule", "extra-commands", "stacked", "hold", "id", "branch"):
        asg.add_argument(f"--{opt}")
    pr = argparse.ArgumentParser(add_help=False)
    for opt in ("head", "base", "focus"):
        pr.add_argument(f"--{opt}")

    s = sub.add_parser("values", parents=[reg])
    s.add_argument("pairs", nargs="*")
    s.add_argument("--note")
    s.add_argument("--remove-note", type=int)
    s.set_defaults(fn=cmd_values)
    s = sub.add_parser("agent", parents=[reg, spec, asg])
    s.add_argument("--replace", action="store_true")
    s.add_argument("--worker-key")
    s.add_argument("--direct-line")
    s.set_defaults(fn=cmd_agent)
    s = sub.add_parser("assignment", parents=[reg, spec, asg])
    s.set_defaults(fn=cmd_assignment)
    s = sub.add_parser("check", parents=[reg, spec, pr])
    s.add_argument("--pr", type=int)
    s.add_argument("--default-branch", action="store_true")
    s.add_argument("--tasks")
    s.add_argument("--reused", action="store_true")
    s.add_argument("--extra-check", action="append")
    s.add_argument("--extra-minutes", type=int)
    s.add_argument("--minutes", type=int)
    g = s.add_mutually_exclusive_group()
    g.add_argument("--combined-pr", type=int)
    g.add_argument("--combined-base", action="store_true")
    s.add_argument("--other-head", help="the commit to merge in (default: read from GitHub)")
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("review", parents=[reg, spec, pr])
    s.add_argument("--pr", type=int, required=True)
    s.add_argument("--tasks", required=True)
    s.add_argument("--by", required=True, choices=("subagent", "cloud", "local"))
    s.add_argument("--compare")
    s.add_argument("--again-from")
    s.add_argument("--findings")
    s.set_defaults(fn=cmd_review)
    a = p.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
