"""Submits to winget: python3 packaging/winget.py [--send]

Run it after the release is published and the winget workflow on GitHub Actions has passed. It takes the manifest tested there and sends it to microsoft/winget-pkgs as a PR.
Without --send it only shows what would be sent. Works on a Mac too. gh must be logged in."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.chdir(Path(__file__).resolve().parent.parent)
HOME, OURS, ID = "microsoft/winget-pkgs", "studysnack/bowltop", "studysnack.bowltop"


def gh(*args, body=None):
    done = subprocess.run(["gh", *args, *(["--input", "-"] if body else [])], input=json.dumps(body) if body else None, capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"gh {' '.join(args[:3])}: {done.stderr.strip()}")
    return done.stdout.strip()


runs = json.loads(gh("run", "list", "--repo", OURS, "--workflow", "winget.yml", "--limit", "1", "--json", "databaseId,conclusion,url"))
if not runs or runs[0]["conclusion"] != "success":
    sys.exit(f"윈도우 시험이 아직 통과하지 않았어요: {runs[0]['url'] if runs else '한 번도 안 돌았어요'}")
folder = Path("dist/publish/winget")
shutil.rmtree(folder, ignore_errors=True)
gh("run", "download", str(runs[0]["databaseId"]), "--repo", OURS, "--name", "winget-manifest", "--dir", str(folder))
pages = sorted(folder.glob("*.yaml"))
text = (folder / f"{ID}.installer.yaml").read_text("utf-8")
version = re.search(r"^PackageVersion: (.+)$", text, re.M).group(1)
place = f"manifests/s/{ID.replace('.', '/')}/{version}"

for url, mark in re.findall(r"InstallerUrl: (\S+)\n\s+InstallerSha256: (\S+)", text):
    got = subprocess.run(["curl", "-fsSL", "--max-time", "300", url], capture_output=True)
    if got.returncode:
        sys.exit(f"내려받을 수 없어요. 저장소와 릴리스가 공개인지 봐 주세요: {url}")
    if hashlib.sha256(got.stdout).hexdigest().upper() != mark:
        sys.exit(f"지문이 달라요. 문서를 다시 만들어 주세요: {url}")

open_ones = json.loads(gh("pr", "list", "--repo", HOME, "--search", f"{ID} in:title", "--json", "url"))
if open_ones:
    sys.exit(f"이미 열려 있는 신청이 있어요: {open_ones[0]['url']}")
known = subprocess.run(["gh", "api", f"repos/{HOME}/contents/{place.rpartition('/')[0]}"], capture_output=True).returncode == 0
title = f"Update: {ID} to {version}" if known else f"New package: {ID} version {version}"
note = f"""## Description
{title}

I am the author of this package. The manifest was validated with `winget validate` and installed with `winget install --manifest` on GitHub's x64 and arm64 Windows runners.
"""
print(title, *(f"  {place}/{p.name}" for p in pages), "", note, sep="\n")
if "--send" not in sys.argv:
    sys.exit("보내지 않았어요. 보내려면 --send를 붙이세요")

me = gh("api", "user", "--jq", ".login")
gh("repo", "fork", HOME, "--clone=false")
fork, branch = f"repos/{me}/winget-pkgs", f"{ID}-{version}"
for left in range(20, -1, -1):                                 # The repository is huge, so the fork takes a while to appear
    if not subprocess.run(["gh", "api", f"{fork}/merge-upstream", "-f", "branch=master"], capture_output=True).returncode:
        break
    if not left:
        sys.exit(f"포크가 아직 준비되지 않았어요. 잠시 뒤에 다시 돌려 주세요: {me}/winget-pkgs")
    time.sleep(6)
top = gh("api", f"{fork}/git/ref/heads/master", "--jq", ".object.sha")
tree = gh("api", f"{fork}/git/trees", "--jq", ".sha", body={"base_tree": top, "tree": [
    {"path": f"{place}/{p.name}", "mode": "100644", "type": "blob", "content": p.read_text("utf-8")} for p in pages]})
commit = gh("api", f"{fork}/git/commits", "--jq", ".sha", body={"message": title, "tree": tree, "parents": [top]})
if subprocess.run(["gh", "api", f"{fork}/git/ref/heads/{branch}"], capture_output=True).returncode:
    gh("api", f"{fork}/git/refs", body={"ref": f"refs/heads/{branch}", "sha": commit})
else:                                                          # A branch left over from an earlier try. We checked above that no PR is open
    gh("api", "-X", "PATCH", f"{fork}/git/refs/heads/{branch}", body={"sha": commit, "force": True})
print(gh("pr", "create", "--repo", HOME, "--base", "master", "--head", f"{me}:{branch}", "--title", title, "--body", note))
