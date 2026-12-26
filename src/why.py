"""Why is it slow? Points out reasons and culprits from the numbers collected."""
from __future__ import annotations

import os
from dataclasses import dataclass, field

from .lang import tr
from .procs import LOOPING, Proc, Sample, leader_of
from .world import lasting, size, speed

BAD, SOME, NOTE = 2, 1, 0           # Clearly slowed down, may slow down, only that one may be slow

# System work that can be left alone. What it does → how the names start. macOS, Windows, Linux in that order
CHORES = {name: say for say, names in (
    (tr("Spotlight가 파일을 인덱싱하는 중", "Spotlight is indexing files"), "mds mdworker corespotlightd"),
    (tr("Time Machine이 백업하는 중", "Time Machine is backing up"), "backupd"),
    (tr("사진 앱이 사진과 영상을 분석하는 중", "Photos is analyzing pictures and videos"), "photoanalysisd mediaanalysisd"),
    (tr("사진 보관함을 정리하는 중", "Photos is tidying its library"), "photolibraryd"),
    (tr("맥 업데이트를 준비하는 중", "macOS is getting an update ready"), "softwareupdated mobileassetd MobileSoftwareUpdate"),
    (tr("macOS가 악성코드를 검사하는 중", "macOS is checking for malware"), "XProtect"),
    (tr("macOS가 새로 받은 앱을 검사하는 중", "macOS is checking a newly downloaded app"), "syspolicyd"),
    (tr("앱을 설치하거나 업데이트하는 중", "an app is being installed or updated"), "installd MobileInstallation StreamingUnzip installcoordination"),
    (tr("AI 모델을 이 맥에 맞게 바꾸는 중", "an AI model is being fitted to this Mac"), "ANECompiler"),
    (tr("배터리와 성능 기록을 정리하는 중", "battery and performance records are being tidied"), "PerfPowerServices"),
    (tr("iCloud와 파일을 맞추는 중", "files are syncing with iCloud"), "bird cloudd fileproviderd"),
    (tr("맥이 열을 식히려고 일부러 자리를 차지하는 중", "the Mac is holding CPU back on purpose to cool down"), "kernel_task"),
    (tr("윈도우 보안이 파일을 검사하는 중", "Windows Security is scanning files"), "MsMpEng"),
    (tr("윈도우 업데이트를 하는 중", "Windows Update is at work"), "TiWorker TrustedInstaller wuauclt MoUsoCoreWorker"),
    (tr("윈도우가 파일을 인덱싱하는 중", "Windows is indexing files"), "SearchIndexer SearchProtocolHost"),
    (tr("윈도우가 사용 기록을 정리하는 중", "Windows is tidying usage records"), "CompatTelRunner"),
    (tr("파일을 인덱싱하는 중", "files are being indexed"), "tracker-miner tracker-extract localsearch baloo_file updatedb"),
    (tr("프로그램을 설치하거나 업데이트하는 중", "packages are being installed or updated"), "packagekitd unattended-upgr apt-get dpkg dnf pacman snapd flatpak"),
) for name in names.split()}


@dataclass
class Reason:
    level: int
    what: str
    who: list[tuple[str, str, list[Proc]]] = field(default_factory=list)      # (name, how much, processes)
    tip: str = ""


def chore(p: Proc) -> str:
    return next((say for name, say in CHORES.items() if p.name.startswith(name)), "")


def most(procs: list[Proc], of, show, enough: float = 0.0) -> list[tuple[str, str, list[Proc]]]:
    """The three apps using most. The same app is added up."""
    schools: dict[tuple, list[Proc]] = {}
    for p in procs:
        schools.setdefault(p.school, []).append(p)
    sums = sorted(((sum(map(of, ps)), ps) for ps in schools.values()), key=lambda s: -s[0])
    top = sums[0][0] if sums else 0
    return [(leader_of(ps).app, show(n), sorted(ps, key=of, reverse=True)) for n, ps in sums[:3] if n > max(enough, top * 0.15)]


def reasons(sample: Sample, gains: dict, cores: int | None = None, toiled: dict | None = None) -> list[Reason]:
    """Reasons for being slow, worst first."""
    procs, cores = sample.procs, cores or os.cpu_count() or 1
    out = []
    cpu = lambda ps: most(ps, lambda p: p.cpu, lambda n: f"{n:.0f}%", 5)
    share = getattr(sample, "whole", sum(p.cpu for p in procs) / cores)      # A past sample leaves out the quiet ones, so it brings the sum
    if sample.heat:
        out.append(Reason(BAD if sample.heat > 1 else SOME, tr("뜨거워서 맥이 스스로 속도를 낮췄어요", "The Mac is hot and has slowed itself down"), cpu(procs), tr("식으면 저절로 돌아와요. 많이 쓰는 것을 s로 늦추면 빨리 식어요", "It recovers once it cools. Slow the busy ones with s to cool it faster")))
    if sample.tight:
        out.append(Reason(BAD if sample.tight > 1 else SOME, tr("메모리가 모자라요", "Memory has run short") if sample.tight > 1 else tr("메모리가 빠듯해요", "Memory is tight"), most(procs, lambda p: p.mb, size, 200), tr("모자라면 디스크를 대신 써서 전부 느려져요. 안 쓰는 큰 프로그램을 꺼 보세요", "When it runs out, the disk fills in and everything slows. Try closing a big program you don't need")))
    if share >= 50:
        out.append(Reason(BAD if share >= 80 else SOME, tr("CPU를 거의 다 쓰고 있어요 ({share:.0f}%)", "Nearly all of the CPU is in use ({share:.0f}%)", share=share) if share >= 80 else tr("CPU를 많이 쓰고 있어요 ({share:.0f}%)", "A lot of the CPU is in use ({share:.0f}%)", share=share), cpu(procs), tr("급하지 않은 것은 s로 늦추면 다른 일이 빨라져요", "Slow down what can wait with s, and the rest speeds up")))
    if sample.disk >= 0.9:
        out.append(Reason(BAD if sample.disk >= 0.95 else SOME, tr("디스크가 {disk:.0%} 찼어요", "The disk is {disk:.0%} full", disk=sample.disk), [], tr("빈자리가 적으면 컴퓨터 전체가 느려져요. 큰 파일부터 지워 보세요", "With little room left, everything slows down. Start by deleting big files")))
    dug = sum(sum(p.disk) for p in procs)
    if dug >= 3e8:
        out.append(Reason(BAD if dug >= 1.5e9 else SOME, tr("디스크를 쉴 새 없이 읽고 써요 ({speed})", "The disk is read and written nonstop ({speed})", speed=speed(dug)), most(procs, lambda p: sum(p.disk), speed, 1e6), tr("파일을 여닫는 일이 느려져요", "Opening and saving files gets slow")))
    drawn = sum(p.gpu for p in procs)
    if drawn >= 85:
        out.append(Reason(SOME, tr("GPU가 바빠요 ({min:.0f}%)", "The graphics chip is busy ({min:.0f}%)", min=min(100, drawn)), most(procs, lambda p: p.gpu, lambda n: f"{n:.0f}%", 3), tr("화면이 끊길 수 있어요", "The screen may stutter")))
    if sample.saving:
        out.append(Reason(SOME, tr("저전력 모드라서 천천히 돌아요", "Low power mode makes everything run slower"), [], tr("시스템 설정의 배터리에서 끌 수 있어요", "You can turn it off in the battery settings")))
    if share < 50:
        full = [p for p in procs if p.cpu >= 90 and not p.slow]
        if full:
            long = max((toiled or {}).get(p.key, 0) for p in full)
            out.append(Reason(NOTE, tr("{lasting} 코어 하나를 다 쓰는 것이 있어요", "Something has used up a whole core {lasting}", lasting=lasting(long)) if long else tr("코어 하나를 다 쓰는 것이 있어요", "Something has used up a whole core"), cpu(full), tr("컴퓨터는 괜찮고, 이 프로그램만 답답할 수 있어요", "The computer is fine. Only this program may feel slow")))
    growing = [p for p in procs if p.school in gains]
    if growing and not sample.tight:
        out.append(Reason(NOTE, tr("메모리가 계속 느는 것이 있어요", "Something keeps taking more memory"), [(name, f"+{size(gains[ps[0].school])}", ps) for name, _, ps in most(growing, lambda p: p.mb, size)], tr("한참 뒤에도 늘고 있으면 메모리 누수예요. 껐다 켜면 돌아와요", "If it still grows much later, it's a leak. Restarting it gives the memory back")))
    looping = [name for name, how in sample.boxes if how == LOOPING]
    if looping:
        out.append(Reason(NOTE, tr("컨테이너가 켜지다 말고 자꾸 다시 켜져요", "A container keeps restarting") + f" ({', '.join(looping[:3])}{'…' if len(looping) > 3 else ''})", [], tr("docker logs {looping} 로 이유를 볼 수 있어요", "docker logs {looping} shows why", looping=looping[0])))
    net = sum(sum(p.net) for p in procs)
    if net >= 2e6:
        out.append(Reason(NOTE, tr("인터넷을 많이 쓰고 있어요 ({speed})", "The network is busy ({speed})", speed=speed(net)), most(procs, lambda p: sum(p.net), speed, 5e4), tr("인터넷만 느리면 이것 때문일 수 있어요", "If only the internet is slow, this may be why")))
    return sorted(out, key=lambda r: -r.level)
