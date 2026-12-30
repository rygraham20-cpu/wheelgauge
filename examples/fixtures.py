"""Write non-executable wheel-shaped fixtures for static analysis only."""

import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

LINUX = "cp312-cp312-manylinux_2_28_x86_64"
WINDOWS = "cp312-cp312-win_amd64"


def build(
    path,
    files,
    *,
    version="1.0",
    tag=LINUX,
    commands="[console_scripts]\npack = demo.cli:main\n",
):
    root = f"demo-{version}.dist-info/"
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as z:
        z.writestr(
            root + "WHEEL", f"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: {tag}\n"
        )
        z.writestr(
            root + "METADATA",
            f"Metadata-Version: 2.1\nName: demo\nVersion: {version}\n",
        )
        if commands:
            z.writestr(root + "entry_points.txt", commands)
        for name in files:
            z.writestr(name, b"")
    return path


def matrix(folder):
    folder.mkdir(parents=True, exist_ok=True)
    common = ["demo/__init__.py", "demo/cli.py", "demo/py.typed", "demo/core.pyi"]
    linux = build(
        folder / f"demo-1.0-{LINUX}.whl",
        [*common, "demo/core.cpython-312-x86_64-linux-gnu.so", "demo/rates.json"],
    )
    windows = build(
        folder / f"demo-1.0-{WINDOWS}.whl",
        ["demo-1.0.data/purelib/" + p for p in common]
        + ["demo/core.cp312-win_amd64.pyd"],
        tag=WINDOWS,
    )
    return linux, windows


def gui_matrix(folder):
    """Same command and files, different GUI callables across platforms."""
    folder.mkdir(parents=True, exist_ok=True)
    files = ["demo/__init__.py", "demo/gui.py"]
    linux = build(
        folder / f"demo-1.0-{LINUX}.whl",
        files,
        commands="[gui_scripts]\nDemoView = demo.gui:main\n",
    )
    windows = build(
        folder / f"demo-1.0-{WINDOWS}.whl",
        files,
        tag=WINDOWS,
        commands="[gui_scripts]\nDemoView = demo.gui:launch\n",
    )
    return linux, windows


if __name__ == "__main__":
    dest = Path(sys.argv[1])
    if dest.exists():
        raise SystemExit("Choose a new output directory")
    for artifact in matrix(dest):
        print(artifact)
