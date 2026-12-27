#!/bin/sh
# worktree_audit.sh — read-only audit of every git worktree.
#
# Lists each worktree with its branch, whether it has uncommitted
# changes, and whether its branch tip is an ancestor of origin/main
# (via `git merge-base --is-ancestor`). Prints a table with a
# SAFE/DIRTY/UNMERGED status column.
#
# Read-only: runs only git read commands (worktree list, status,
# rev-parse, merge-base). Never deletes or modifies anything.
set -eu

if ! git rev-parse --show-toplevel >/dev/null 2>&1; then
    echo "error: not inside a git repository" >&2
    exit 1
fi

MAIN_REF="origin/main"
if git rev-parse --verify --quiet "$MAIN_REF" >/dev/null 2>&1; then
    HAVE_MAIN=1
else
    HAVE_MAIN=0
fi

# report_one <worktree-path> <branch-display>
report_one() {
    wt_path=$1
    wt_branch=$2
    [ -n "$wt_branch" ] || wt_branch="(detached)"

    if [ -n "$(git -C "$wt_path" status --porcelain 2>/dev/null)" ]; then
        dirty="yes"
    else
        dirty="no"
    fi

    tip=$(git -C "$wt_path" rev-parse HEAD 2>/dev/null || true)
    if [ "$HAVE_MAIN" -eq 1 ] && [ -n "$tip" ] \
        && git merge-base --is-ancestor "$tip" "$MAIN_REF" 2>/dev/null; then
        ancestor="yes"
    else
        ancestor="no"
    fi

    if [ "$dirty" = "yes" ]; then
        status="DIRTY"
    elif [ "$ancestor" = "yes" ]; then
        status="SAFE"
    else
        status="UNMERGED"
    fi

    printf '%-40s %-24s %-6s %-9s %-8s\n' \
        "$wt_path" "$wt_branch" "$dirty" "$ancestor" "$status"
}

printf '%-40s %-24s %-6s %-9s %-8s\n' \
    "WORKTREE" "BRANCH" "DIRTY" "ANCESTOR" "STATUS"

wt=""
branch=""
# Read via a temp file (not a pipe) so the while loop runs in the
# current shell and no trailing entry is lost to a subshell.
tmp_list=$(mktemp)
trap 'rm -f "$tmp_list"' EXIT INT HUP TERM
git worktree list --porcelain > "$tmp_list"
while IFS= read -r line; do
    case "$line" in
        worktree\ *)
            if [ -n "$wt" ]; then
                report_one "$wt" "$branch"
            fi
            wt=${line#worktree }
            # Porcelain quotes paths containing spaces: strip them.
            case "$wt" in
                '"*"') wt=$(printf '%s' "$wt" | sed 's/^"//; s/"$//') ;;
            esac
            branch=""
            ;;
        branch\ *)
            ref=${line#branch }
            case "$ref" in
                refs/heads/*) branch=${ref#refs/heads/} ;;
                *) branch=$ref ;;
            esac
            ;;
        detached)
            branch="(detached)"
            ;;
        bare)
            branch="(bare)"
            ;;
        "")
            if [ -n "$wt" ]; then
                report_one "$wt" "$branch"
                wt=""
                branch=""
            fi
            ;;
    esac
done < "$tmp_list"
# Flush a trailing entry when output lacks a final blank line.
if [ -n "$wt" ]; then
    report_one "$wt" "$branch"
fi
rm -f "$tmp_list"
trap - EXIT INT HUP TERM
