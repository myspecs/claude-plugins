#!/usr/bin/env python3
"""Ready-to-merge gate for one factory pull request (the integrate skill, section 3). Read-only.

Usage: gate.py <repo-clone-dir> <pr-number> --reviewer <login|manager> [--verified-sha <sha>]
               [--ci required|ignored] [--check-sha <sha>] [--own-check "<reason>"] [--paths <path> ...]
  --reviewer      the login whose approval gates the merge (the registry's policy.reviewer), or the word
                  `manager` when the project has no reviewer and the review you ordered is the review
  --ci            the registry's policy.ci. `ignored`: GitHub's checks are not read; --check-sha replaces them
  --check-sha     with --ci ignored: the head the project's full check last passed on (the assignment's
                  check_sha in the registry)
  --own-check     with --ci ignored: why the agent's own full check, still running or not clean, does not stop
                  this merge (integrate §2c: a separate check passed on these files). It needs --check-sha
  --verified-sha  the head the last review you ordered covered (the assignment's verified_sha in the registry)
  --paths         extra paths that count as this pull request's area for item 7, such as the shared
                  packages its projects build against (the projects it touches are found from its diff)

Runs every item of the gate from fresh GitHub state and prints one line per item:
  1 approval   the reviewer's latest review is APPROVED on the current head. With --reviewer manager:
               nobody's latest review asks for changes (item 5 is the review)
  2 checks     every check on the head passed (SUCCESS, SKIPPED or NEUTRAL), none pending, and every
               required check of the base branch reported at all; a required check that never reported
               is usually skipped by a workflow `paths` filter. In a native GitHub stack the required
               checks of the stack's trunk count too, since the stack merges into it.
               With --ci ignored: --check-sha is the head, or only documentation changed after it
  3 threads    no unresolved review thread
  4 merge      the pull request is open, mergeStateStatus is CLEAN (with --ci ignored also UNSTABLE, which
               only means a non-required check is red), auto-merge is off; warns when the branch
               it merges into has no protection (no classic protection and no ruleset), or when your
               account can bypass its protection (then GitHub will not stop a merge that fails it)
  5 verified   --verified-sha is the head, or only documentation changed after it. Documentation is
               Markdown-like files (.md, .mdx, .rst, .adoc), docs/ and LICENSE/CHANGELOG/README, except
               under src/, data/, prompts/, skills/, templates/, agents/, commands/ or output-styles/,
               where Markdown is shipped content (skill catalogs, prompts, plugin skills). .txt never is
  6 report     not a draft; no BLOCKED: or HOLD: first line; no BLOCKED: or "- Open question:" line in the
               newest Factory report (warns on report lines that say "pending"). With --ci ignored also the
               report's "- Test run:" line: running, or a first exit code that is not 0, fails unless
               --own-check gives the reason; a later one that is not 0, or none at all, is a warning
  7 base       the base gained nothing in this pull request's areas since its merge base (documentation
               on either side is ignored; an area is projects/<x>, packages/<x> and the like, else the
               top-level directory or file), and its
               migrations still sort last and leave applied ones untouched (migration-check.py). In a
               native stack the trunk is checked too, and migrations are checked against the trunk
Not checked here, still the manager's: open board questions, deviations the owner has not decided,
a release hold recorded only in the registry (hold_until), and anything the checks cannot see.

Lines:
  gate PR #<n> head <sha8> base <branch>@<sha8> [stack #<s> trunk <branch>@<sha8>]
  PASS|FAIL|WARN <item> <name>: <detail>
  gate: pass | gate: FAIL (items <list>)
  github-unreachable (<what failed>)    -- the state is UNKNOWN; exit 3
Exit codes: 0 every item passed, 1 an item failed, 2 usage or local git error, 3 GitHub unreachable.
Never checks out or switches branches: it only fetches into FETCH_HEAD, origin/<base> and origin/<trunk>.
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PASS_STATES = {"SUCCESS", "SKIPPED", "NEUTRAL"}
PENDING_STATES = {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}
# Top-level directories that hold one project per subdirectory: the area is two segments deep.
CONTAINERS = {"projects", "packages", "apps", "services", "libs", "modules", "plugins", "crates"}
# Documentation: Markdown and similar files, a docs/ directory, LICENSE/CHANGELOG/README. Not `.txt`
# (requirements.txt, CMakeLists.txt). Markdown under a runtime directory is product, not documentation:
# an agent's skill catalog, prompts, templates, or a plugin's SKILL.md and references.
DOC_RE = re.compile(r"\.(md|mdx|rst|adoc)$|(^|/)docs?/|(^|/)(LICENSE|CHANGELOG|README)[^/]*$", re.I)
RUNTIME_RE = re.compile(r"(^|/)(src|data|prompts|skills|templates|agents|commands|output-styles)/", re.I)


def is_doc(path):
    return bool(DOC_RE.search(path)) and not RUNTIME_RE.search(path)
TEST_RE = re.compile(r"(^|/)(tests?|__tests__|spec|e2e|testdata|fixtures?)/|_test\.go$|\.(test|spec)\.[cm]?[jt]sx?$"
                     r"|(^|/)test_[^/]*\.py$|_test\.py$", re.I)


class Unreachable(Exception):
    pass


def sh(cmd, cwd, what=None, ok_404=False):
    """Run a command. gh/network failures raise Unreachable; ok_404 returns None on a 404."""
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode == 0:
        return r.stdout
    if ok_404 and re.search(r"HTTP 404|Not Found|not protected", r.stderr):
        return None
    if re.search(r"Could not resolve to a PullRequest|no pull requests? found", r.stderr, re.I):
        print(f"gate: {r.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    raise Unreachable(what or " ".join(cmd[:3]))


def git(clone, *args):
    r = subprocess.run(["git", "-C", clone, *args], capture_output=True, text=True)
    if r.returncode != 0:
        print(f"gate: git {' '.join(args)} failed: {r.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return r.stdout


def has_commit(clone, sha):
    return subprocess.run(["git", "-C", clone, "cat-file", "-e", f"{sha}^{{commit}}"],
                          capture_output=True).returncode == 0


def area_of(path):
    parts = path.split("/")
    if len(parts) > 2 and parts[0] in CONTAINERS:
        return "/".join(parts[:2])
    return parts[0]


def coverage(clone, sha, head, redo):
    """Whether evidence recorded at `sha` still covers `head`: (True or False, one-line reason)."""
    if head.startswith(sha) or sha.startswith(head):
        return True, f"is the head {head[:8]}"
    if not has_commit(clone, sha) and len(sha) == 40:
        sh(["git", "fetch", "-q", "origin", sha], clone, "git fetch recorded sha")
    if not has_commit(clone, sha):
        return False, f"{sha} is not known here; pass the full sha"
    if subprocess.run(["git", "-C", clone, "merge-base", "--is-ancestor", sha, head]).returncode != 0:
        return False, f"{sha[:8]} is not an ancestor of the head (history was rewritten): {redo}, the whole diff"
    files = [f for f in git(clone, "diff", "--name-only", sha, head).splitlines() if f]
    tests = [f for f in files if TEST_RE.search(f) and not is_doc(f)]
    prod = [f for f in files if not is_doc(f) and f not in tests]
    for kind, changed in (("production files", prod), ("tests", tests)):
        if changed:
            return False, (f"{kind} changed after {sha[:8]}: {', '.join(changed[:5])}"
                           + (" …" if len(changed) > 5 else "") + f"; {redo}")
    return True, f"covers the head: only documentation changed after {sha[:8]} ({len(files)} file(s))"


def check_state(c):
    if c.get("__typename") == "StatusContext" or "context" in c:
        return (c.get("state") or "PENDING").upper()
    if (c.get("status") or "COMPLETED").upper() != "COMPLETED":
        return "PENDING"
    return (c.get("conclusion") or "PENDING").upper()


def main():
    p = argparse.ArgumentParser(description="Ready-to-merge gate for one pull request (read-only).",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("clone")
    p.add_argument("pr", type=int)
    p.add_argument("--reviewer", required=True)
    p.add_argument("--verified-sha")
    p.add_argument("--ci", choices=("required", "ignored"), default="required")
    p.add_argument("--check-sha")
    p.add_argument("--own-check", metavar="REASON")
    p.add_argument("--paths", nargs="*", default=[])
    a = p.parse_args()
    clone = os.path.abspath(a.clone)
    if not os.path.isdir(clone):
        print(f"gate: no such directory {clone}", file=sys.stderr)
        return 2

    if a.check_sha and a.ci != "ignored":
        print("gate: --check-sha goes with --ci ignored; with CI in use its checks are the proof", file=sys.stderr)
        return 2
    if a.own_check is not None and not (a.ci == "ignored" and a.check_sha and a.own_check.strip()):
        print("gate: --own-check takes a reason, and goes with --ci ignored and the --check-sha of a separate check",
              file=sys.stderr)
        return 2
    by_manager, ci_ignored = a.reviewer.lower() == "manager", a.ci == "ignored"
    # What a new head needs before the gate can pass again, for the messages below.
    again = " and ".join((["run the full check"] if ci_ignored else ["wait for CI"])
                         + (["verify"] if by_manager else ["get a fresh approval"])) + " on the new head"
    results = []  # (verdict, item, name, detail)

    def say(verdict, item, name, detail):
        results.append((verdict, item))
        print(f"{verdict} {item} {name}: {detail}")

    try:
        repo, default, perm = sh(["gh", "repo", "view", "--json", "nameWithOwner,defaultBranchRef,viewerPermission",
                                  "--jq", "[.nameWithOwner, .defaultBranchRef.name, .viewerPermission] | @tsv"],
                                 clone, "gh repo view").strip().split("\t")
        pr = json.loads(sh(["gh", "pr", "view", str(a.pr), "--json",
                            "number,title,state,isDraft,headRefOid,headRefName,baseRefName,mergeStateStatus,"
                            "autoMergeRequest,statusCheckRollup,body,comments"], clone, "gh pr view"))
        head, base = pr["headRefOid"], pr["baseRefName"]
        gone = None
        f = subprocess.run(["git", "-C", clone, "fetch", "-q", "origin", base], capture_output=True, text=True)
        if f.returncode != 0:
            if pr["state"] == "OPEN" or not re.search(r"couldn't find remote ref", f.stderr):
                raise Unreachable("git fetch base")
            gone = base  # a stacked parent branch deleted after the merge: read the trunk instead
        if not has_commit(clone, head):
            sh(["git", "fetch", "-q", "origin", f"pull/{a.pr}/head"], clone, "git fetch pull head")
        if not has_commit(clone, head):
            sh(["git", "fetch", "-q", "origin", head], clone, "git fetch head sha")
        # A pull request in a native GitHub stack merges into the stack's trunk, not into its base.
        trunk, stack_no = base, None
        stacks = sh(["gh", "api", f"repos/{repo}/stacks?pull_request={a.pr}"], clone, "gh api stacks", ok_404=True)
        for s in json.loads(stacks) if stacks else []:
            if any(x.get("number") == a.pr for x in s.get("pull_requests") or []):
                trunk, stack_no = (s.get("base") or {}).get("ref") or base, s.get("number")
                break
        if gone:
            base = trunk if trunk != gone else default
            sh(["git", "fetch", "-q", "origin", base], clone, "git fetch base")
        tip = git(clone, "rev-parse", f"origin/{base}").strip()
        line = f"gate PR #{a.pr} head {head[:8]} base {base}@{tip[:8]}" + (f" ({gone} was deleted)" if gone else "")
        if trunk != base:
            sh(["git", "fetch", "-q", "origin", trunk], clone, "git fetch trunk")
            trunk_tip = git(clone, "rev-parse", f"origin/{trunk}").strip()
            line += f" stack #{stack_no} trunk {trunk}@{trunk_tip[:8]}"
        print(line)

        # 1. Approval on the current head.
        rows = sh(["gh", "api", "--paginate", f"repos/{repo}/pulls/{a.pr}/reviews?per_page=100",
                   "--jq", '.[] | [.user.login, .state, .commit_id] | @tsv'], clone, "gh api reviews")
        last, latest = None, {}
        for line in rows.splitlines():
            cols = line.split("\t")
            if len(cols) == 3 and cols[1] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                latest[cols[0].lower()] = cols
        last = latest.get(a.reviewer.lower())
        blockers = sorted(c[0] for c in latest.values() if c[1] == "CHANGES_REQUESTED")
        if by_manager and blockers:
            say("FAIL", 1, "approval", f"changes requested by {', '.join(blockers)}")
        elif by_manager:
            say("PASS", 1, "approval", "the manager is the reviewer: item 5 is the review")
        elif last is None:
            say("FAIL", 1, "approval", f"no review from {a.reviewer}; request it (gh pr edit {a.pr} --add-reviewer {a.reviewer})")
        elif last[1] != "APPROVED":
            say("FAIL", 1, "approval", f"{a.reviewer}'s latest review is {last[1]} on {last[2][:8]}")
        elif last[2] != head:
            say("FAIL", 1, "approval", f"{a.reviewer} approved {last[2][:8]}, not the head {head[:8]}; "
                f"re-request review (gh pr edit {a.pr} --add-reviewer {a.reviewer})")
        else:
            say("PASS", 1, "approval", f"{a.reviewer} APPROVED the head {head[:8]}")

        # 2. Checks on the head, and required checks that never reported.
        required, ruleset_ids = set(), set()
        for branch in sorted({base, trunk}):
            rules = sh(["gh", "api", f"repos/{repo}/rules/branches/{branch}"], clone, "gh api rules", ok_404=True)
            for rule in json.loads(rules) if rules else []:
                if branch == trunk and rule.get("ruleset_id"):
                    ruleset_ids.add(rule["ruleset_id"])
                for c in (rule.get("parameters") or {}).get("required_status_checks") or []:
                    if c.get("context"):
                        required.add(c["context"])
            classic = sh(["gh", "api", f"repos/{repo}/branches/{branch}/protection/required_status_checks",
                          "--jq", ".contexts[]"], clone, "gh api protection", ok_404=True)
            required.update(x for x in (classic or "").splitlines() if x)
        groups = {}
        for c in pr.get("statusCheckRollup") or []:
            name = c.get("name") or c.get("context") or "?"
            groups.setdefault(name, []).append(check_state(c))
        failing, pending = [], []
        for name, states in sorted(groups.items()):
            if any(s in PENDING_STATES for s in states):
                pending.append(name)
            elif not (any(s in PASS_STATES for s in states) and all(s in PASS_STATES or s == "CANCELLED" for s in states)):
                failing.append(f"{name}={'/'.join(sorted(set(states)))}")
        missing = sorted(required - set(groups))
        req = f"required: {', '.join(sorted(required))}" if required else \
            f"no required checks on {base}" + (f" or {trunk}" if trunk != base else "")
        if ci_ignored:
            ok, why = coverage(clone, a.check_sha, head, "run the full check again") if a.check_sha else \
                (False, "no --check-sha: CI is ignored, so the full check needs its own proof (integrate §2c)")
            say("PASS" if ok else "FAIL", 2, "checks", ("full check " if a.check_sha else "") + why)
        elif failing or pending or missing:
            parts = []
            if failing:
                parts.append(f"failing [{', '.join(failing)}]")
            if pending:
                parts.append(f"pending [{', '.join(pending)}]")
            if missing:
                parts.append(f"required but never reported [{', '.join(missing)}] (a workflow `paths` filter "
                             "may skip them for this diff; never merge around it, see integrate §3)")
            say("FAIL", 2, "checks", "; ".join(parts) + f" ({req})")
        else:
            say("PASS", 2, "checks", f"{len(groups)} check name(s) green on the head ({req})")

        # 3. Review threads.
        owner, name = repo.split("/", 1)
        q = ("query($owner:String!,$name:String!,$n:Int!){repository(owner:$owner,name:$name){pullRequest(number:$n)"
             "{reviewThreads(first:100){totalCount nodes{isResolved}}}}}")
        t = json.loads(sh(["gh", "api", "graphql", "-f", f"query={q}", "-F", f"owner={owner}", "-F", f"name={name}",
                           "-F", f"n={a.pr}"], clone, "gh api graphql reviewThreads"))
        threads = t["data"]["repository"]["pullRequest"]["reviewThreads"]
        open_threads = sum(1 for n in threads["nodes"] if not n["isResolved"])
        if open_threads:
            say("FAIL", 3, "threads", f"{open_threads} unresolved review thread(s)")
        elif threads["totalCount"] > len(threads["nodes"]):
            say("WARN", 3, "threads", f"only the first {len(threads['nodes'])} of {threads['totalCount']} threads checked")
        else:
            say("PASS", 3, "threads", f"none unresolved ({threads['totalCount']} total)")

        # 4. Merge state.
        state, mss = pr["state"], pr.get("mergeStateStatus")
        hints = {"BLOCKED": "a required approval, check or thread is missing", "BEHIND": "update the branch",
                 "DIRTY": "merge conflicts: ask the agent to rebase", "UNSTABLE": "a non-required check is failing",
                 "UNKNOWN": "GitHub is still computing it: run the gate again", "DRAFT": "the pull request is a draft",
                 "HAS_HOOKS": "merge hooks pending"}
        if state != "OPEN":
            say("FAIL", 4, "merge", f"the pull request is {state}")
        elif pr.get("autoMergeRequest"):
            say("FAIL", 4, "merge", "auto-merge is enabled: turn it off (gh pr merge --disable-auto) and say so")
        elif ci_ignored and mss == "BLOCKED":
            say("FAIL", 4, "merge", f"mergeStateStatus BLOCKED: {trunk} still requires a check, an approval or a "
                "resolved thread; the owner changes that rule or merges, never bypass it")
        elif mss != "CLEAN" and not (ci_ignored and mss == "UNSTABLE"):
            say("FAIL", 4, "merge", f"mergeStateStatus {mss} ({hints.get(mss, 'not CLEAN')})")
        else:
            say("PASS", 4, "merge", f"open, {mss}, auto-merge off")
        # Protection of the branch this merges into: classic branch protection or rulesets.
        classic = sh(["gh", "api", f"repos/{repo}/branches/{trunk}/protection", "--jq", ".enforce_admins.enabled"],
                     clone, "gh api protection", ok_404=True)
        bypass = []
        if classic is not None and classic.strip() != "true" and perm == "ADMIN":
            bypass.append("classic branch protection (admins are not included)")
        for rid in sorted(ruleset_ids):
            rs = sh(["gh", "api", f"repos/{repo}/rulesets/{rid}", "--jq", ".name + \"\\t\" + (.current_user_can_bypass // \"\")"],
                    clone, "gh api ruleset", ok_404=True)
            name, _, can = (rs or "").strip().partition("\t")
            if can and can != "never":
                bypass.append(f"ruleset {name!r} (bypass: {can})")
        if classic is None and not ruleset_ids:
            say("WARN", 4, "protection", f"{trunk} has no branch protection and no ruleset: nothing but this gate "
                "stops a merge; hold to the agreed policy")
        elif bypass:
            say("WARN", 4, "protection", f"your account can bypass {', '.join(bypass)}: GitHub will not stop a merge "
                "that fails them, so this gate is the only check; never use the bypass")

        # 5. Own verification covers the head.
        if not a.verified_sha:
            say("FAIL", 5, "verified", "no --verified-sha (the assignment's verified_sha in the registry)")
        else:
            ok, why = coverage(clone, a.verified_sha, head, "verify those changes (tests: the verification checklist)")
            say("PASS" if ok else "FAIL", 5, "verified", f"verified_sha {why}")

        # 6. Draft, holds, blocked lines and open questions in the newest Factory report.
        body = pr.get("body") or ""
        first = next((ln.strip() for ln in body.splitlines() if ln.strip()), "")
        report = body
        for c in pr.get("comments") or []:
            if (c.get("body") or "").lstrip().startswith("## Factory report"):
                report = c["body"]
        problems = []
        if pr.get("isDraft"):
            problems.append("draft")
        if first.startswith(("BLOCKED:", "HOLD:")):
            problems.append(f"first line: {first[:120]}")
        for ln in report.splitlines():
            s = ln.strip().lstrip("-* ").strip()
            if s.startswith("BLOCKED:") or ln.strip().startswith("- Open question:"):
                problems.append(ln.strip()[:120])
        # The agent's own full check. The first exit code counts, however it is written: a line can go on to name the
        # clean repeat of one test. A later code that is not 0 is a warning.
        own = next((ln.strip() for ln in report.splitlines() if re.match(r"[-*]?\s*\**Test run:", ln.strip(), re.I)), "")
        codes = re.findall(r"\bexit(?:ed)?(?:\s+with)?(?:\s+(?:code|status))?[\s:=*`]*(\d+)", own, re.I)
        running = re.match(r"[-*]?\s*\**Test run:[\s*]*running\b", own, re.I)
        if running or (ci_ignored and codes and int(codes[0]) != 0):
            state6 = "still runs" if running else f"ended with exit {codes[0]}"
            if a.own_check:
                say("WARN", 6, "own check", f"the agent's own full check {state6}; accepted: {a.own_check.strip()[:160]}")
            else:
                problems.append(f"the agent's own full check {state6} ({own[:100]}); integrate §2c says when "
                                "a separate check is enough (--own-check)")
        elif ci_ignored and any(int(c) for c in codes):
            say("WARN", 6, "own check", f"the Test run line also names an exit code that is not 0: {own[:160]}")
        elif ci_ignored and not codes:
            say("WARN", 6, "own check", "the report's Test run line has no '-> exit <code>'" if own else
                "the report has no '- Test run:' line")
        if problems:
            say("FAIL", 6, "report", "; ".join(problems))
        else:
            say("PASS", 6, "report", "not a draft, no BLOCKED:/HOLD: line, no open question")
        for ln in [ln.strip() for ln in report.splitlines() if re.search(r"\bpending\b", ln, re.I)][:3]:
            say("WARN", 6, "report", f"says pending, check it is settled: {ln[:140]}")

        # 7. Base drift in this pull request's areas, and migration order.
        mb = git(clone, "merge-base", head, f"origin/{base}").strip()
        # Documentation on either side does not change what CI tested, so it never forces an update.
        mine = [f for f in git(clone, "diff", "--name-only", mb, head).splitlines() if f and not is_doc(f)]
        areas = sorted({area_of(f) for f in mine} | {x.strip("/") for x in a.paths if x.strip("/")})
        if mb == tip:
            say("PASS", 7, "base", f"the head is on the current {base} tip")
        else:
            moved = [f for f in git(clone, "diff", "--name-only", mb, tip).splitlines() if f and not is_doc(f)]
            hit = [f for f in moved if any(f == ar or f.startswith(ar + "/") for ar in areas)]
            if hit:
                say("FAIL", 7, "base", f"{base} changed {len(hit)} file(s) in this pull request's areas since its "
                    f"merge base ({', '.join(hit[:5])}{' …' if len(hit) > 5 else ''}): gh pr update-branch {a.pr}, "
                    f"then {again}")
            else:
                say("PASS", 7, "base", f"{base} moved ({len(moved)} file(s)) outside this pull request's areas "
                    f"({', '.join(areas) or 'none'})")
        if trunk != base:
            mbt = git(clone, "merge-base", head, f"origin/{trunk}").strip()
            moved = [f for f in git(clone, "diff", "--name-only", mbt, trunk_tip).splitlines() if f and not is_doc(f)]
            hit = [f for f in moved if any(f == ar or f.startswith(ar + "/") for ar in areas)]
            if hit:
                say("FAIL", 7, "trunk", f"{trunk} changed {len(hit)} file(s) in this pull request's areas since the "
                    f"stack branched ({', '.join(hit[:5])}{' …' if len(hit) > 5 else ''}): the agent rebases its "
                    f"stack on the trunk, then {again}")
            else:
                say("PASS", 7, "trunk", f"{trunk} moved ({len(moved)} file(s)) outside this pull request's areas")
        r = subprocess.run([sys.executable, os.path.join(HERE, "migration-check.py"), clone, f"origin/{trunk}", head],
                           capture_output=True, text=True)
        if r.returncode == 2:
            print(r.stderr.strip(), file=sys.stderr)
            return 2
        for ln in r.stdout.splitlines():
            verdict, _, rest = ln.partition(" ")
            results.append((verdict, 7))
            print(f"{verdict} 7 {rest}")
    except Unreachable as e:
        print(f"github-unreachable ({e})")
        return 3

    bad = sorted({item for verdict, item in results if verdict == "FAIL"})
    print("gate: pass" if not bad else f"gate: FAIL (items {', '.join(map(str, bad))})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
