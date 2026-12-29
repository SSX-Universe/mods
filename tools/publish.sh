#!/bin/sh
# Puts the whole list on a branch of its own, "list", with nothing else in it: publish.sh <address of the repo>
set -eu
out=$(mktemp -d)
python3 "$(dirname "$0")/mods.py" list "$out/mods.json"
cd "$out"
git init -q -b list
git add mods.json
git -c user.name="Mod list" -c user.email="noreply@github.com" commit -q -m "The list of mods"
git push -q --force "$1" list
