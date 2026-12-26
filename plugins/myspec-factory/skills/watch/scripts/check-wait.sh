#!/usr/bin/env bash
# Wait for a checker session's result on one pull request head (the integrate skill, section 2c).
# Run it as a background Bash command with `timeout: 7200000` (a session may stop it after 30 minutes without one):
# it wakes the manager once, when the result is there.
#
# Usage: check-wait.sh <repo-clone-dir> <pr-number> <head-sha> [--kind check|review] [--since <time>]
#                      [--interval <seconds>] [--max-minutes <n>]
#   <head-sha>      the full 40-character sha the checker was told to check.
#   --kind          check (default) waits for "## Independent check", review for a cloud or local reviewer's
#                   "## Independent review" (the integrate skill's references/review.md), which has no full check.
#   --since         ignore results posted before this time (UTC, like 2026-12-24T08:43:27Z). Pass the
#                   time the checker was started, so an earlier result for the same head does not count.
#   --interval      seconds between polls (whole number, at least 10; default 60).
#   --max-minutes   give up after <n> minutes (default 90).
#
# A result is a pull request comment by the owner, a member or a collaborator whose first line is
# "## Independent check" and that has the lines "- Head: <head-sha>" and "- Verdict: pass",
# "- Verdict: fail" or "- Verdict: unfinished" (something it had to check did not get done). Comments about
# another head, or by anyone else, are ignored. The newest wins. A pass also needs the line
# "- Full check: <command> -> exit 0, ...": with another exit code, or without that line, it proves nothing yet.
#
# Lines and exit codes:
# With --since, "minutes=<m>" before the url says how long the result took: record it as `last:` in
# .specs/check-sessions.md, because the next check's time limit comes from it.
#   <time> check PR #<n> <head8> verdict=pass [minutes=<m>] <comment url>   exit 0
#   <time> check PR #<n> <head8> verdict=pass full-check=not-clean <comment url>   exit 3: not a pass yet
#   <time> check PR #<n> <head8> verdict=fail <comment url>   exit 1
#   <time> check PR #<n> <head8> verdict=unfinished <comment url>   exit 3: no result, not a pass
#   <time> github-unreachable (gh pr view)                     printed once per outage; keeps polling
#   <time> check-wait-timeout after <n> minutes                exit 3: no result, not a pass
# Works with macOS bash 3.2.
set -uo pipefail

dir=${1:?repo clone directory}
pr=${2:?pull request number}
head=${3:?full head sha}
shift 3
since=""
interval=60
kind=check
max_minutes=90
while [ $# -gt 0 ]; do
  case "$1" in
    --since) since=${2:?--since needs a time}; shift 2 ;;
    --kind) kind=${2:?--kind needs check or review}; shift 2 ;;
    --interval) interval=${2:?--interval needs seconds}; shift 2 ;;
    --max-minutes) max_minutes=${2:?--max-minutes needs a number}; shift 2 ;;
    *) echo "unknown argument: $1"; exit 2 ;;
  esac
done
case "$kind" in check|review) ;; *) echo "--kind must be check or review"; exit 2 ;; esac
case "$pr" in ''|*[!0-9]*) echo "pull request must be a number"; exit 2 ;; esac
case "$head" in *[!0-9a-f]*) echo "head must be a full lowercase sha"; exit 2 ;; esac
[ "${#head}" = 40 ] || { echo "head must be a full 40-character sha"; exit 2; }
case "$since" in
  ''|[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z) ;;
  *) echo "--since must be UTC, like 2026-12-24T08:43:27Z"; exit 2 ;;
esac
case "$interval" in ''|*[!0-9]*) echo "--interval must be whole seconds"; exit 2 ;; esac
case "$max_minutes" in ''|*[!0-9]*) echo "--max-minutes must be whole minutes"; exit 2 ;; esac
min_interval=${PR_WATCH_MIN_INTERVAL:-10}   # lowered only by the tests
interval=$((10#$interval)) max_minutes=$((10#$max_minutes))   # "08" is eight, not a bad octal number
[ "$interval" -ge "$min_interval" ] || interval=$min_interval
cd "$dir" || { echo "cannot cd to $dir"; exit 2; }

jq_check='[.comments[]
  | select(.authorAssociation as $a | ["OWNER","MEMBER","COLLABORATOR"] | index($a))
  | select(.createdAt >= "'"$since"'")
  | (.body | split("\n") | map(sub("\\s+$"; ""))) as $l
  | select($l[0] == "## Independent '"$kind"'" and ($l | index("- Head: '"$head"'")) != null)
  | {v: (if ($l | index("- Verdict: fail")) then "fail" elif ($l | index("- Verdict: pass")) then (if "'"$kind"'" == "review" or any($l[]; test("^- Full check: .*(->|→) exit 0([^0-9]|$)")) then "pass" else "pass full-check=not-clean" end) elif ($l | index("- Verdict: unfinished")) then "unfinished" else "" end), url, createdAt}
  | select(.v != "")] | sort_by(.createdAt) | last // empty
  | "\(.v)" + (if "'"$since"'" == "" then "" else " minutes=\(((.createdAt | fromdateiso8601) - ("'"$since"'" | fromdateiso8601)) / 60 | floor)" end) + " \(.url)"'

started=$(date +%s)
fails=0
while true; do
  if out=$(gh pr view "$pr" --json comments --jq "$jq_check" 2>/dev/null); then
    fails=0
    if [ -n "$out" ]; then
      echo "$(date -u +%H:%M:%SZ) $kind PR #$pr $(printf '%s' "$head" | cut -c1-8) verdict=$out"
      case "$out" in "pass full-check="*|unfinished*) exit 3 ;; pass*) exit 0 ;; *) exit 1 ;; esac
    fi
  else
    fails=$((fails + 1))
    [ "$fails" = 2 ] && echo "$(date -u +%H:%M:%SZ) github-unreachable (gh pr view)"
  fi
  if [ $(($(date +%s) - started)) -ge $((max_minutes * 60)) ]; then
    echo "$(date -u +%H:%M:%SZ) check-wait-timeout after $max_minutes minutes"
    exit 3
  fi
  sleep "$interval"
done
