import contextlib
import io
import random
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from examples.fixtures import WINDOWS, build, gui_matrix, matrix
from wheelgauge import Invalid, check, inspect_wheel, snapshot
from wheelgauge.cli import main


class Matrix(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a, self.b = matrix(self.root)
        self.policy = snapshot(self.a)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(x) for x in args])
        return code, out.getvalue(), err.getvalue()

    def test_missing_and_order(self):
        result = check([self.b, self.a])
        self.assertEqual(result, check([self.a, self.b]))
        self.assertEqual(result["missing_count"], 1)
        self.assertEqual(result["samples"][0]["missing"], "resource:demo/rates.json")
        self.assertEqual(result["samples"][0]["present_in"], self.a.name)
        self.assertIn("stub:demo.core", self.policy["require"])
        self.assertIn("module:demo.core", self.policy["require"])

    def test_no_difference(self):
        self.policy["require"].remove("resource:demo/rates.json")
        self.policy["ignore"] = ["resource:demo/rates.json"]
        self.assertTrue(check([self.a, self.b], policy=self.policy)["ok"])

    def test_tags(self):
        self.policy["tags"] = [WINDOWS]
        self.assertEqual(check([self.a], policy=self.policy)["missing_tags"], [WINDOWS])

    def test_uniform_omission(self):
        for f in [self.a, self.b]:
            build(f, ["demo/cli.py"], version="1.1")
        self.assertTrue(check([self.a, self.b])["ok"])
        r = check([self.a, self.b], policy=self.policy, limit=0)
        self.assertEqual(r["missing_count"], 10)
        self.assertEqual(r["samples"], [])

    def test_command_changed(self):
        build(self.a, ["demo.py"], commands="[console_scripts]\nRun=demo:old")
        build(self.b, ["demo.py"], commands="[console_scripts]\nRun=demo:new")
        self.assertEqual(check([self.a, self.b])["missing_count"], 2)

    def test_gui_command_target_witnesses(self):
        linux, windows = gui_matrix(self.root)
        report = check([windows, linux])
        self.assertEqual(report["missing_count"], 2)
        self.assertCountEqual(
            [
                (sample["file"], sample["missing"], sample["present_in"])
                for sample in report["samples"]
            ],
            [
                (linux.name, "gui_scripts:DemoView=demo.gui:launch", windows.name),
                (windows.name, "gui_scripts:DemoView=demo.gui:main", linux.name),
            ],
        )

    def test_script_headers_data(self):
        build(
            self.a,
            [
                "demo-1.0.data/" + kind + "/run"
                for kind in ["headers", "scripts", "data"]
            ],
        )
        self.assertTrue(
            {"scripts:run", "data:run", "headers:run"} <= inspect_wheel(self.a).items
        )

    def test_bad_archives(self):
        for paths in [
            ["../outside"],
            ["C:/temp"],
            ["a//b"],
            ["/abs"],
            ["dir/./a"],
            ["a\\b"],
            ["foo.py", "demo-1.0.data/purelib/foo.py"],
            ["other-1.data/platlib/x"],
            ["bad.dist-info/x"],
        ]:
            with self.subTest(paths=paths), self.assertRaises(Invalid):
                inspect_wheel(build(self.a, paths))
        self.a.write_bytes(b"")
        with self.assertRaises(Invalid):
            inspect_wheel(self.a)

    def test_symlink(self):
        info = zipfile.ZipInfo("link")
        info.external_attr = 0o120777 << 16
        with zipfile.ZipFile(self.a, "a") as z:
            z.writestr(info, "target")
        with self.assertRaises(Invalid):
            inspect_wheel(self.a)

    def test_duplicate(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            build(self.a, ["x.py", "x.py"])
        with self.assertRaises(Invalid):
            inspect_wheel(self.a)

    def test_oversized(self):
        with patch("wheelgauge.archive.MAX_ENTRIES", 2), self.assertRaises(Invalid):
            inspect_wheel(self.a)
        with patch("wheelgauge.archive.MAX_ARCHIVE", 42), self.assertRaises(Invalid):
            inspect_wheel(self.b)
        build(self.a, ["demo.py"], commands="A" * 1048577)
        with self.assertRaises(Invalid):
            inspect_wheel(self.a)

    def test_invalid_commands(self):
        for commands in ["bad", "[console_scripts]\nx=missing", "[DEFAULT]\nfoo=bar"]:
            with self.assertRaises(Invalid):
                inspect_wheel(build(self.a, ["demo.py"], commands=commands))

    def test_unrelated(self):
        build(self.a, ["demo.py"], version="2.1")
        for paths in [[self.a, self.b], [self.a, self.a], [], [self.a]]:
            with self.assertRaises(Invalid):
                check(paths)

    def test_invalid_policy(self):
        for changes in [
            {"ignore": ["package:demo"]},
            {"tags": ["bad"]},
            {"extra": True},
            {"project": "else"},
            {"format": 2},
            {"ignore": ["module:x"] * 2},
            {"require": [["foo"]]},
            {"require": ["invalid"]},
            {"require": ["module:"]},
        ]:
            with self.subTest(changes=changes), self.assertRaises(Invalid):
                check([self.a, self.b], policy={**self.policy, **changes})

    def test_cli(self):
        code, out, _ = self.cli("snapshot", self.a)
        self.assertEqual(code, 0)
        f = self.root / "policy.json"
        f.write_text(out)
        self.assertEqual(self.cli("check", self.a, "--policy", f)[0], 0)
        self.assertEqual(self.cli("check", self.root)[0], 1)
        self.assertEqual(self.cli("check", self.a, "--limit", -1)[0], 2)
        self.assertEqual(self.cli("snapshot", "missing")[0], 2)
        for invalid in ("null", "[]", "bad", '{"a":1,"a":2}'):
            f.write_text(invalid)
            self.assertEqual(self.cli("check", self.root, "--policy", f)[0], 2)

    def test_random_membership_oracle(self):
        rng = random.Random(19)
        for _ in range(75):
            expected = []
            wheels = []
            for j in range(4):
                names = {f"p/t{i}.json" for i in range(25) if rng.random() < 0.7}
                expected.append(names)
                wheels.append(build(self.root / f"{j}.whl", names))
            universe = set.union(*expected)
            result = check(wheels, limit=3)
            self.assertEqual(
                result["missing_count"],
                sum(1 for v in universe for group in expected if v not in group),
            )
            self.assertLessEqual(len(result["samples"]), 3)

    def test_module_and_package_not_interchangeable(self):
        build(self.a, ["demo/__init__.py"])
        build(self.b, ["demo.py"])
        self.assertEqual(check([self.a, self.b])["missing_count"], 2)
        with self.assertRaises(Invalid):
            inspect_wheel(build(self.a, ["demo/__init__.py", "demo.py"]))

    def test_broken_tag_and_entry(self):
        with self.assertRaises(Invalid):
            inspect_wheel(build(self.a, ["demo.py"], tag="unparseable"))
        with self.assertRaises(Invalid):
            inspect_wheel(build(self.a, [], commands=""))
