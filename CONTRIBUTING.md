# Adding a mod

## What can be listed

- **Your own work**, or work that you have its makers' permission to share.
- **None of a game's own files.** Leave out everything that you didn't change: players use that from their own copy. No disc images, no programs.
- A zip of up to 500 MB that SSX Universe takes, with a `mod.json` that has an `author` and a `version`.
- Fit for a game's page that everybody can see.

## How

1. **Make a repo on GitHub** for your mod, if it has none, and a [release](https://docs.github.com/en/repositories/releasing-projects-on-github/managing-releases-in-a-repository) in it with the zip attached. Give every version a release of its own, and don't exchange the zip of one that is listed.
2. **Copy the address of the zip** in that release. It looks like
   `https://github.com/you/your-mod/releases/download/v1.0/your-mod.zip`
3. **Tell us**, whichever is easier:
   - [Suggest it](../../issues/new/choose) with that address, and somebody adds it for you.
   - Or open a pull request with one new file in `mods/`. Its name is your mod's id with `.json`, and at first it only needs this:

     ```json
     { "download": "https://github.com/you/your-mod/releases/download/v1.0/your-mod.zip" }
     ```

     The check then says what belongs in the file. Copy that in. With Python you can have it written for you: `python tools/mods.py add <address>`.

Somebody looks at every mod before it is listed. The website shows it a few minutes after that.

## A new version

The same again, with the new release's address. The id stays the same.

## Taking a mod off

Open an issue or a pull request that deletes its file. The website follows within minutes.
