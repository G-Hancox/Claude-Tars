#!/bin/sh
# Bring TARS's code up to date from GitHub, and repair it if a power cut damaged it.
# The service runs this (as the pi user) each time TARS starts, from a copy setup-system.sh
# keeps at /usr/local/lib/claude-tars/, so it still runs if the repo's own copy is damaged.
#   sh update-code.sh /home/pi/Claude-Tars
# A power cut in the middle of an update leaves files empty (Dec 26 and Dec 28): git then can't
# read the code, every pull fails, and he's stuck on old code. When that's found, a fresh copy
# is cloned, the files only the Pi has (tars.json and the like) are carried over, and the
# damaged folder is kept beside it as <repo>.broken (the one before that is removed).
REPO="${1:-$HOME/Claude-Tars}"
URL_DEFAULT="https://github.com/G-Hancox/Claude-Tars.git"
NOTE="$HOME/.claude_tars_update_note"
[ -d "$REPO" ] || exit 0
cd "$REPO" || exit 0

healthy() {
  [ -s VERSION ] || return 1
  git rev-parse -q --verify 'HEAD^{commit}' >/dev/null 2>&1 || return 1
  [ -z "$(find .git/objects -type f -size 0 2>/dev/null | head -1)" ] || return 1
  timeout 60 git fsck --connectivity-only --no-dangling >/dev/null 2>&1 || return 1
  return 0
}

if healthy || { git checkout -q -- VERSION 2>/dev/null && healthy; }; then
  timeout 30 git pull --ff-only -q 2>/dev/null
  # a tracked file left empty by a power cut, while git itself is fine: put it back
  git diff --name-only 2>/dev/null | while read -r f; do
    [ -f "$f" ] && [ ! -s "$f" ] && git checkout -q -- "$f" && echo "update: restored empty $f"
  done
  sync
  exit 0
fi

echo "update: the code folder is damaged; cloning a fresh copy"
URL="$(git config --get remote.origin.url 2>/dev/null)"; [ -n "$URL" ] || URL="$URL_DEFAULT"
FRESH="$REPO.fresh"
rm -rf "$FRESH"
timeout 180 git clone -q "$URL" "$FRESH" 2>/dev/null || timeout 180 git clone -q "$URL_DEFAULT" "$FRESH" || {
  rm -rf "$FRESH"; echo "update: couldn't clone (no internet?), starting with what's here"; exit 0; }
[ -s "$FRESH/VERSION" ] || { rm -rf "$FRESH"; echo "update: the fresh copy looks wrong, keeping what's here"; exit 0; }
# carry over what only the Pi has (tars.json, voices...), never git's own damaged files,
# never overwriting the fresh code, and not empty files the power cut left
( cd "$REPO" && find . -path ./.git -prune -o -type f -size +0 -print ) | while read -r f; do
  [ -e "$FRESH/$f" ] && continue
  mkdir -p "$FRESH/$(dirname "$f")" && cp -p "$f" "$FRESH/$f"
done
EMPTY="$( cd "$REPO" && find . -path ./.git -prune -o -type f -size 0 -print | head -20 | tr '\n' ' ')"
rm -rf "$REPO.broken"
mv "$REPO" "$REPO.broken" && mv "$FRESH" "$REPO"
[ -f "$REPO/pi/tars.json" ] || cp "$REPO/pi/tars.example.json" "$REPO/pi/tars.json"
sync
printf '%s\n' "Repaired my code folder at $(date '+%b %d %H:%M'): a power cut had damaged it, so a fresh copy came from GitHub. Files only the Pi had were carried over; the damaged folder is kept at $REPO.broken.${EMPTY:+ Left empty by the power cut (not carried over): $EMPTY}" > "$NOTE"
echo "update: repaired; old folder kept at $REPO.broken"
