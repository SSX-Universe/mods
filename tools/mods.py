#!/usr/bin/env python3
"""Checks the mods of this list, and makes the list that the website reads. Needs Python 3.11 or newer and nothing else.

  python tools/mods.py add <download address>   downloads a mod, checks it and writes its file in mods/
  python tools/mods.py check [mods/<id>.json]   downloads mods again and compares them; without a name, all of them
  python tools/mods.py changed                  the same for what the last commit changed (GitHub does this for a pull request)
  python tools/mods.py list <file>              writes the whole list into one file, without downloading anything
"""
import datetime
import hashlib
import json
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
import zipfile
from pathlib import Path

MODS = Path(__file__).resolve().parent.parent / "mods"

GAMES = {"ssx": "SSX", "tricky": "SSX Tricky", "ssx3": "SSX 3", "ontour": "SSX On Tour", "blur": "SSX Blur", "ssx2012": "SSX (2012)"}
TYPES = {"outfit", "board", "music", "level", "texture", "other"}

# Only a release: what is in one has an address of its own for every version.
ADDRESS = re.compile(r"https://github\.com/[A-Za-z0-9-]{1,39}/[A-Za-z0-9_.-]{1,100}/releases/download/[A-Za-z0-9_.+-]{1,100}/[A-Za-z0-9_.+-]{1,150}\.zip")
ID = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*(\.[a-z0-9]+(-[a-z0-9]+)*)+")
DEVICES = {"con", "prn", "aux", "nul", *(f"{d}{n}" for d in ("com", "lpt") for n in range(10))}

LARGEST_ZIP = 500 << 20
LARGEST_UNPACKED = 4 << 30
MOST_FILES = 20_000
LARGEST_JSON = 64 << 10
LARGEST_LIST = 1 << 20  # the server takes no more, nor more mods than this
MOST_MODS = 3000

# The launcher never uses the first kind, and a mod has no use for the others.
PROGRAMS = (".exe", ".dll", ".com", ".scr", ".bat", ".cmd", ".ps1", ".vbs", ".msi", ".lnk", ".so", ".dylib", ".js", ".jar", ".hta", ".reg")
DISCS = (".iso", ".bin", ".cue", ".chd", ".cso", ".elf", ".irx", ".gcm", ".wbfs", ".rvz")
ARCHIVES = (".zip", ".7z", ".rar", ".gz", ".xz", ".tar")
WHOLE = (".big", ".mus", ".mpf", ".pss", ".bnk", ".ssb")


class Refused(Exception):
    pass


def one_line(value, name, longest, needed=False):
    if value is None and not needed:
        return ""
    if not isinstance(value, str):
        raise Refused(f"{name} in mod.json has to be a text")
    text = " ".join(value.split())
    if any(unicodedata.category(c) in ("Cc", "Cf", "Co", "Cs") for c in text):
        raise Refused(f"{name} in mod.json has letters in it that can't be seen")
    if needed and not text:
        raise Refused(f"mod.json needs a {name}")
    if len(text) > longest:
        raise Refused(f"{name} in mod.json is longer than {longest} letters")
    return text


def read_json(raw):
    """As the launcher does: a comma after the last item does no harm."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refused("mod.json isn't UTF-8 text")
    text = re.sub(r'("(?:[^"\\]|\\.)*")|,(\s*[}\]])', lambda m: m.group(1) or m.group(2), text)
    try:
        found = json.loads(text)
    except (ValueError, RecursionError) as why:
        raise Refused(f"mod.json can't be read: {why}")
    if not isinstance(found, dict):
        raise Refused("mod.json has to be an object: { ... }")
    return found


def look_into(path):
    """What a mod says about itself, and what whoever approves it should look at. Refuses what the launcher would."""
    notes = []
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, NotImplementedError, ValueError, OSError):
        raise Refused("this isn't a zip file")
    with z:
        entries = z.infolist()
        if len(entries) > MOST_FILES:
            raise Refused(f"there are more than {MOST_FILES} files in it")
        seen = set()
        for e in entries:
            name = e.filename
            low = name.lower()
            parts = name.rstrip("/").split("/")
            if e.flag_bits & 1:
                raise Refused("it is encrypted")
            if "\\" in e.orig_filename or ":" in name or name.startswith("/") or any(p in ("", ".", "..") for p in parts):
                raise Refused(f"{name!r} leads out of the mod")
            if e.create_system == 3 and stat.S_ISLNK(e.external_attr >> 16):
                raise Refused(f"{name!r} is a link")
            if low in seen:
                raise Refused(f"{name!r} is in it twice")
            seen.add(low)
            if low.endswith(PROGRAMS):
                raise Refused(f"{name!r} is a program")
            if low.endswith(DISCS):
                raise Refused(f"{name!r} looks like a disc or a game's program")
            if low.endswith(ARCHIVES):
                raise Refused(f"{name!r} is an archive, which can't be looked into")

        files = [e for e in entries if not e.is_dir()]
        top = ""
        if "mod.json" not in seen:
            first = {e.filename.split("/")[0] for e in files if "/" in e.filename}
            if len(first) == 1 and all("/" in e.filename for e in files):
                top = first.pop() + "/"
        details = next((e for e in files if e.filename.lower() == top.lower() + "mod.json"), None)
        if details is None:
            raise Refused("there is no mod.json at its top" + (" (mods for SSX Mod Manager have to be converted by SSX Universe first)" if "modinfo.json" in seen else ""))
        if details.file_size > LARGEST_JSON:
            raise Refused("mod.json is larger than 64 KB")

        # Counted as it comes out, not as the zip says.
        unpacked = 0
        text = b""
        for e in files:
            try:
                with z.open(e) as f:
                    while piece := f.read(1 << 20):
                        unpacked += len(piece)
                        if unpacked > LARGEST_UNPACKED:
                            raise Refused("more than 4 GB come out of it")
                        if e is details:
                            text += piece
                            if len(text) > LARGEST_JSON:
                                raise Refused("mod.json is larger than 64 KB")
            except (zipfile.BadZipFile, NotImplementedError, EOFError, OSError, RuntimeError, ValueError) as why:
                raise Refused(f"{e.filename!r} in it is damaged: {why}")
            except Exception as why:  # zlib, lzma and bz2 have errors of their own
                if isinstance(why, Refused):
                    raise
                raise Refused(f"{e.filename!r} in it is damaged: {why}")

        within = [e.filename[len(top):].lower() for e in files]
        used = [n for n in within if n.startswith(("files/", "outfits/", "boards/"))]
        if not used:
            raise Refused("it changes nothing: there is no files, Outfits or Boards folder with something in it")
        whole = [n for n in used if n.endswith(WHOLE)]
        if whole:
            notes.append(f"It has {len(whole)} whole game file(s), such as {whole[0]}. Is only the author's own work in them?")

    d = read_json(text)
    if d.get("format") != 1 or isinstance(d.get("format"), bool):
        raise Refused('mod.json needs "format": 1')
    mod_id = d.get("id")
    if not isinstance(mod_id, str) or not ID.fullmatch(mod_id) or len(mod_id) > 80 or mod_id.split(".")[0] in DEVICES:
        raise Refused('the id in mod.json has to be like "author.mod-name": small letters, digits, . and -')
    if d.get("game") not in GAMES:
        raise Refused("the game in mod.json has to be one of " + ", ".join(GAMES))
    kind = d.get("type", "other")
    if kind not in TYPES:
        raise Refused("the type in mod.json has to be one of " + ", ".join(sorted(TYPES)))
    return {
        "id": mod_id,
        "game": d["game"],
        "type": kind,
        "name": one_line(d.get("name"), "name", 64, True),
        "author": one_line(d.get("author"), "author", 100, True),
        "version": one_line(d.get("version"), "version", 20, True),
        "description": one_line(d.get("description"), "description", 500),
    }, notes


def owner(address):
    return address.split("/")[3].lower()


class GitHubOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not re.match(r"https://(github\.com|[a-z0-9-]+\.githubusercontent\.com)/", newurl):
            raise Refused("GitHub sent the download on to somewhere else")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(address, to):
    try:
        with urllib.request.build_opener(GitHubOnly).open(address, timeout=60) as answer:
            size = 0
            while piece := answer.read(1 << 20):
                size += len(piece)
                if size > LARGEST_ZIP:
                    raise Refused("it is larger than 500 MB")
                to.write(piece)
    except OSError as why:
        raise Refused(f"it can't be downloaded: {why}")


def entry_for(address, fetch=download):
    """The whole entry for a mod, from its download."""
    if not isinstance(address, str) or not ADDRESS.fullmatch(address) or ".." in address:
        raise Refused("the download has to be a zip in a GitHub release: https://github.com/<you>/<repo>/releases/download/<tag>/<file>.zip")
    with tempfile.TemporaryFile() as f:
        fetch(address, f)
        size = f.tell()
        f.seek(0)
        sha256 = hashlib.file_digest(f, "sha256").hexdigest()
        f.seek(0)
        entry, notes = look_into(f)
    return entry | {"download": address, "size": size, "sha256": sha256}, notes


def text_of(entry):
    return json.dumps(entry, indent=2, ensure_ascii=False) + "\n"


FIELDS = ["id", "game", "type", "name", "author", "version", "description", "download", "size", "sha256", "updated"]


def read_entry(path):
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError, RecursionError) as why:
        raise Refused(f"it can't be read: {why}")
    if not isinstance(entry, dict):
        raise Refused("it has to be an object: { ... }")
    return entry


def day(text):
    try:
        return isinstance(text, str) and datetime.date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def check_shape(path, entry):
    """What can be said without the download."""
    if list(entry) != FIELDS:
        raise Refused("it needs exactly these, in this order: " + ", ".join(FIELDS))
    if path.name != f"{entry['id']}.json":
        raise Refused(f"the file has to be called {entry['id']}.json")
    if not isinstance(entry["id"], str) or not ID.fullmatch(entry["id"]):
        raise Refused("the id is wrong")
    if entry["game"] not in GAMES or entry["type"] not in TYPES:
        raise Refused("there is no such game or type")
    for name, longest in {"name": 64, "author": 100, "version": 20, "description": 500}.items():
        if one_line(entry[name], name, longest, name != "description") != entry[name]:
            raise Refused(f"{name} has spaces that don't belong there")
    if not isinstance(entry["download"], str) or not ADDRESS.fullmatch(entry["download"]) or ".." in entry["download"]:
        raise Refused("the download isn't a zip in a GitHub release")
    if type(entry["size"]) is not int or not 0 < entry["size"] <= LARGEST_ZIP:
        raise Refused("the size is wrong")
    if not isinstance(entry["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]):
        raise Refused("the sha256 is wrong")
    if not day(entry["updated"]):
        raise Refused("updated has to be a day, such as 2026-12-29")


def check(path, fetch=download):
    entry = read_entry(path)
    found, notes = entry_for(entry.get("download"), fetch)
    wanted = found | {"updated": entry["updated"] if day(entry.get("updated")) else today()}
    if entry != wanted or list(entry) != FIELDS or path.name != f"{found['id']}.json":
        raise Refused(f"it isn't what the download says. mods/{found['id']}.json has to be:\n\n{text_of(wanted)}")
    check_shape(path, entry)
    return entry, notes


def today():
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def add(address, folder=MODS, fetch=download):
    entry, notes = entry_for(address, fetch)
    entry["updated"] = today()
    path = folder / f"{entry['id']}.json"
    if path.exists():
        old = read_entry(path).get("download", "")
        if isinstance(old, str) and old.count("/") > 3 and owner(old) != owner(address):
            notes.append(f"{entry['id']} came from {owner(old)} before and now comes from {owner(address)}. Is that the same author?")
    check_shape(path, entry)
    path.write_text(text_of(entry), encoding="utf-8", newline="\n")
    return path, notes


def whole_list(folder=MODS):
    mods = []
    for path in sorted(folder.glob("*")):
        if path.name == ".gitkeep":
            continue
        try:
            if path.suffix != ".json":
                raise Refused("only .json files belong here")
            entry = read_entry(path)
            check_shape(path, entry)
        except Refused as why:
            raise Refused(f"{path.name}: {why}")
        mods.append(entry)
    mods.sort(key=lambda m: (m["updated"], m["id"]), reverse=True)
    text = json.dumps({"format": 1, "mods": mods}, ensure_ascii=False, separators=(",", ":")) + "\n"
    if len(mods) > MOST_MODS or len(text.encode()) > LARGEST_LIST:
        raise Refused("the whole list is longer than the website's server takes: raise the limit there first")
    return text


def changed():
    """The entries that the last commit added or changed, each with where it came from before."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=MODS.parent, capture_output=True, check=True).stdout
    out = []
    for name in git("diff", "--name-only", "--no-renames", "--diff-filter=d", "-z", "HEAD^1", "HEAD", "--", "mods").decode().split("\0"):
        if not name or name == "mods/.gitkeep":
            continue
        try:
            before = json.loads(git("show", f"HEAD^1:{name}")).get("download")
        except (subprocess.CalledProcessError, ValueError, AttributeError):
            before = None
        out.append((MODS.parent / name, before))
    return out


def check_all(paths):
    bad = 0
    for path, before in paths:
        try:
            entry, notes = check(path)
            if isinstance(before, str) and ADDRESS.fullmatch(before) and owner(before) != owner(entry["download"]):
                notes.append(f"It came from {owner(before)} before and now comes from {owner(entry['download'])}. Is that the same author?")
            print(f"{path.name}: good")
            for n in notes:
                print("  Look at this:", n)
        except Refused as why:
            bad += 1
            print(f"{path.name}: {why}")
    return 1 if bad else 0


def main(args):
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        match args:
            case ["add", address]:
                path, notes = add(address)
                print(f"Wrote mods/{path.name}")
                for n in notes:
                    print("Look at this:", n)
            case ["check", *names]:
                return check_all([(p, None) for p in [Path(n) for n in names] or sorted(MODS.glob("*.json"))])
            case ["changed"]:
                return check_all(changed())
            case ["list", to]:
                Path(to).write_text(whole_list(), encoding="utf-8", newline="\n")
            case _:
                print(__doc__)
                return 2
    except Refused as why:
        print("Refused:", why)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
