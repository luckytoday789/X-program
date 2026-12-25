"""Offline regression tests. No simulator, network or real user files."""
import fcntl
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import manage as m


class Releases(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.base = self.d/"live"
        self.base.mkdir()
        self.history = self.d/"history"
        self.history.mkdir()
        fixture = patch.multiple(m, BASE=self.base, HISTORY=self.history, LAST=self.history/"installed.json")
        fixture.start()
        self.addCleanup(fixture.stop)
        for tag in ("one","two"):
            for file in m.MANAGED:
                p = self.d/tag/file
                p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text("# "+tag)
        self.work=self.base/"pools/work/custom.usda"
        self.work.parent.mkdir(parents=True)
        self.work.write_text("untouched")
        m.activate(self.d/"one","one")

    def test_roundtrip(self):
        m.activate(self.d/"one","one")
        self.assertFalse(list(self.history.glob("*/manifest.json")))
        m.activate(self.d/"two","two")
        previous = m.json.loads(m.LAST.read_text())["previous"]
        m.activate(m.restore_dir(previous),"previous")
        self.assertEqual(m.inventory(self.base),m.inventory(self.d/"one"))
        self.assertEqual(self.work.read_text(),"untouched")

    def test_corrupt_snapshot(self):
        name=m.snapshot()
        (self.history/name/"pool.sh").write_text("# changed")
        with self.assertRaises(ValueError):
            m.restore_dir(name)
        with self.assertRaises(ValueError):
            m.restore_dir("../unrelated")

    def test_failure_restores(self):
        write = m.atomic
        def transient_error(dst, data, mode=0o644):
            if dst.name == "pool.sh" and data == b"# two":
                raise OSError("simulated disk error")
            write(dst,data,mode)
        with patch.object(m,"atomic",transient_error), self.assertRaises(OSError):
            m.activate(self.d/"two","two")
        self.assertEqual(m.inventory(self.base),m.inventory(self.d/"one"))

    def test_busy(self):
        with (self.base/".pool.lock").open("a") as lock, patch.object(m.sys,"argv",["manage.py","deploy"]):
            fcntl.flock(lock,fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                m.main()

if __name__ == "__main__":
    unittest.main()
