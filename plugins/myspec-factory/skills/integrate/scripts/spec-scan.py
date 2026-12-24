#!/usr/bin/env python3
"""Find spec sentences a merge may have made outdated (the integrate skill, section 4). Read-only.

Usage: spec-scan.py --dir .specs/<bundle> --tasks 15,16 [--all]
  --dir    the local copy of the bundle, at the platform's current revisions
  --tasks  the tasks the pull request carried
  --all    also print every line with an unfinished-work phrase that names no merged task

Reads every .md file under --dir except folders with "draft" in their name, factory-run.md, progress.md, milestone-*.md and
factory-retrospective.md. Prints one line per hit:
  <file>:<line> task <N>: <text>       the line names a merged task ("task 15", "tasks 12-16", "Task 3, 15")
  <file>:<line> phrase "<p>": <text>   the line says work is still open ("not yet", "not built", ...)
Without --all, phrase hits are limited to files other than tasks.md. Lines inside `## Clarifications` (its subsections too) and
`Merged:`/`Clarification:` notes are history and are skipped. A hit is a sentence to read, not an error.
Exit codes: 0 nothing found, 1 hits printed, 2 usage error.
"""
import argparse
import os
import re
import sys

SKIP_FILES = re.compile(r"^(factory-run|progress|factory-retrospective|milestone-.*)\.md$")
NUM = r"\d+(?:\.\d+)?"
MENTION = re.compile(rf"\btasks?\s+#?({NUM}(?:\s*(?:,\s*and|,|and|or|to|through|&|/|-|–|—)\s*#?{NUM})*)", re.I)
RANGE = re.compile(rf"({NUM})\s*(?:to|through|-|–|—)\s*#?({NUM})", re.I)
PHRASES = re.compile(r"\b(not yet|not (?:been )?(?:built|implemented|done|supported)|(?:is|are) missing|still (?:to do|missing)"
                     r"|to be (?:built|implemented|added|decided)|will be (?:built|implemented|added)|planned|unbuilt"
                     r"|TODO|TBD)\b", re.I)


def numbers(text):
    """Task numbers a mention names, ranges expanded: '12-14, 20' -> {'12', '13', '14', '20'}."""
    found = set(re.findall(NUM, text))
    for a, b in RANGE.findall(text):
        if "." not in a and "." not in b and 0 < int(b) - int(a) < 500:
            found.update(str(n) for n in range(int(a), int(b) + 1))
    return found


def scan(path, name, tasks, everything):
    hits, history = [], 0  # history: the level of the open Clarifications heading, 0 outside it
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            text = line.strip()
            heading = re.match(r"(#+)\s+(.*)", text)
            if heading and (not history or len(heading[1]) <= history):  # a subheading stays inside
                history = len(heading[1]) if re.match(r"Clarifications\b", heading[2], re.I) else 0
            if history or re.match(r"[-*]\s+(Merged|Clarification|Progress):", text):
                continue
            named = sorted(set().union(*[numbers(m) for m in MENTION.findall(text)]) & tasks, key=float) \
                if MENTION.search(text) else []
            phrase = PHRASES.search(text)
            if named:
                hits.append(f"{name}:{n} task {', '.join(named)}: {text[:200]}")
            elif phrase and (everything or os.path.basename(name) != "tasks.md"):
                hits.append(f'{name}:{n} phrase "{phrase.group(0)}": {text[:200]}')
    return hits


def main():
    p = argparse.ArgumentParser(description="Find spec sentences a merge may have made outdated.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("--dir", required=True)
    p.add_argument("--tasks", required=True)
    p.add_argument("--all", action="store_true")
    a = p.parse_args()
    tasks = {t.strip() for t in a.tasks.split(",") if t.strip()}
    if not tasks or not all(re.fullmatch(NUM, t) for t in tasks):
        print(f"spec-scan: not a task list: {a.tasks!r}", file=sys.stderr)
        return 2
    if not os.path.isdir(a.dir):
        print(f"spec-scan: no such directory {a.dir}", file=sys.stderr)
        return 2
    hits = []
    for root, dirs, files in os.walk(a.dir):
        dirs[:] = sorted(d for d in dirs if "draft" not in d.lower() and not d.startswith("."))
        for f in sorted(files):
            if f.endswith(".md") and not SKIP_FILES.match(f):
                path = os.path.join(root, f)
                hits += scan(path, os.path.relpath(path, a.dir), tasks, a.all)
    print("\n".join(hits) if hits else "spec-scan: nothing found")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
