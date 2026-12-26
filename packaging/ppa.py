"""Signs the source packages and uploads them to the Ubuntu PPA: python3 packaging/ppa.py [--sign] [--send]

Run packaging/ppa.sh first. Works on a Mac without debsign and dput; it only needs gpg.
Without options it only shows and checks what would be sent. --sign asks for the password of the signing key, so run it in your own terminal."""
import ftplib
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

OWNER, PPA = "studysnack", "bowltop"
KEY = os.environ.get("KEY", "AEBCC67C62F24F31FF54D5F602EF62F3E3E16211")
SEALED = "-----BEGIN PGP SIGNED MESSAGE-----"
LISTED = re.compile(r"(?m)^ ([0-9a-f]{64}) (\d+) (\S+)$")      # The Checksums-Sha256 part of .dsc, .buildinfo and .changes


def seal(page: Path) -> None:
    done = page.with_name(page.name + ".asc")
    done.unlink(missing_ok=True)
    if subprocess.run(["gpg", "--yes", "--pinentry-mode", "loopback", "-u", KEY, "--clearsign", "-o", str(done), str(page)]).returncode:
        sys.exit(f"서명하지 못했어요: {page.name}")
    done.replace(page)


def renew(page: Path, *names: str) -> None:
    """Signing changes a file, so the pages that list it need its new checksums and size."""
    text = page.read_text("utf-8")
    for name in names:
        data = (page.parent / name).read_bytes()
        for kind, size in (("md5", 32), ("sha1", 40), ("sha256", 64)):
            mark = hashlib.new(kind, data).hexdigest()
            text = re.sub(rf"(?m)^ [0-9a-f]{{{size}}} \d+ ((?:\S+ \S+ )?){re.escape(name)}$", lambda m: f" {mark} {len(data)} {m[1]}{name}", text)
    page.write_text(text, "utf-8")


def sign(changes: Path) -> None:
    """In this order, since each one lists the checksums of those before it. A run that was cut off can be repeated."""
    base = changes.name[:-len("_source.changes")]
    dsc, info = changes.with_name(f"{base}.dsc"), changes.with_name(f"{base}_source.buildinfo")
    if signed(changes):
        return
    if not signed(dsc):
        seal(dsc)
    if not signed(info):
        renew(info, dsc.name)
        seal(info)
    renew(changes, dsc.name, info.name)
    seal(changes)


def signed(page: Path) -> bool:
    return page.read_text("utf-8").startswith(SEALED)


def files(changes: Path) -> list[str]:
    """What has to be uploaded, the .changes last. Exits if a file is missing, differs from its checksum, or isn't signed properly."""
    base = changes.name[:-len("_source.changes")]
    for page in (changes, changes.with_name(f"{base}.dsc"), changes.with_name(f"{base}_source.buildinfo")):
        for mark, size, name in LISTED.findall(page.read_text("utf-8")):
            it = changes.with_name(name)
            if not it.exists() or it.stat().st_size != int(size) or hashlib.sha256(it.read_bytes()).hexdigest() != mark:
                sys.exit(f"{page.name}에 적힌 지문과 달라요: {name}. packaging/ppa.sh부터 다시 해 주세요")
        if signed(page) and subprocess.run(["gpg", "--verify", str(page)], capture_output=True).returncode:
            sys.exit(f"서명이 맞지 않아요: {page.name}")
    return [name for _, _, name in LISTED.findall(changes.read_text("utf-8"))] + [changes.name]


def known() -> set[str]:
    """Versions Launchpad already has. It never takes the same one twice, not even after it was deleted."""
    url = f"https://api.launchpad.net/1.0/~{OWNER}/+archive/ubuntu/{PPA}?ws.op=getPublishedSources&ws.size=300"
    got = subprocess.run(["curl", "-fsSL", "--max-time", "60", url], capture_output=True, text=True)      # Python from python.org can't check certificates until it is set up
    if got.returncode:
        sys.exit(f"Launchpad에 물어보지 못했어요: {got.stderr.strip()}")
    return {it["source_package_version"] for it in json.loads(got.stdout)["entries"]}


def send(changes: Path) -> None:
    """Launchpad treats one connection as one upload. With a connection for each file it silently drops them all."""
    with ftplib.FTP("ppa.launchpad.net", timeout=120) as line:
        line.login()
        line.cwd(f"~{OWNER}/ubuntu/{PPA}")
        for name in files(changes):
            with open(changes.with_name(name), "rb") as f:
                line.storbinary(f"STOR {name}", f)


def main() -> None:
    os.chdir(Path(__file__).resolve().parent.parent)
    # The one that carries the original source goes first
    every = sorted(Path("dist/ppa").glob("*_source.changes"), key=lambda p: (".orig.tar" not in p.read_text("utf-8"), p.name))
    if not every:
        sys.exit("dist/ppa가 비어 있어요. packaging/ppa.sh를 먼저 돌려 주세요")
    if "--sign" in sys.argv:
        if sys.stdin.isatty():
            os.environ["GPG_TTY"] = os.ttyname(0)
        for changes in every:
            sign(changes)
    there, new = known(), []
    for changes in every:
        names, version = files(changes), re.search(r"(?m)^Version: (\S+)$", changes.read_text("utf-8")).group(1)
        state = "이미 올라가 있어요" if version in there else "서명됨" if signed(changes) else "서명 안 됨"
        print(f"{version}: {state}", *(f"  {name}" for name in names), sep="\n")
        new += [changes] * (version not in there)
    if "--send" not in sys.argv:
        sys.exit("보내지 않았어요. 서명하려면 --sign, 보내려면 --send를 붙이세요")
    if not all(map(signed, new)):
        sys.exit("서명하지 않은 것이 있어요. 터미널에서 --sign을 먼저 돌려 주세요")
    for changes in new:
        send(changes)
        print(f"보냈어요: {changes.name}")
    print("Launchpad가 받으면 몇 분 안에 메일이 와요")


if __name__ == "__main__":
    main()
