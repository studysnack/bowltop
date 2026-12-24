#!/bin/sh
# Builds the source packages for the Ubuntu PPA into dist/ppa/. Run packaging/build.sh first. Needs Docker.
# It does not sign or upload. To upload the same version again, raise the number: packaging/ppa.sh 2
# If the Ubuntu servers are slow, name a closer one: MIRROR=http://ftp.kaist.ac.kr/ubuntu-ports packaging/ppa.sh (on Intel it ends in ubuntu)
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n 's/^VERSION = "\([^"]*\)".*/\1/p' src/__init__.py)
source="dist/bowltop-$version.tar.gz"
[ -f "$source" ] || { echo "$source 가 없어요. packaging/build.sh를 먼저 돌려 주세요" >&2; exit 1; }
rm -rf dist/ppa && mkdir -p dist/ppa
docker run --rm -v "$PWD":/work:ro -v "$PWD/dist/ppa":/out -e V="$version" -e N="${1:-1}" -e MIRROR="${MIRROR:-}" ubuntu:24.04 sh -euc '
    [ -z "$MIRROR" ] || sed -i -E "s#http://[a-z.]*ubuntu.com/ubuntu(-ports)?#$MIRROR#" /etc/apt/sources.list.d/ubuntu.sources
    apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -yqq --no-install-recommends dpkg-dev debhelper dh-python python3 >/dev/null 2>&1
    mkdir /b && cd /b && cp "/work/dist/bowltop-$V.tar.gz" "bowltop_$V.orig.tar.gz"
    include=-sa                                     # The original source goes along with the first series only
    for series in jammy noble resolute stonking; do # Drop series that are out of support and add new ones
        rm -rf "bowltop-$V" && tar xzf "bowltop_$V.orig.tar.gz" && cp -R /work/packaging/debian "bowltop-$V/debian"
        cp /work/packaging/bowltop.sh "bowltop-$V/debian/bowltop.sh"
        printf "bowltop (%s-1~%s%s) %s; urgency=medium\n\n  * Release %s. See https://github.com/studysnack/bowltop/releases\n\n -- studysnack <studysnack@users.noreply.github.com>  %s\n" \
            "$V" "$series" "$N" "$series" "$V" "$(date -R)" > "bowltop-$V/debian/changelog"
        (cd "bowltop-$V" && dpkg-buildpackage -S $include -us -uc -d >/dev/null)
        include=-sd
    done
    cp bowltop_* /out/'
ls -l dist/ppa
