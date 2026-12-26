#!/usr/bin/env python3
"""Assemble the spec-derived sections of a factory worker brief from a local bundle copy.

The bundle is the local mirror written by download_spec_file (.specs/<bundle>/). Every
section is copied verbatim from the bundle; nothing is paraphrased. Python 3 stdlib only.

Usage:
  build-brief.py --bundle-dir .specs/<bundle> --tasks 45,46,47
                 [--requirements AR-WEB-27,CR-WEB-4,"Rival Captain:AR-001"] [--clarifications Q24,R19]
                 [--capabilities "RIV=Rival Captain,CNT=Rival Content"]
                 [--solution "Core Flow,Data Model" | --no-solution]
                 [--greenfield | --no-constitution] [--out brief-part.md]

Sections, in order:
  ## Tasks (in order)            the milestone heading of each task (as ###), then each task
                                 block verbatim, indented sub-bullets (Clarification, Merged) included
  ## Requirements these tasks satisfy (verbatim)
                                 each requirement block (#{2,4} <ID> heading up to the next heading
                                 of the same or a higher level) for the --requirements ids, the ids on
                                 the tasks' _Requirements:_ lines and every AR/BR/CR/FR/NFR id in the
                                 task text, de-duplicated, in order of first appearance. OpenSpec
                                 "### Requirement: <name>" blocks match an id equal to <name> (best effort).
                                 A delta may number its requirements per capability ("### AR-001: ..." under
                                 "## Rival Captain") and cite them with a short name (AR-RIV-001). The short
                                 names come from the bundle's own sentence ("RIV is Rival Captain") or from
                                 --capabilities; a comment above the block names the capability. A plain
                                 id that several capabilities use gets every match and a warning.
  ## Decisions already made (do not re-decide)
                                 the "| Qn |" rows of requirements.md, under their table header, and its
                                 "- **R19 — title** ..." list notes with what belongs to them (sub-bullets,
                                 a table right after), for --clarifications and every id in the task text.
                                 A list id is one to three capitals and a number; "R1 to R7" means all seven
  ## Solution excerpts (verbatim from proposal.md)
                                 brownfield only: the library, core flow, data model and API breaking change
                                 subsections of the proposal's "## Technical Solution", without the ones that
                                 only say "None". --solution names other subsections (part of the heading is
                                 enough); --no-solution when the tasks need none of it. The subsections left
                                 out are named. solution.md and design.md are never copied: add those by hand
  ## Constitution (binding)      only when constitution.md and solution.md exist (greenfield) or with
                                 --greenfield: the Technology, Architecture, Testing, Coding Standards
                                 and Security sections (headings matched case-insensitively, best effort);
                                 never with --no-constitution (an assignment message: the agent brief
                                 already carries the constitution)
Ids that are not found, and notes that only the copied requirements cite, are listed in a comment
(<!-- missing: ... -->) and on stderr: nothing is left out silently.
Exit codes: 0 ok (missing requirement/decision ids are warnings), 1 a task or a bundle file is missing,
2 usage error.
"""
import argparse
import glob
import os
import re
import sys

TASK_RE = re.compile(r"^- \[[ xX-]\] (\d+)\\?\.")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
FENCE_RE = re.compile(r"^(`{3,}(?=[^`]*$)|~{3,})")
REQ_ID = r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*-\d+"
REQ_HEADING_RE = re.compile(r"^(#{2,4})\s+(" + REQ_ID + r")\b")
OPENSPEC_RE = re.compile(r"^(#{2,4})\s+Requirement:\s*(.+?)\s*$")
TEXT_REQ_RE = re.compile(r"\b(?:AR|BR|CR|FR|NFR)(?:-[A-Z0-9]+)*-\d+\b")
REQ_LINE_RE = re.compile(r"_Requirements?:\s*(.*?)_?\s*$")
NOTE_ID_RE = re.compile(r"(?<![\w-])([A-Z]{1,3})(\d{1,3})(?![\w-]*\w)")
NOTE_RANGE_RE = re.compile(r"(?<![\w-])([A-Z]{1,3})(\d{1,3})\s*(?:-|–|to|through)\s*\1?(\d{1,3})(?!\w)")
NOTE_ROW_RE = re.compile(r"^\|\s*\**([A-Z]{1,3}\d{1,3})\**\s*\|")
NOTE_ITEM_RE = re.compile(r"^[-*]\s+\**([A-Z]{1,3}\d{1,3})\b(?!-)")
SOLUTION_RE = re.compile(r"librar|framework|core.?flow|data.?model|schema|database|breaking", re.I)
EMPTY_SECTION_RE = re.compile(r"^(none|n/?a|no( [\w-]+){0,3} changes|not applicable|does not apply)\.?$", re.I)
CONSTITUTION_SECTIONS = ("technology", "architecture", "testing", "coding standards", "security")


def warn(msg):
    print(f"build-brief: {msg}", file=sys.stderr)


def read_lines(path):
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


def split_ids(s):
    return [x.strip() for x in (s or "").split(",") if x.strip()]


def dedupe(items):
    seen, out = set(), []
    for i in items:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def code_lines(lines):
    """Indexes of the lines inside fenced code blocks: a "# comment" there is no heading. A fence that is never
    closed counts as text, so it cannot hide the rest of the file."""
    out, start, fence = set(), None, ""
    for i, line in enumerate(lines):
        s = line.strip()
        if start is None:
            m = FENCE_RE.match(s)
            if m:
                start, fence = i, m.group(1)
        elif len(s) >= len(fence) and not s.strip(fence[0]):
            out.update(range(start, i + 1))
            start = None
    return out


def task_blocks(lines):
    """{task number: (milestone heading line or None, [block lines])}."""
    out = {}
    heading = None
    code = code_lines(lines)
    i = 0
    while i < len(lines):
        line = lines[i]
        if i in code:
            i += 1
            continue
        h = HEADING_RE.match(line)
        if h and len(h.group(1)) <= 3:
            heading = line
        m = TASK_RE.match(line)
        if not m:
            i += 1
            continue
        block = [line]
        j = i + 1
        while j < len(lines):
            nxt = lines[j]
            if j in code:
                block.append(nxt)
                j += 1
                continue
            if TASK_RE.match(nxt) or HEADING_RE.match(nxt) or nxt.strip() == "---":
                break
            if nxt.strip() == "":
                # A blank line ends the block when the next non-blank line is not indented.
                k = j
                while k < len(lines) and lines[k].strip() == "":
                    k += 1
                if k >= len(lines) or not lines[k].startswith((" ", "\t")):
                    break
            block.append(nxt)
            j += 1
        while block and block[-1].strip() == "":
            block.pop()
        out.setdefault(int(m.group(1)), (heading, block))
        i = j
    return out


def heading_sections(lines):
    """Yield (level, title, start, end) for every heading; end is exclusive and stops at the
    next heading of the same or a higher level."""
    heads = []
    code = code_lines(lines)
    for idx, line in enumerate(lines):
        h = None if idx in code else HEADING_RE.match(line)
        if h:
            heads.append((idx, len(h.group(1)), h.group(2)))
    for n, (idx, level, title) in enumerate(heads):
        end = len(lines)
        for idx2, level2, _ in heads[n + 1:]:
            if level2 <= level:
                end = idx2
                break
        yield level, title, idx, end


def strip_block(block):
    while block and block[-1].strip() in ("", "---"):
        block = block[:-1]
    return block


def requirement_blocks(paths):
    """{id: [(capability heading or None, [lines]), ...]} from requirement headings, in file order; OpenSpec
    names keyed in lower case. An id has several entries when capabilities number their own requirements."""
    out = {}
    for path in paths:
        lines = read_lines(path)
        capability = None
        for level, title, start, end in heading_sections(lines):
            m = REQ_HEADING_RE.match(lines[start])
            if level <= 2 and not m:
                capability = title
            if level < 2 or level > 4:
                continue
            if m:
                out.setdefault(m.group(2), []).append((capability, strip_block(lines[start:end])))
                continue
            m = OPENSPEC_RE.match(lines[start])
            if m:
                out.setdefault("openspec:" + m.group(2).lower(), []).append((None, strip_block(lines[start:end])))
    return out


def capability_names(paths, reqs, given):
    """{short name: capability heading} from --capabilities and from the bundle's own sentence, for example
    "RIV is Rival Captain, CNT is Rival Content". Only headings that hold requirements count."""
    titles = {c for blocks in reqs.values() for c, _ in blocks if c}
    by_lower = {t.lower(): t for t in titles}
    out = {}
    for item in split_ids(given):
        short, _, name = item.partition("=")
        if name.strip().lower() not in by_lower:
            warn(f"--capabilities {item!r}: no such capability heading; there are: {', '.join(sorted(titles)) or 'none'}")
            continue
        out[short.strip()] = by_lower[name.strip().lower()]
    text = "\n".join("\n".join(read_lines(p)) for p in paths if os.path.exists(p))
    for title in titles:
        for m in re.finditer(r"\b([A-Z][A-Z0-9]{1,9})\s*(?:is|means|=|:)\s*\**" + re.escape(title)
                             + r"\**(?=\s*(?:[,.;)|]|and\b|$))", text, re.M):
            out.setdefault(m.group(1), title)
    return out


def find_requirement(rid, reqs, names):
    """([(capability or None, lines)], problem or None) for one cited id."""
    if ":" in rid:   # "Rival Captain:AR-001"
        cap, _, plain = rid.rpartition(":")
        hits = [b for b in reqs.get(plain.strip(), []) if (b[0] or "").lower() == cap.strip().lower()]
        return hits, None
    hits = reqs.get(rid) or reqs.get("openspec:" + rid.lower())
    if hits:
        if len(hits) > 1:
            return hits, f"{rid} is in several capabilities ({', '.join(c or '-' for c, _ in hits)}); all are copied"
        return hits, None
    m = re.match(r"^([A-Z]+)-([A-Z0-9]+)-(\d+)$", rid)
    if m:
        plain = f"{m.group(1)}-{m.group(3)}"
        if m.group(2) in names:
            return [b for b in reqs.get(plain, []) if b[0] == names[m.group(2)]], None
        caps = [c for c, _ in reqs.get(plain, []) if c]
        if caps:
            return [], f"{rid}: the bundle does not say which capability {m.group(2)} is ({plain} is in {', '.join(caps)}); pass --capabilities {m.group(2)}=<name>"
    return [], None


def note_ids(text):
    """Decision ids in the text, ranges written out: "R1 to R3" gives R1, R2, R3."""
    ids = []
    for m in NOTE_RANGE_RE.finditer(text):
        lo, hi = int(m.group(2)), int(m.group(3))
        if lo < hi <= lo + 50:
            ids += [f"{m.group(1)}{n}" for n in range(lo, hi + 1)]
    return dedupe(ids + [m.group(1) + m.group(2) for m in NOTE_ID_RE.finditer(text)])


def note_key(nid):
    m = re.match(r"([A-Z]+)(\d+)$", nid)
    return m.group(1), int(m.group(2))


def decision_rows(lines):
    """({id: row line}, {id: header lines of its table}) of the decision tables ("| Q12 | ...")."""
    rows, headers = {}, {}
    for idx, line in enumerate(lines):
        m = NOTE_ROW_RE.match(line)
        if not m:
            continue
        q = m.group(1)
        rows.setdefault(q, line)
        k = idx
        while k > 0 and lines[k - 1].startswith("|") and not NOTE_ROW_RE.match(lines[k - 1]):
            k -= 1
        hdr = lines[k:idx]
        if not hdr:
            # Row in the middle of a table: walk up to the table's first line.
            k = idx
            while k > 0 and lines[k - 1].startswith("|"):
                k -= 1
            hdr = [l for l in lines[k:idx] if not NOTE_ROW_RE.match(l)]
        headers.setdefault(q, hdr)
    return rows, headers


def decision_items(lines):
    """{id: [lines]} of the list notes ("- **R19 — title** ...") under a Clarifications or Decisions heading:
    the item, its indented lines, and a table that follows it. Any other unindented text, the next item or a
    heading ends the note. Elsewhere such items are acceptance criteria ("- AC1: ...")."""
    out = {}
    inside = set()
    for level, title, start, end in heading_sections(lines):
        if re.search(r"clarification|decision", title, re.I):
            inside.update(range(start, end))
    for idx, line in enumerate(lines):
        m = NOTE_ITEM_RE.match(line)
        if not m or idx not in inside:
            continue
        end = idx + 1
        while end < len(lines) and (not lines[end].strip() or lines[end][0] in " \t|") \
                and not NOTE_ROW_RE.match(lines[end]):
            end += 1
        out.setdefault(m.group(1), strip_block(lines[idx:end]))
    return out


def constitution_sections(path):
    lines = read_lines(path)
    out, used = [], set()
    for want in CONSTITUTION_SECTIONS:
        for level, title, start, end in heading_sections(lines):
            if level >= 2 and want in title.lower() and start not in used:
                used.add(start)
                out.append(strip_block(lines[start:end]))
                break
        else:
            warn(f"constitution: no section heading containing {want!r}")
    return out


def solution_sections(path, wanted):
    """([lines] of each chosen subsection, [headings left out]) of the proposal's "## Technical Solution".
    `wanted`: parts of headings, or [] for the standard ones. A section that only says "None" is no loss."""
    lines = read_lines(path)
    out, left, used, found, empty = [], [], set(), False, False
    for level, title, start, end in heading_sections(lines):
        if level != 2 or "technical solution" not in title.lower():
            continue
        found = True
        for level2, title2, start2, end2 in heading_sections(lines[start:end]):
            if level2 != 3:
                continue
            block = strip_block(lines[start + start2:start + end2])
            if EMPTY_SECTION_RE.match(" ".join(x.strip() for x in block[1:] if x.strip())):
                empty = True
                continue
            hits = [w for w in wanted if w.lower() in title2.lower()]
            used.update(hits)
            if hits or (not wanted and SOLUTION_RE.search(title2)):
                out.append(block)
            else:
                left.append(title2)
    for w in wanted:
        if w not in used:
            warn(f"--solution {w!r}: no such subsection with content under ## Technical Solution")
    if not (out or left or empty):
        warn("proposal.md: nothing is copied, " + ("its ## Technical Solution has no ### subsections" if found else
             "it has no ## Technical Solution heading") + "; add the parts these tasks need by hand")
    return out, left


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0],
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("--bundle-dir", required=True)
    p.add_argument("--tasks", required=True, help="comma-separated task numbers, e.g. 45,46,47")
    p.add_argument("--requirements", help="extra requirement ids, e.g. AR-WEB-27,CR-WEB-4")
    p.add_argument("--clarifications", help="extra decision ids, e.g. Q24,R19")
    p.add_argument("--capabilities", help='short names in requirement ids, e.g. "RIV=Rival Captain,CNT=Rival Content"')
    p.add_argument("--solution", help='subsections of the proposal\'s Technical Solution to copy, e.g. "Core Flow,Data Model"')
    p.add_argument("--no-solution", action="store_true",
                   help="leave out the proposal's Technical Solution (tasks that need none of it)")
    p.add_argument("--greenfield", action="store_true",
                   help="require the constitution section (default: added when constitution.md and solution.md exist)")
    p.add_argument("--no-constitution", action="store_true",
                   help="leave out the constitution (assignment messages; the agent brief already has it)")
    p.add_argument("--out", help="write here instead of stdout")
    a = p.parse_args()

    if a.solution and a.no_solution:
        warn("--solution and --no-solution exclude each other")
        return 2
    bdir = a.bundle_dir
    tasks_path = os.path.join(bdir, "tasks.md")
    req_path = os.path.join(bdir, "requirements.md")
    if not os.path.exists(tasks_path):
        warn(f"{tasks_path} not found")
        return 1
    try:
        wanted = [int(t.strip()) for t in a.tasks.split(",") if t.strip()]
    except ValueError:
        warn("--tasks takes task numbers, e.g. 45,46,47")
        return 2

    blocks = task_blocks(read_lines(tasks_path))
    missing_tasks = [t for t in wanted if t not in blocks]
    if missing_tasks:
        warn(f"tasks not found in {tasks_path}: {', '.join(map(str, missing_tasks))}")
        return 1

    out = ["## Tasks (in order)", ""]
    last_heading = object()
    task_text = []
    for t in wanted:
        heading, block = blocks[t]
        if heading != last_heading and heading is not None:
            out += ["#" * 3 + " " + HEADING_RE.match(heading).group(2), ""]
        last_heading = heading
        out += block + [""]
        task_text += block

    # Requirement ids: given, then _Requirements:_ lines, then any AR/BR/CR/FR/NFR id in the text.
    req_ids = split_ids(a.requirements)
    for line in task_text:
        m = REQ_LINE_RE.search(line.strip())
        if m and "_Requirements" in line:
            req_ids += re.findall(REQ_ID, m.group(1))
    for line in task_text:
        req_ids += TEXT_REQ_RE.findall(line)
    req_ids = dedupe(req_ids)

    req_files = [req_path] if os.path.exists(req_path) else []
    req_files += sorted(glob.glob(os.path.join(bdir, "**", "spec.md"), recursive=True))
    if not req_files:
        warn(f"no requirements.md or OpenSpec spec.md under {bdir}")
    reqs = requirement_blocks(req_files)
    out += ["## Requirements these tasks satisfy (verbatim)", ""]
    names = capability_names([tasks_path] + req_files + [os.path.join(bdir, "proposal.md")], reqs, a.capabilities)
    missing_reqs, req_text, copied = [], [], set()
    for rid in req_ids:
        found_blocks, problem = find_requirement(rid, reqs, names)
        if problem:
            warn(problem)
        if not found_blocks:
            missing_reqs.append(rid)
            continue
        for capability, block in found_blocks:
            if (capability, block[0]) in copied:
                continue
            copied.add((capability, block[0]))
            if capability and not block[0].split()[1].startswith(rid):
                out.append(f"<!-- {rid}: {capability} -->")
            elif len(found_blocks) > 1:
                out.append(f"<!-- {capability} -->")
            out += block + [""]
            req_text += block
    if missing_reqs:
        out += [f"<!-- missing: {', '.join(missing_reqs)} -->", ""]
        warn(f"requirements not found: {', '.join(missing_reqs)}")

    # The proposal's Technical Solution: read here, because its text cites decisions too.
    prop_path = os.path.join(bdir, "proposal.md")
    solution, left_out = [], []
    if not a.no_solution:
        if os.path.exists(prop_path):
            solution, left_out = solution_sections(prop_path, split_ids(a.solution))
        by_hand = [n for n in ("solution.md", "design.md") if os.path.exists(os.path.join(bdir, n))]
        if by_hand:
            warn(f"{' and '.join(by_hand)}: nothing is copied from it; add the parts these tasks need by hand")
    solution_text = [l for block in solution for l in block]

    # Decisions: given ids, then every id in the task text. A letter counts as a decision id when the bundle
    # has a decision with it ("AC2" and "HTTP2" are none), and Q always does.
    req_lines = read_lines(req_path) if os.path.exists(req_path) else []
    rows, headers = decision_rows(req_lines)
    items = {k: v for k, v in decision_items(req_lines).items() if k not in rows}
    letters = {note_key(k)[0] for k in list(rows) + list(items)} | {"Q"}
    given_qs = note_ids(" , ".join(split_ids(a.clarifications)))
    qs = dedupe(given_qs + [n for n in note_ids("\n".join(task_text)) if note_key(n)[0] in letters])
    out += ["## Decisions already made (do not re-decide)", ""]
    if qs or rows or items:
        found = sorted((q for q in qs if q in rows), key=note_key)
        # An id cited only in the task text may be recorded only in its Clarification lines.
        missing_q = [q for q in qs if q not in rows and q not in items and q in given_qs]
        text_only = [q for q in qs if q not in rows and q not in items and q not in given_qs]
        if found:
            out += headers.get(found[0], [])
            out += [rows[q] for q in found]
            out += [""]
        for q in sorted((q for q in qs if q in items), key=note_key):
            out += items[q] + [""]
        copied_notes = [l for q in qs for l in items.get(q, [])] + [rows[q] for q in found]
        left = [n for n in note_ids("\n".join(req_text + copied_notes + solution_text)) if n not in qs and (n in rows or n in items)]
        if left:
            ids = ", ".join(sorted(left, key=note_key))
            out += [f"<!-- cited only by the texts above, not copied: {ids} -->", ""]
            warn(f"decisions that only the copied requirements and decisions cite, not copied: {ids}; "
                 "add the ones that bind these tasks with --clarifications")
        if missing_q:
            out += [f"<!-- missing: {', '.join(missing_q)} -->", ""]
            warn(f"decisions not found: {', '.join(missing_q)}")
        if text_only:
            out += [f"<!-- no row in requirements.md, cited in the task text above: {', '.join(text_only)} -->", ""]
            warn(f"decisions cited in the tasks without a requirements.md row: {', '.join(text_only)}")
    out += ["Each task's `- Clarification:` lines above are decisions too.", ""]

    if solution or left_out:
        out += ["## Solution excerpts (verbatim from proposal.md)", ""]
        for block in solution:
            out += block + [""]
        if left_out:
            names_left = "; ".join(left_out)
            out += [f"<!-- subsections of the Technical Solution not copied: {names_left} -->", ""]
            warn(f"subsections of the Technical Solution not copied: {names_left}; add the ones these tasks need with --solution")
        if len(solution_text) > 120:
            warn(f"the solution excerpts are {len(solution_text)} lines; name only the subsections these tasks need with --solution")

    const_path = os.path.join(bdir, "constitution.md")
    greenfield = os.path.exists(const_path) and os.path.exists(os.path.join(bdir, "solution.md"))
    if a.greenfield and not os.path.exists(const_path):
        warn(f"--greenfield: {const_path} not found")
    if a.greenfield and a.no_constitution:
        die_usage = "--greenfield and --no-constitution exclude each other"
        print(f"build-brief: {die_usage}", file=sys.stderr)
        sys.exit(2)
    if not a.no_constitution and (greenfield or (a.greenfield and os.path.exists(const_path))):
        out += ["## Constitution (binding)", ""]
        for sec in constitution_sections(const_path):
            # Demote so each section sits under "## Constitution (binding)".
            h = HEADING_RE.match(sec[0])
            if h and len(h.group(1)) < 3:
                sec = ["###" + " " + h.group(2)] + sec[1:]
            out += sec + [""]

    text = "\n".join(out).rstrip("\n") + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
        warn(f"wrote {a.out} ({text.count(chr(10))} lines)")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
