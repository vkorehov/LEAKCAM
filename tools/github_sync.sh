#!/bin/bash
# Push Gitea's main to GitHub without the ML data folders (ml/*/output/).
#
#   tools/github_sync.sh [SOURCE_REF]      default origin/main; DRY=1 rebuilds without pushing
#
# Why: GitHub refuses a push whose commits point at LFS objects it does not hold (GH008), and the ML data
# (~70k LFS files under ml/step2-change-synthetic/output/) stays on Gitea only (2026-12-02).
# How: every commit after BASE (GitHub's head before the data went in) is rebuilt with the same tree minus
# ml/*/output/, the same author, committer, dates and message, and parents mapped the same way. The rebuild is
# deterministic, so each run reproduces the commits already on GitHub and the push is a plain fast-forward.
# GitHub's commit IDs after BASE differ from Gitea's; Gitea is the full copy. Runs without the PC as long as the
# local clone has the commits (git fetch origin first when the PC is up).
# ml/ left the tree on 2026-12-14 (its own repository leakcam-ml, Gitea only), but the commits between BASE and that
# day still hold it, so this rebuild stays the only way to GitHub.
set -euo pipefail
BASE=9a66290daf33d64487c3e7924c43e91f853457fe
SRC=$(git rev-parse --verify "${1:-origin/main}^{commit}")
git merge-base --is-ancestor "$BASE" "$SRC" || { echo "BASE is not an ancestor of $SRC" >&2; exit 1; }

idx=$(mktemp); trap 'rm -f "$idx"' EXIT
declare -A map
new=$BASE
while read -r c parents; do
    GIT_INDEX_FILE=$idx git read-tree "$c"
    GIT_INDEX_FILE=$idx git rm -r -q --cached --ignore-unmatch -- ':(glob)ml/*/output/**'
    tree=$(GIT_INDEX_FILE=$idx git write-tree)
    args=()
    for p in $parents; do args+=(-p "${map[$p]:-$p}"); done
    { IFS= read -r an; IFS= read -r ae; IFS= read -r ad; IFS= read -r cn; IFS= read -r ce; IFS= read -r cd; } \
        < <(git log -1 --date=raw --format='%an%n%ae%n%ad%n%cn%n%ce%n%cd' "$c")
    new=$(git cat-file commit "$c" | sed '1,/^$/d' \
          | GIT_AUTHOR_NAME=$an GIT_AUTHOR_EMAIL=$ae GIT_AUTHOR_DATE=$ad \
            GIT_COMMITTER_NAME=$cn GIT_COMMITTER_EMAIL=$ce GIT_COMMITTER_DATE=$cd \
            git commit-tree --no-gpg-sign "$tree" "${args[@]}")
    map[$c]=$new
done < <(git rev-list --reverse --topo-order --parents "$BASE..$SRC")

echo "$SRC -> $new"
[ "${DRY:-}" ] || git push github "$new:refs/heads/main"
