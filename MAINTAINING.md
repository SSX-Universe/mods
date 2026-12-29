# For those who approve mods

**From an issue:** `python tools/mods.py add <address>`, look at what it says, then commit the new file in a pull request or on `main`.

**From a pull request:** the check has to be green. It has downloaded the zip and compared everything with it. What it can't judge is yours to look at:

- Do its lines "Look at this" have a good answer? It names whole game archives, and mods that suddenly come from another account.
- Is it the author's own to share? Are a game's own files in it?
- Open the zip, and try the mod.
- Does the pull request change anything outside `mods/`? Read that very closely, above all `tools/` and `.github/`: what is there runs with the right to write to this repo once it is on `main`.

**Taking one off quickly:** delete its file in `mods/` on GitHub's website and commit to `main`. The website follows within about ten minutes. What people have downloaded they keep.

**How it gets to the website:** each change on `main` writes the whole list as `mods.json` to the branch `list`. The server asks for that file every few minutes and keeps its last good one if anything is wrong. Never edit that branch.

Once a week every mod is downloaded again. When a file is gone or was exchanged, that run fails and GitHub sends a mail. GitHub switches such runs off when nothing was changed here for 60 days; the page **Actions** then has a button to switch them on again.

## Settings of the repo, once

- **Settings > Rules:** `main` only through pull requests, with the check `check` passed, and no force pushes. Put yourself on its bypass list, for taking a mod off quickly. Not for the branch `list`, which is written anew each time.
- **Settings > Actions > General:** approval needed for everybody from outside before their pull request runs anything.
