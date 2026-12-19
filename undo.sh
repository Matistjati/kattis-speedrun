#!/usr/bin/env bash
# Undoes changes that are live, and deploys. Nothing is lost: an undo is a commit too, so
# undoing that brings the change back. Run it on the laptop, from anywhere.
#
#   ./undo.sh                  what was changed on 19 December 2026 while nobody was watching
#   ./undo.sh all              undo all of it
#   ./undo.sh COMMIT...        undo just these
set -euo pipefail
cd "$(dirname "$0")"

range=before-away-2026-12-19..after-away-2026-12-19
if [ $# = 0 ]; then
    git log --format='%h  %s' "$range" -- . ':!undo.sh'
    exit
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
    echo "There are uncommitted changes; commit or stash them first."
    exit 1
fi
git pull -q --ff-only origin master

# Whether a commit was undone already, and that wasn't undone in turn.
undone() {
    local by
    by=$(git log -1 --format=%H --grep="This reverts commit $1" "$1..HEAD")
    [ -n "$by" ] && ! undone "$by"
}
if [ "$1" = all ]; then
    commits=()
    for commit in $(git rev-list "$range" -- . ':!undo.sh'); do   # newest first
        undone "$commit" || commits+=("$commit")
    done
    if [ ${#commits[@]} = 0 ]; then echo "All of it is undone already."; exit; fi
else
    commits=("$@")
fi
if ! git revert --no-edit "${commits[@]}"; then
    git revert --abort
    echo "Something later builds on it, so nothing was undone."
    exit 1
fi
git push origin master
ssh -A webmaster@37.152.61.245 'cd ~/dev/kattis-speedrun && ./deploy.sh'
