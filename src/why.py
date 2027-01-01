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
    (tr("Spotlight is indexing files"), "mds mdworker corespotlightd"),
    (tr("Time Machine is backing up"), "backupd"),
    (tr("Photos is analyzing pictures and videos"), "photoanalysisd mediaanalysisd"),
    (tr("Photos is tidying its library"), "photolibraryd"),
    (tr("macOS is getting an update ready"), "softwareupdated mobileassetd MobileSoftwareUpdate"),
    (tr("macOS is checking for malware"), "XProtect"),
    (tr("macOS is checking a newly downloaded app"), "syspolicyd"),
    (tr("an app is being installed or updated"), "installd MobileInstallation StreamingUnzip installcoordination"),
    (tr("an AI model is being fitted to this Mac"), "ANECompiler"),
    (tr("battery and performance records are being tidied"), "PerfPowerServices"),
    (tr("files are syncing with iCloud"), "bird cloudd fileproviderd"),
    (tr("the Mac is holding CPU back on purpose to cool down"), "kernel_task"),
    (tr("Windows Security is scanning files"), "MsMpEng"),
    (tr("Windows Update is at work"), "TiWorker TrustedInstaller wuauclt MoUsoCoreWorker"),
    (tr("Windows is indexing files"), "SearchIndexer SearchProtocolHost"),
    (tr("Windows is tidying usage records"), "CompatTelRunner"),
    (tr("files are being indexed"), "tracker-miner tracker-extract localsearch baloo_file updatedb"),
    (tr("packages are being installed or updated"), "packagekitd unattended-upgr apt-get dpkg dnf pacman snapd flatpak"),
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
    share = min(100.0, getattr(sample, "whole", sum(p.cpu for p in procs) / cores))      # A past sample leaves out the quiet ones, so it brings the sum
    if sample.heat:
        out.append(Reason(BAD if sample.heat > 1 else SOME, tr("The Mac is hot and has slowed itself down"), cpu(procs), tr("It recovers once it cools. Slow the busy ones with s to cool it faster")))
    if sample.tight:
        out.append(Reason(BAD if sample.tight > 1 else SOME, tr("Memory has run short") if sample.tight > 1 else tr("Memory is tight"), most(procs, lambda p: p.mb, size, 200), tr("When it runs out, the disk fills in and everything slows. Try closing a big program you don't need")))
    if share >= 50:
        out.append(Reason(BAD if share >= 80 else SOME, tr("Nearly all of the CPU is in use ({share:.0f}%)", share=share) if share >= 80 else tr("A lot of the CPU is in use ({share:.0f}%)", share=share), cpu(procs), tr("Slow down what can wait with s, and the rest speeds up")))
    if sample.disk >= 0.9:
        out.append(Reason(BAD if sample.disk >= 0.95 else SOME, tr("The disk is {disk:.0%} full", disk=sample.disk), [], tr("With little room left, everything slows down. Start by deleting big files")))
    dug = sum(sum(p.disk) for p in procs)
    if dug >= 3e8:
        out.append(Reason(BAD if dug >= 1.5e9 else SOME, tr("The disk is read and written nonstop ({speed})", speed=speed(dug)), most(procs, lambda p: sum(p.disk), speed, 1e6), tr("Opening and saving files gets slow")))
    drawn = sum(p.gpu for p in procs)
    if drawn >= 85:
        out.append(Reason(SOME, tr("The graphics chip is busy ({min:.0f}%)", min=min(100, drawn)), most(procs, lambda p: p.gpu, lambda n: f"{n:.0f}%", 3), tr("The screen may stutter")))
    if sample.saving:
        out.append(Reason(SOME, tr("Low power mode makes everything run slower"), [], tr("You can turn it off in the battery settings")))
    if share < 50:
        full = [p for p in procs if p.cpu >= 90 and not p.slow]
        if full:
            long = max((toiled or {}).get(p.key, 0) for p in full)
            out.append(Reason(NOTE, tr("Something has used up a whole core {lasting}", lasting=lasting(long)) if long else tr("Something has used up a whole core"), cpu(full), tr("The computer is fine. Only this program may feel slow")))
    growing = [p for p in procs if p.school in gains]
    if growing and not sample.tight:
        out.append(Reason(NOTE, tr("Something keeps taking more memory"), [(name, f"+{size(gains[ps[0].school])}", ps) for name, _, ps in most(growing, lambda p: p.mb, size)], tr("If it still grows much later, it's a leak. Restarting it gives the memory back")))
    looping = [name for name, how in sample.boxes if how == LOOPING]
    if looping:
        out.append(Reason(NOTE, tr("A container keeps restarting") + f" ({', '.join(looping[:3])}{'…' if len(looping) > 3 else ''})", [], tr("docker logs {looping} shows why", looping=looping[0])))
    net = sum(sum(p.net) for p in procs)
    if net >= 2e6:
        out.append(Reason(NOTE, tr("The network is busy ({speed})", speed=speed(net)), most(procs, lambda p: sum(p.net), speed, 5e4), tr("If only the internet is slow, this may be why")))
    return sorted(out, key=lambda r: -r.level)
