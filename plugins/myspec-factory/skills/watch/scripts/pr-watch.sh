#!/usr/bin/env bash
# Watch one factory pull request: the agent's new branch for one assignment, the PR, its checks
# and review state. Prints one line when the state changes in a way the manager acts on, nothing
# otherwise: a poll before the PR exists (no branch, a new branch, a new commit on it) and the pending-check
# count moving between non-zero values (pending=14 -> 12) are not changes; pending reaching 0, a new failing check, a new head, a review
# change, draft/ready and merge/close are. Exits when the PR is merged or closed.
#
# Usage: pr-watch.sh <repo-clone-dir> "<title prefix>" [--since <ISO-8601 time>] [--interval <seconds>]
#                    [--reviewer <login>] [--rerequest] [--state <file>] [--parent <pid>]
#                    [--ci-ignored] [--branches] [--registry <file>] [--once [--max-minutes <n>]]
#   <title prefix>  how the PR title starts, e.g. "task 38", "task 30, 31".
#                   Letters, digits, spaces and commas only. A PR matches when its title
#                   starts with the prefix and the next character is not a digit, so
#                   "task 3" never matches "task 30".
#   --interval      seconds between polls (whole number, at least 10; default 90).
#   --since         ignore PRs created before this time. Pass the assignment's `assigned_at`
#                   from the registry so an older PR with the same title (another bundle,
#                   or the PR of a replaced agent session) is never picked up. Also selects the
#                   branches --branches shows before the PR exists: every origin claude/* or factory/* branch
#                   whose tip commit is at or after this time (read with `git fetch` +
#                   `git for-each-ref`), so a watch re-armed after the agent pushed still shows
#                   the agent's branch. Without --since, branches are those that appeared after
#                   the watch started. Once the PR exists, only its head branch is shown (from
#                   the PR, so a deleted branch still shows), not other sessions' branches.
#   --reviewer      the reviewer's GitHub login (the registry's `policy.reviewer`).
#                   approved_head then counts that login's reviews only; default: any reviewer.
#                   `manager` (policy.reviewer when the project has no reviewer) counts as not given,
#                   and --rerequest then does nothing.
#   --ci-ignored    policy.ci is `ignored`: leave GitHub's checks out, so no check ever prints a line.
#                   The line then ends "failing=[] pending=0 ci=ignored".
#   --branches      also print the lines before the PR exists ("no PR yet", with the new branches). Only for
#                   a session without the cloud session tools, where a first push is the only sign of
#                   life. Other agents' branches show up too.
#   --registry      the run's factory-sessions.json. A merge that is already recorded there
#                   (`registry.py set ... pr=<n> status=merged`, or its merge_sha) is the manager's own:
#                   exit without a line. An unrecorded merge is printed one poll later than without this
#                   option, so that a merge the manager is just recording wakes nobody.
#   --once          exit 0 after the first printed change that shows a pull request. Run it as a
#                   background Bash command with `timeout: 7200000`, the longest allowed (a session
#                   may stop it after 30 minutes without one): it wakes the manager once.
#                   With --state <file>, the next run waits for the next change.
#   --max-minutes   with --once: give up after <n> minutes with a "no-change" line (default 110,
#                   so that the line comes before the 2-hour limit of a background command).
#   --rerequest     needs --reviewer. When the reviewer has reviewed an older head of an open,
#                   non-draft PR and has no pending review request, run
#                   `gh pr edit <n> --add-reviewer <reviewer>` once for the current head.
#   --state         keep the last printed state in <file>, so a restarted watch (a Monitor re-armed on
#                   expiry, or team-watch.sh restarted for a new assignment) does not print the
#                   state the manager already saw. Delete the file (or team-watch.sh --fresh) to get
#                   a baseline line again, e.g. after a session restart.
#   --parent        exit when process <pid> is gone (team-watch.sh passes its own pid, so no watch
#                   outlives a stopped Monitor).
#
# Lines:
#   <time> branches=[<branch@sha8 ...>] no PR yet      -- only with --branches
#   <time> branches=[<PR head branch@sha8>] PR #<n> state=<OPEN|MERGED|CLOSED> draft=<bool> head=<sha> review=<decision|NONE> approved_head=<yes|no|none> failing=[<checks>] pending=<n>
#            approved_head: yes = the latest APPROVED review is on the current head; no = that
#            approval is on an older commit (the head changed after it); none = no approval.
#   <time> re-requested review from <reviewer> on <head8>   -- only with --rerequest
#   <time> github-unreachable (<what failed>)   -- two polls in a row failed; the state is UNKNOWN, not empty.
#                                                 Printed once per outage; the next line is a real change only
#   <time> no-change after <n> minutes           -- only with --once; exits 3. Not a result: look at the agent
#   <time> done: PR #<n> state=<MERGED|CLOSED>  -- terminal; exits 0. Not repeated by a --state restart:
#                                                 a terminal state the earlier run printed exits silently
# Works with macOS bash 3.2.
set -uo pipefail
export GIT_TERMINAL_PROMPT=0

dir=${1:?repo clone directory}
prefix=${2:?title prefix, e.g. "task 38"}
shift 2
since=""
interval=90
reviewer=""
rerequest=0
state=""
parent=""
registry=""
branches=0
ci_ignored=0
once=0
max_minutes=110
while [ $# -gt 0 ]; do
  case "$1" in
    --since) since=${2:?--since needs a time}; shift 2 ;;
    --interval) interval=${2:?--interval needs seconds}; shift 2 ;;
    --reviewer) reviewer=${2:?--reviewer needs a login}; shift 2 ;;
    --rerequest) rerequest=1; shift ;;
    --state) state=${2:?--state needs a file}; shift 2 ;;
    --parent) parent=${2:?--parent needs a pid}; shift 2 ;;
    --ci-ignored) ci_ignored=1; shift ;;
    --branches) branches=1; shift ;;
    --registry) registry=${2:?--registry needs a file}; shift 2 ;;
    --once) once=1; shift ;;
    --max-minutes) max_minutes=${2:?--max-minutes needs a number}; shift 2 ;;
    *) echo "unknown argument: $1"; exit 2 ;;
  esac
done

case "$prefix" in
  *[!A-Za-z0-9\ ,]*) echo "title prefix may contain only letters, digits, spaces and commas"; exit 2 ;;
esac
case "$reviewer" in
  *[!A-Za-z0-9_\[\]-]*) echo "reviewer login may contain only letters, digits, '-', '_' and '[]'"; exit 2 ;;
esac
# A malformed interval would make the poll loop spin and burn the GitHub rate limit.
case "$interval" in ''|*[!0-9]*) echo "--interval must be whole seconds"; exit 2 ;; esac
case "$max_minutes" in ''|*[!0-9]*) echo "--max-minutes must be whole minutes"; exit 2 ;; esac
min_interval=${PR_WATCH_MIN_INTERVAL:-10}   # lowered only by the tests
interval=$((10#$interval)) max_minutes=$((10#$max_minutes))   # "08" is eight, not a bad octal number
[ "$interval" -ge "$min_interval" ] || interval=$min_interval
if [ "$reviewer" = manager ]; then
  reviewer=""
  rerequest=0
fi
if [ "$rerequest" = 1 ] && [ -z "$reviewer" ]; then
  echo "--rerequest needs --reviewer"; exit 2
fi

if [ -n "$registry" ]; then
  [ -f "$registry" ] || { echo "no registry at $registry"; exit 2; }
  registry="$(cd "$(dirname "$registry")" && pwd)/$(basename "$registry")"
fi

cd "$dir" || { echo "cannot cd to $dir"; exit 2; }

# --since as Unix seconds (for branch tips) and as UTC "...Z" (for PR createdAt, which
# GitHub reports in that form, so the jq string comparison below is exact).
since_epoch=""
if [ -n "$since" ]; then
  s=$(printf '%s' "$since" | sed -E 's/\.[0-9]+//; s/([+-][0-9][0-9]):([0-9][0-9])$/\1\2/')
  since_epoch=$(date -u -d "$since" +%s 2>/dev/null \
    || date -j -u -f '%Y-%m-%dT%H:%M:%SZ' "$s" +%s 2>/dev/null \
    || date -j -u -f '%Y-%m-%dT%H:%M:%S%z' "$s" +%s 2>/dev/null) \
    || { echo "cannot parse --since $since (use ISO-8601, e.g. 2026-09-19T08:43:27Z)"; exit 2; }
  since=$(date -u -d "@$since_epoch" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -r "$since_epoch" +%Y-%m-%dT%H:%M:%SZ)
fi

list_branches() {
  git ls-remote --heads origin 'claude/*' 'factory/*' 2>/dev/null
}

# Agent branches whose tip commit is at or after --since, as "name@sha8 ...".
branches_since() {
  git fetch --prune -q origin '+refs/heads/claude/*:refs/remotes/origin/claude/*' \
    '+refs/heads/factory/*:refs/remotes/origin/factory/*' 2>/dev/null || return 1
  git for-each-ref --format='%(refname:short) %(committerdate:unix) %(objectname)' \
      refs/remotes/origin/claude refs/remotes/origin/factory 2>/dev/null \
    | awk -v since="$since_epoch" '$2 >= since { sub(/^origin\//, "", $1); printf "%s@%s ", $1, substr($3, 1, 8) }'
}

# Without --since: branches that existed when the watch started are not shown as new.
# Retry the snapshot: an empty baseline would report every existing branch as the agent's.
baseline_names=""
if [ -z "$since" ] && [ "$branches" = 1 ]; then
  baseline=""
  for attempt in 1 2 3 4 5; do
    if baseline=$(list_branches); then break; fi
    echo "$(date -u +%H:%M:%SZ) github-unreachable (git ls-remote at start, attempt $attempt)"
    [ "$attempt" = 5 ] && { echo "cannot read branches; not starting"; exit 2; }
    sleep 10
  done
  baseline_names=" $(printf '%s\n' "$baseline" | awk '{print $2}' | sed 's#refs/heads/##' | tr '\n' ' ') "
fi

# The PR: title starts with the prefix (next character not a digit), created at or
# after --since, open PRs first, then the newest. Fields are separated by \u001f
# (not a tab: bash would merge empty tab-separated fields).
jq_pr='[.[] | select(.title | test("^'"$prefix"'([^0-9]|$)"; "i")) | select("'"$since"'" == "" or .createdAt >= "'"$since"'")]
  | sort_by([(if .state == "OPEN" then 1 else 0 end), .createdAt]) | reverse | .[0] // empty
  | [(.number | tostring), .headRefOid, .state, (.isDraft | tostring),
     (if (.reviewDecision // "") == "" then "NONE" else .reviewDecision end),
     ([.statusCheckRollup[]? | select((.conclusion // .state) as $c | ["FAILURE","TIMED_OUT","ERROR","STARTUP_FAILURE","ACTION_REQUIRED"] | index($c)) | (.name // .context)] | join(",")),
     ([.statusCheckRollup[]? | select(((.status // "COMPLETED") != "COMPLETED") or ((.state // "") as $s | ["PENDING","EXPECTED","QUEUED","IN_PROGRESS"] | index($s)))] | length | tostring),
     .headRefName]
  | join("\u001f")'

repo=""          # owner/name, read once
pr_num="" pr_head="" pr_state="" pr_draft="" pr_branch=""
last_review_commit=""   # commit of --reviewer's latest submitted review
cur=""

# Sets $cur (the status line) and the pr_* fields. Runs in the main shell, not $(...),
# so the fields survive for the re-request step.
snap() {
  local new="" pr sha ref name reviews approved f_review f_fail f_pend
  pr_num="" pr_head="" pr_state="" pr_draft="" pr_branch="" last_review_commit=""
  if [ "$branches" = 0 ]; then
    :   # nothing before the PR is printed, so do not ask for the branches
  elif [ -n "$since" ]; then
    if ! new=$(branches_since); then
      cur="github-unreachable (git fetch)"
      return
    fi
  else
    local out
    if ! out=$(list_branches); then
      cur="github-unreachable (git ls-remote)"
      return
    fi
    while read -r sha ref; do
      [ -z "${ref:-}" ] && continue
      name=${ref#refs/heads/}
      case "$baseline_names" in *" $name "*) continue ;; esac
      new="$new$name@$(printf '%s' "$sha" | cut -c1-8) "
    done <<EOF
$out
EOF
  fi
  if ! pr=$(gh pr list --state all --limit 30 --search "$prefix in:title" \
      --json number,title,state,isDraft,createdAt,headRefOid,headRefName,reviewDecision,statusCheckRollup --jq "$jq_pr" 2>/dev/null); then
    cur="github-unreachable (gh pr list)"
    return
  fi
  if [ -z "$pr" ]; then
    cur="branches=[${new% }] no PR yet"
    return
  fi
  IFS=$'\037' read -r pr_num pr_head pr_state pr_draft f_review f_fail f_pend pr_branch <<EOF
$pr
EOF
  if [ -z "$repo" ] && ! repo=$(gh repo view --json nameWithOwner --jq .nameWithOwner 2>/dev/null); then
    repo=""
    cur="github-unreachable (gh repo view)"
    return
  fi
  # One line per submitted review, oldest first: "<login> <STATE> <commit>".
  if ! reviews=$(gh api --paginate "repos/$repo/pulls/$pr_num/reviews?per_page=100" \
      --jq '.[] | "\(.user.login) \(.state) \(.commit_id)"' 2>/dev/null); then
    cur="github-unreachable (gh api reviews)"
    return
  fi
  approved=$(printf '%s\n' "$reviews" | awk -v who="$reviewer" -v head="$pr_head" '
    NF == 3 && (who == "" || tolower($1) == tolower(who)) && $2 == "APPROVED" { last = $3 }
    END { print (last == "" ? "none" : (last == head ? "yes" : "no")) }')
  if [ -n "$reviewer" ]; then
    last_review_commit=$(printf '%s\n' "$reviews" | awk -v who="$reviewer" '
      NF == 3 && tolower($1) == tolower(who) && $2 != "PENDING" { c = $3 } END { print c }')
  fi
  local ci=""
  if [ "$ci_ignored" = 1 ]; then f_fail="" f_pend=0 ci=" ci=ignored"; fi
  # With a PR, show only its head branch: other claude/* branches belong to other sessions.
  new="$pr_branch@$(printf '%s' "$pr_head" | cut -c1-8) "
  cur="branches=[${new% }] PR #$pr_num state=$pr_state draft=$pr_draft head=$(printf '%s' "$pr_head" | cut -c1-8) review=$f_review approved_head=$approved failing=[$f_fail] pending=$f_pend$ci"
}

# --rerequest: once per head, when the reviewer reviewed an older head and has no
# pending request. Prints a line only when something happened or failed.
rerequested_head=""
rr_msg=""
rerequest_review() {
  local requested msg=""
  [ "$rerequest" = 1 ] || return 0
  [ "$pr_state" = "OPEN" ] && [ "$pr_draft" = "false" ] || return 0
  [ -n "$pr_head" ] && [ -n "$last_review_commit" ] || return 0
  [ "$last_review_commit" != "$pr_head" ] && [ "$rerequested_head" != "$pr_head" ] || return 0
  if ! requested=$(gh pr view "$pr_num" --json reviewRequests \
      --jq '[.reviewRequests[] | (.login // .slug // .name // "")] | join(" ")' 2>/dev/null); then
    msg="github-unreachable (gh pr view reviewRequests)"
  else
    case " $(printf '%s' "$requested" | tr 'A-Z' 'a-z') " in
      *" $(printf '%s' "$reviewer" | tr 'A-Z' 'a-z') "*) rerequested_head=$pr_head; return 0 ;;
    esac
    if gh pr edit "$pr_num" --add-reviewer "$reviewer" >/dev/null 2>&1; then
      rerequested_head=$pr_head
      msg="re-requested review from $reviewer on $(printf '%s' "$pr_head" | cut -c1-8)"
    else
      msg="github-unreachable (gh pr edit --add-reviewer $reviewer)"
    fi
  fi
  # A failure is retried on the next poll but printed only once in a row.
  if [ "$msg" != "$rr_msg" ]; then
    echo "$(date -u +%H:%M:%SZ) $msg"
  fi
  case "$msg" in re-requested*) rr_msg="" ;; *) rr_msg=$msg ;; esac
}

# True when the registry already records this PR as merged: the manager merged it and knows.
merge_recorded() {
  [ -n "$registry" ] && python3 - "$registry" "$pr_num" <<'PY' 2>/dev/null
import json, sys
with open(sys.argv[1], encoding="utf-8") as f:
    team = json.load(f).get("team") or []
sys.exit(0 if any(s.get("pr") == int(sys.argv[2]) and (s.get("status") == "merged" or s.get("merge_sha"))
                  for e in team for s in e.get("assignments") or []) else 1)
PY
}

# The change key: the line without branch tip shas (head= keeps the PR's head) and with the
# pending count reduced to 0 or >0, so a shrinking count of running checks wakes nobody.
key_of() {
  printf '%s' "$1" | sed -E 's/@[0-9a-f]{8}//g; s/ pending=[1-9][0-9]*$/ pending=>0/'
}

# prev is the key of the last GOOD state printed (or saved by an earlier run with --state).
# A failed poll never replaces it, so recovering from a GitHub blip re-prints nothing unless
# the state really changed. Failures print once, at the second in a row.
prev=""
if [ -n "$state" ] && [ -f "$state" ]; then
  prev=$(cat "$state" 2>/dev/null) || prev=""
fi
fails=0
merge_held=0
printed_terminal=0
started=$(date +%s)
while true; do
  if [ -n "$parent" ] && ! kill -0 "$parent" 2>/dev/null; then exit 0; fi
  snap
  case "$cur" in
    github-unreachable*)
      fails=$((fails + 1))
      [ "$fails" = 2 ] && echo "$(date -u +%H:%M:%SZ) $cur" ;;
    *)
      fails=0
      key=$(key_of "$cur")
      quiet=0
      if [ -z "$pr_num" ]; then
        [ "$branches" = 1 ] || quiet=1
      elif [ "$pr_state" = MERGED ] && [ -n "$registry" ] && [ "$key" != "$prev" ]; then
        if merge_recorded; then
          [ -n "$state" ] && printf '%s' "$key" > "$state" 2>/dev/null
          exit 0
        fi
        # Not recorded: someone else merged it, or the manager is about to record it. Give it one poll.
        [ "$merge_held" = 0 ] && merge_held=1 && quiet=2
      fi
      if [ "$quiet" != 0 ]; then
        printed_terminal=0
      elif [ "$key" != "$prev" ]; then
        echo "$(date -u +%H:%M:%SZ) $cur"
        prev="$key"
        printed_terminal=1
        [ -n "$state" ] && printf '%s' "$key" > "$state" 2>/dev/null
      else
        printed_terminal=0
      fi
      case "$cur" in
        *" state=MERGED "*|*" state=CLOSED "*)
          if [ "$quiet" != 2 ]; then
            # A terminal state already printed by an earlier run (read from --state) ends silently.
            [ "$printed_terminal" = 1 ] && \
              echo "$(date -u +%H:%M:%SZ) done: $(printf '%s' "$cur" | grep -oE 'PR #[0-9]+ state=(MERGED|CLOSED)')"
            exit 0
          fi ;;
        *) rerequest_review ;;
      esac
      # printed_terminal is 1 when this poll printed its line, whatever the state.
      if [ "$once" = 1 ] && [ "$printed_terminal" = 1 ] && [ -n "$pr_num" ]; then exit 0; fi ;;
  esac
  if [ "$once" = 1 ] && [ $(($(date +%s) - started)) -ge $((max_minutes * 60)) ]; then
    echo "$(date -u +%H:%M:%SZ) no-change after $max_minutes minutes"
    exit 3
  fi
  if [ -n "$parent" ]; then
    waited=0
    while [ "$waited" -lt "$interval" ]; do
      kill -0 "$parent" 2>/dev/null || exit 0
      step=$((interval - waited)); [ "$step" -gt 5 ] && step=5
      sleep "$step"; waited=$((waited + step))
    done
  else
    sleep "$interval"
  fi
done
