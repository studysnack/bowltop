#!/bin/sh
# Builds the source tarball, deb and rpm for a release into dist/. Needs Docker: packaging/build.sh
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n 's/^VERSION = "\([^"]*\)".*/\1/p' src/__init__.py)
name="bowltop-$version"
rm -rf dist && mkdir -p "dist/$name"

# Only what is needed to run
cp -R bowltop.py src LICENSE README.md README.ko.md "dist/$name/"
find "dist/$name" \( -name __pycache__ -o -name .DS_Store -o -name bowltop-bar -o -name bowltop-line \) -prune -exec rm -rf {} +
COPYFILE_DISABLE=1 tar --no-xattrs -czf "dist/$name.tar.gz" -C dist "$name"

mv "dist/$name" dist/files
for kind in deb rpm; do
    docker run --rm -v "$PWD":/work -w /work -e VERSION="$version" goreleaser/nfpm:v2.49.2 package -f packaging/nfpm.yaml -p "$kind" -t dist/
done
rm -rf dist/files
ls -l dist
