"""Build dist/unfogme-<version>-windows-x64.zip.

Needs: pip install ./backend pyinstaller, and ripgrep from `npm ci` in desktop/ (or UNFOGME_RG).
"""

import shutil
import struct
import sys
import tomllib
from importlib import metadata
from pathlib import Path

import PyInstaller.__main__

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
BUILD, DIST = BACKEND / "build", BACKEND / "dist"
LANGUAGES = ("python", "javascript", "typescript", "go", "java", "rust")
NOT_SHIPPED = {"av", "pip", "setuptools", "wheel", "pyinstaller", "pyinstaller-hooks-contrib", "unfogme-backend"}


def icon() -> Path:
    """An .ico file may simply wrap a PNG."""
    png = (ROOT / "desktop" / "resources" / "icon.png").read_bytes()
    path = BUILD / "unfogme.ico"
    path.write_bytes(struct.pack("<HHHBBBBHHII", 0, 1, 1, 0, 0, 0, 0, 1, 32, len(png), 22) + png)
    return path


def notices(folder: Path) -> None:
    """The license of everything that goes into the download."""
    for dist in metadata.distributions():
        name = dist.metadata["Name"].lower()
        if name in NOT_SHIPPED:
            continue
        for file in dist.files or []:
            if file.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")) and not file.suffix == ".py":
                source = Path(file.locate())
                if source.is_file():
                    (folder / name).mkdir(parents=True, exist_ok=True)
                    shutil.copy(source, folder / name / file.name)


def main() -> None:
    sys.path.insert(0, str(BACKEND))
    from app.context.code_search import find_rg

    rg = find_rg()
    if not rg:
        raise SystemExit("ripgrep was not found: run `npm ci` in desktop/, or set UNFOGME_RG")
    version = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    BUILD.mkdir(exist_ok=True)
    args = [
        str(BACKEND / "release" / "unfogme_exe.py"), "--name", "unfogme", "--console", "--noconfirm", "--clean",
        "--distpath", str(DIST), "--workpath", str(BUILD), "--specpath", str(BUILD), "--paths", str(BACKEND),
        "--icon", str(icon()), "--add-binary", f"{rg};.", "--collect-data", "faster_whisper",
        "--collect-all", "pyaudiowpatch", "--exclude-module", "av",
    ]  # fmt: skip
    for language in LANGUAGES:
        args += ["--hidden-import", f"tree_sitter_{language}"]
    PyInstaller.__main__.run(args)

    app = DIST / "unfogme"
    shutil.copy(ROOT / "LICENSE", app / "LICENSE.txt")
    notices(app / "third-party-licenses")
    ripgrep = Path(rg).parents[1] / "LICENSE"
    if ripgrep.is_file():
        (app / "third-party-licenses" / "ripgrep").mkdir(parents=True, exist_ok=True)
        shutil.copy(ripgrep, app / "third-party-licenses" / "ripgrep" / "LICENSE")
    archive = shutil.make_archive(str(DIST / f"unfogme-{version}-windows-x64"), "zip", DIST, "unfogme")
    print(archive)


if __name__ == "__main__":
    main()
