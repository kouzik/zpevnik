#!/bin/sh
# Pošle do kolegova repa (remote "upstream") jen písničky: songs/, seznamy/, images/.
# Aplikace (web-app/, scripts/, ...) zůstává jen v tvém repu (remote "origin").
#
#   scripts/push_songs_upstream.sh            # připraví větev a ukáže, co se pošle
#   scripts/push_songs_upstream.sh --push     # pushne větev do upstream a otevře PR (gh)
#
# Postup: vezme upstream/main, přenese na něj rozdíl songs/ seznamy/ images/ oproti
# tvé větvi main a uloží to jako jeden commit do větve songs/RRRR-MM-DD.
set -eu
cd "$(dirname "$0")/.."

PATHS="songs seznamy images"
SRC=main

if [ -n "$(git status --porcelain -- $PATHS)" ]; then
    echo "V songs/ seznamy/ images/ jsou necommitnuté změny – nejdřív je commitni do $SRC." >&2
    exit 1
fi

git fetch -q upstream
# kolegovy nové písničky musí být nejdřív u tebe, jinak by je rozdíl smazal
if ! git merge-base --is-ancestor upstream/main "$SRC"; then
    echo "upstream/main obsahuje commity, které v $SRC nemáš. Nejdřív:" >&2
    echo "  git checkout $SRC && git merge upstream/main && git push origin $SRC" >&2
    exit 1
fi

if git diff --quiet upstream/main "$SRC" -- $PATHS; then
    echo "Žádné nové písničky oproti upstream/main."
    exit 0
fi

echo "Pošle se:"
git diff --stat upstream/main "$SRC" -- $PATHS

branch="songs/$(date +%Y-%m-%d)"
wt=$(mktemp -d)
trap 'git worktree remove --force "$wt" >/dev/null 2>&1 || true' EXIT
git worktree add -q -B "$branch" "$wt" upstream/main
git diff --binary upstream/main "$SRC" -- $PATHS | git -C "$wt" apply --index
git -C "$wt" commit -q -m "Nové písničky ($(date +%Y-%m-%d))"
echo "Připraveno ve větvi $branch."

if [ "${1:-}" = "--push" ]; then
    git push -u upstream "$branch"
    gh pr create --repo sanovada/Zpevnik --base main --head "$branch" \
        --title "Nové písničky ($(date +%Y-%m-%d))" --body "Písničky ze zpěvníku kouzik/zpevnik."
else
    echo "Odeslat: scripts/push_songs_upstream.sh --push"
fi
