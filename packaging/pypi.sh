#!/bin/sh
# Builds what goes to PyPI (for uvx, pipx and pip) into dist/pypi/. Needs uv: packaging/pypi.sh
# It does not upload. .github/workflows/pypi.yml does that when a release is published.
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n 's/^VERSION = "\([^"]*\)".*/\1/p' src/__init__.py)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -R pyproject.toml src LICENSE "$work/"
find "$work" \( -name __pycache__ -o -name .DS_Store -o -name bowltop-bar -o -name bowltop-line \) -prune -exec rm -rf {} +

# PyPI doesn't have our files, so the pictures and links in the README need full addresses
home=studysnack/bowltop
sed -E -e "s#(src=\"|!\[[^]]*\]\()(pictures/)#\1https://raw.githubusercontent.com/$home/v$version/\2#g" \
       -e "s#(href=\"|\]\()([A-Za-z][A-Za-z0-9_./-]*)(\)|\")#\1https://github.com/$home/blob/v$version/\2\3#g" README.md > "$work/README.md"
# Ready-made for Windows. The ARM version of Windows runs it too
uv run --no-project --with ziglang==0.17.1 python packaging/line.py x64 "$work/src/line/bowltop-line.exe"
rm -rf dist/pypi && mkdir -p dist/pypi
uv build --out-dir dist/pypi "$work"
rm -f dist/pypi/.gitignore
ls -l dist/pypi
