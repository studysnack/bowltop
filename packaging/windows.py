"""Builds the Windows package into dist/. It runs on computers without Python. On Windows: python packaging/windows.py

bowltop.exe and bowl.exe are the same thing and share the _internal folder next to them."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

os.chdir(Path(__file__).resolve().parent.parent)
version = re.search(r'^VERSION = "([^"]+)"', Path("src/__init__.py").read_text("utf-8"), re.M).group(1)
chip = "arm64" if "ARM64" in sys.version.upper() else "x64"
small = Path("build/bowltop-line.exe").resolve()                 # The status line aquarium (--line)
subprocess.run([sys.executable, "packaging/line.py", chip, str(small)], check=True)
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--console", "--name", "bowltop", "--workpath", "build", "--specpath", "build", "--add-data", f"{small}{os.pathsep}src/line",
                *(f"--hidden-import=src.{p.stem}" for p in sorted(Path("src").glob("lang_*.py"))), "bowltop.py"], check=True)        # Only one language is loaded, by name, so PyInstaller can't see them
made = Path("dist/bowltop")
shutil.copy2(made / "bowltop.exe", made / "bowl.exe")
shutil.copy2("LICENSE", made / "LICENSE.txt")
print(shutil.make_archive(f"dist/bowltop-{version}-windows-{chip}", "zip", made))
