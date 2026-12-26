"""Makes the status line aquarium for Windows, where few computers can build it themselves. Runs anywhere, with the Zig compiler from PyPI:

uv run --no-project --with ziglang==0.17.1 python packaging/line.py x64 bowltop-line.exe      (or arm64)"""
import subprocess
import sys
from pathlib import Path

chip, out = {"x64": "x86_64", "arm64": "aarch64"}[sys.argv[1]], Path(sys.argv[2])
out.parent.mkdir(parents=True, exist_ok=True)
source = Path(__file__).resolve().parent.parent / "src" / "line" / "line.c"
subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", f"{chip}-windows-gnu", "-O2", "-s", "-Wall", "-Wextra", "-Werror", "-o", str(out), str(source), "-lm"], check=True)
for extra in (out.with_suffix(".pdb"), out.with_suffix(".lib")):
    extra.unlink(missing_ok=True)
print(out, out.stat().st_size)
