"""Writes the brew and winget files into dist/publish/, with the checksums of the released packages: python3 packaging/publish.py

dist/ must hold the source tarball and the Windows zips. The release workflow (release.yml) calls this."""
import hashlib
import os
import re
from pathlib import Path

os.chdir(Path(__file__).resolve().parent.parent)
version = re.search(r'^VERSION = "([^"]+)"', Path("src/__init__.py").read_text("utf-8"), re.M).group(1)
base = f"https://github.com/studysnack/bowltop/releases/download/v{version}"
out = Path("dist/publish")
out.mkdir(parents=True, exist_ok=True)


def mark(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# brew: goes into Formula/ in the homebrew-tap repository
source = Path(f"dist/bowltop-{version}.tar.gz")
text = Path("packaging/bowltop.rb").read_text("utf-8")
text = re.sub(r'(?m)^  url ".*"$', f'  url "{base}/{source.name}"', text)
text = re.sub(r'(?m)^  sha256 ".*"$', f'  sha256 "{mark(source)}"', text)
(out / "bowltop.rb").write_text(text, "utf-8")

# winget: goes into manifests/s/studysnack/bowltop/<version>/ in microsoft/winget-pkgs
zips = sorted(Path("dist").glob(f"bowltop-{version}-windows-*.zip"))
assert zips, "No Windows zip in dist/"
folder, name, form = out / "winget", "studysnack.bowltop", "1.28.0"    # form is the winget manifest schema version. See doc/manifest in winget-pkgs for the latest
folder.mkdir(exist_ok=True)
last = f"ManifestVersion: {form}\n"


def head(kind: str) -> str:
    return f"# yaml-language-server: $schema=https://aka.ms/winget-manifest.{kind}.{form}.schema.json\n\nPackageIdentifier: {name}\nPackageVersion: {version}\n"


(folder / f"{name}.yaml").write_text(head("version") + "DefaultLocale: en-US\nManifestType: version\n" + last, "utf-8")
(folder / f"{name}.locale.en-US.yaml").write_text(head("defaultLocale") + """PackageLocale: en-US
Publisher: studysnack
PublisherUrl: https://github.com/studysnack
PublisherSupportUrl: https://github.com/studysnack/bowltop/issues
PrivacyUrl: https://github.com/studysnack/bowltop#privacy
PackageName: bowltop
PackageUrl: https://github.com/studysnack/bowltop
License: MIT
LicenseUrl: https://github.com/studysnack/bowltop/blob/main/LICENSE
ShortDescription: A terminal aquarium where your running programs swim as fish. Find the ones that were left behind or are eating your CPU, and close them.
Moniker: bowltop
Tags:
- process
- monitor
- terminal
- tui
ReleaseNotesUrl: """ + f"https://github.com/studysnack/bowltop/releases/tag/v{version}" + """
ManifestType: defaultLocale
""" + last, "utf-8")
(folder / f"{name}.locale.ko-KR.yaml").write_text(head("locale") + """PackageLocale: ko-KR
PrivacyUrl: https://github.com/studysnack/bowltop/blob/main/README.ko.md#%EA%B0%9C%EC%9D%B8%EC%A0%95%EB%B3%B4
ShortDescription: 돌아가는 프로그램이 물고기로 헤엄치는 터미널 어항. 남아서 도는 것과 CPU를 많이 쓰는 것을 찾아 끕니다.
ManifestType: locale
""" + last, "utf-8")
(folder / f"{name}.installer.yaml").write_text(head("installer") + """InstallerType: zip
NestedInstallerType: portable
NestedInstallerFiles:
- RelativeFilePath: bowltop.exe
  PortableCommandAlias: bowltop
- RelativeFilePath: bowl.exe
  PortableCommandAlias: bowl
ArchiveBinariesDependOnPath: true
Installers:
""" + "".join(f"- Architecture: {z.stem.rsplit('-', 1)[1]}\n  InstallerUrl: {base}/{z.name}\n  InstallerSha256: {mark(z).upper()}\n" for z in zips)
    + "ManifestType: installer\n" + last, "utf-8")
print(*sorted(str(p) for p in out.rglob("*") if p.is_file()), sep="\n")
