import io
import json
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

import mods

ADDRESS = "https://github.com/powderhound/sharp-boards/releases/download/v2.1.0/sharp-boards.zip"
DETAILS = {"format": 1, "id": "powderhound.sharp-boards", "game": "ssx3", "name": "Sharp Boards", "author": "PowderHound", "version": "2.1.0",
           "type": "texture", "description": "Every board redrawn."}


def pack(details=DETAILS, files={"files/DATA/a.png": b"picture"}, top="", raw=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        if details is not None or raw is not None:
            z.writestr(top + "mod.json", raw if raw is not None else json.dumps(details))
        for name, text in files.items():
            z.writestr(name if isinstance(name, zipfile.ZipInfo) else top + name, text)
    return b.getvalue()


def giving(zipped):
    return lambda address, to: to.write(zipped)


class Look(unittest.TestCase):
    def look(self, zipped):
        return mods.look_into(io.BytesIO(zipped))

    def test_good(self):
        for zipped in (pack(), pack(top="Sharp Boards/"), pack(raw='\ufeff{"format":1,"id":"a.b","game":"ssx","name":"N, }","author":"A","version":"1",}'.encode())):
            entry, notes = self.look(zipped)
            self.assertFalse(notes)
        self.assertEqual(entry["name"], "N, }")
        self.assertEqual(entry["type"], "other")

    def test_whole_game_files_are_pointed_out(self):
        self.assertTrue(self.look(pack(files={"files/DATA/CHAR.BIG": b"x"}))[1])

    def test_refused(self):
        link = zipfile.ZipInfo("files/link")
        link.create_system, link.external_attr = 3, (stat.S_IFLNK | 0o777) << 16
        good = {"files/a.png": b"x"}
        bad = {
            "not a zip": b"hello",
            "empty": b"",
            "no mod.json": pack(None),
            "nothing changed": pack(files={}),
            "a program": pack(files=good | {"files/a.EXE": b"x"}),
            "a disc": pack(files=good | {"files/game.iso": b"x"}),
            "an archive": pack(files=good | {"files/more.7z": b"x"}),
            "out of the mod": pack(files=good | {"files/../../a.png": b"x"}),
            "from the root": pack(files=good | {"/a.png": b"x"}),
            "a drive": pack(files=good | {"C:/a.png": b"x"}),
            "twice": pack(files=good | {"files/A.png": b"x"}),
            "a link": pack(files=good | {link: b"/etc/passwd"}),
            "damaged": pack(files={"files/a.png": b"abcdefgh" * 500}).replace(b"PK\x03\x04", b"PK\x03\x04", 1)[:60] + b"\0" * 40 + pack(files={"files/a.png": b"abcdefgh" * 500})[100:],
            "json that isn't": pack(raw="{"),
            "a list": pack(raw="[]"),
            "deep": pack(raw="[" * 60000),
            "too long": pack(raw=json.dumps(DETAILS | {"x": "a" * 70000})),
        }
        for name, value in {"format": 2, "id": "Sharp Boards", "game": "ssx9", "type": "script", "name": "", "author": None, "version": 2,
                            "description": "a" * 501}.items():
            bad[f"{name} {value!r}"[:40]] = pack(DETAILS | {name: value})
        bad["hidden letters"] = pack(DETAILS | {"name": "Sharp\u202egnp.exe"})
        bad["a device"] = pack(DETAILS | {"id": "con.mod"})
        for name, zipped in bad.items():
            with self.subTest(name), self.assertRaises(mods.Refused):
                self.look(zipped)

    def test_what_comes_out_is_counted(self):
        before = mods.LARGEST_UNPACKED
        mods.LARGEST_UNPACKED = 1000
        try:
            with self.assertRaises(mods.Refused):
                self.look(pack(files={"files/a.png": b"\0" * 5000}))
        finally:
            mods.LARGEST_UNPACKED = before


class Lists(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name)

    def test_add_check_and_list(self):
        path, notes = mods.add(ADDRESS, self.folder, giving(pack()))
        self.assertEqual(path.name, "powderhound.sharp-boards.json")
        self.assertFalse(notes)
        entry, _ = mods.check(path, giving(pack()))
        self.assertEqual(json.loads(mods.whole_list(self.folder)), {"format": 1, "mods": [entry]})

        # The file behind the address is another one now.
        with self.assertRaises(mods.Refused):
            mods.check(path, giving(pack(files={"files/b.png": b"else"})))
        # Somebody else brings a new version.
        _, notes = mods.add(ADDRESS.replace("powderhound/", "stranger/"), self.folder, giving(pack()))
        self.assertIn("same author", notes[0])

    def test_only_the_address_is_enough_to_be_told_the_rest(self):
        path = self.folder / "mine.json"
        path.write_text(json.dumps({"download": ADDRESS}))
        with self.assertRaises(mods.Refused) as why:
            mods.check(path, giving(pack()))
        self.assertIn("mods/powderhound.sharp-boards.json has to be", str(why.exception))
        self.assertIn('"sha256"', str(why.exception))

    def test_addresses(self):
        for address in (None, 5, "", "http" + ADDRESS[5:], ADDRESS.replace("github.com", "github.com.evil.example"), ADDRESS.replace("github.com", "evil@github.com"),
                        ADDRESS + "?x", ADDRESS + "\n", ADDRESS.replace("v2.1.0", ".."), ADDRESS.replace(".zip", ".exe"), "https://github.com/a/b/raw/main/a.zip"):
            with self.subTest(address), self.assertRaises(mods.Refused):
                mods.entry_for(address, giving(pack()))

    def test_a_changed_entry_is_refused(self):
        path, _ = mods.add(ADDRESS, self.folder, giving(pack()))
        good = json.loads(path.read_text(encoding="utf-8"))
        for name, value in {"name": "Another", "size": 1, "sha256": "0" * 64, "updated": "29.12.2026", "id": "a.b", "more": 1}.items():
            path.write_text(json.dumps(good | {name: value}), encoding="utf-8")
            with self.subTest(name), self.assertRaises(mods.Refused):
                mods.check(path, giving(pack()))
        (self.folder / "notes.txt").write_text("x")
        path.write_text(json.dumps(good), encoding="utf-8")
        with self.assertRaises(mods.Refused):
            mods.whole_list(self.folder)


if __name__ == "__main__":
    unittest.main()
