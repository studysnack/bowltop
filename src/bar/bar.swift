// The menu bar aquarium. The water level is memory, and the fish are the three apps using the most CPU now.
// Uses nothing that needs permission. To build: swiftc -O bar.swift -o bowltop-bar   (python3 bowltop.py --bar does it for you)
import AppKit

// Looks -----------------------------------------------------------------------
let bodies: [[String]] = [
    ["###.", "####", "###."],
    ["...##...", ".#####..", "#######.", "####-x##", "########", ".#####.."],
    ["....###...", "..######..", ".########.", "##########", "######-x##", "##########", ".########.", "..#####..."],
]
let tails: [(Int, [String])] = [(1, ["#", ".", "#"]), (3, ["#..", "##.", ".##", "##.", "#.."]), (4, ["##.", "###", ".##", "###", "##."])]

struct Ink { let r, g, b, a: CGFloat
    init(_ hex: Int, _ a: CGFloat = 1) { r = CGFloat(hex >> 16 & 255) / 255; g = CGFloat(hex >> 8 & 255) / 255; b = CGFloat(hex & 255) / 255; self.a = a }
    func mix(_ o: Ink, _ t: CGFloat) -> Ink { Ink(r + (o.r - r) * t, g + (o.g - g) * t, b + (o.b - b) * t, a) }
    init(_ r: CGFloat, _ g: CGFloat, _ b: CGFloat, _ a: CGFloat) { self.r = r; self.g = g; self.b = b; self.a = a }
    var cg: CGColor { CGColor(srgbRed: r, green: g, blue: b, alpha: a) }
}

/// From blue-gray to coral as CPU use grows. A little darker on a light menu bar.
func heat(_ cpu: Double, dark: Bool) -> Ink {
    let stops: [(CGFloat, Ink)] = [(0, Ink(0x7E92A5)), (0.45, Ink(0xB4BAB8)), (0.75, Ink(0xE2B48A)), (1, Ink(0xE07A55))]
    let at = CGFloat(min(1, (max(0, cpu) / 100).squareRoot()))
    var out = stops[3].1
    for (low, high) in zip(stops, stops.dropFirst()) where at <= high.0 && at >= low.0 { out = low.1.mix(high.1, (at - low.0) / (high.0 - low.0)); break }
    return dark ? out : out.mix(Ink(0x20262E), 0.28)
}

/// A picture made of dots. The top left is (0, 0).
final class Pad {
    let w, h, scale: Int, c: CGContext
    init(_ w: Int, _ h: Int, scale: Int = 2) {
        self.w = w; self.h = h; self.scale = scale
        c = CGContext(data: nil, width: w * scale, height: h * scale, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    }
    func dot(_ x: Int, _ y: Int, _ ink: Ink, _ wide: Int = 1, _ tall: Int = 1) {
        c.setFillColor(ink.cg)
        c.fill(CGRect(x: x * scale, y: (h - y - tall) * scale, width: wide * scale, height: tall * scale))
    }
    func wipe(_ x: Int, _ y: Int) { c.clear(CGRect(x: x * scale, y: (h - y - 1) * scale, width: scale, height: scale)) }
    var image: NSImage { NSImage(cgImage: c.makeImage()!, size: NSSize(width: w, height: h)) }
}

func size(of fish: Int) -> (Int, Int) { (bodies[fish][0].count + tails[fish].1[0].count - (fish == 0 ? 0 : 1), bodies[fish].count) }

/// The dots of one fish. (x, y, what: "#" body, "b" belly, "x" eye)
func dots(fish: Int, left: Bool, wag: Bool) -> [(Int, Int, Character)] {
    let (wide, _) = size(of: fish), (row, tail) = tails[fish], body = bodies[fish]
    let shift = tail[0].count - (fish == 0 ? 0 : 1), start = fish == 0 ? 0 : max(0, row - tail.count / 2) + (wag ? 0 : 1)
    var out: [(Int, Int, Character)] = []
    for (j, line) in tail.enumerated() { for (i, c) in line.enumerated() where c == "#" { out.append((i, start + j, "#")) } }
    for (j, line) in body.enumerated() {
        for (i, c) in line.enumerated() where c != "." { out.append((i + shift, j, c == "x" ? "x" : fish > 0 && j >= body.count - 2 ? "b" : "#")) }
    }
    return left ? out.map { (wide - 1 - $0.0, $0.1, $0.2) } : out
}

/// around is the water color that fills one dot around the fish, so overlapping ones stay apart. Above top is out of the water and is left alone.
func draw(_ pad: Pad, fish: Int, x: Int, y: Int, left: Bool, wag: Bool, ink: Ink, around: Ink? = nil, top: Int = 0) {
    let spots = dots(fish: fish, left: left, wag: wag), belly = ink.mix(Ink(0xF2F0EA), 0.35)
    if let around {
        let near = Set(spots.flatMap { s in [(-1, 0), (1, 0), (0, -1), (0, 1)].map { [s.0 + $0.0, s.1 + $0.1] } })
        for n in near where y + n[1] > top && y + n[1] < pad.h - 2 && x + n[0] > 0 && x + n[0] < pad.w - 1 {
            pad.wipe(x + n[0], y + n[1])
            pad.dot(x + n[0], y + n[1], around)
        }
    }
    for (i, j, c) in spots { pad.dot(x + i, y + j, c == "x" ? Ink(0x1E252D) : c == "b" ? belly : ink) }
}

// Measuring -------------------------------------------------------------------
let systemNames: Set<String> = ["WindowServer", "init", "kernel_task", "launchd", "loginwindow", "systemd"]
/// Quiet for days and still needed, so one left running isn't called left behind. The same as DATABASES in procs.py.
let databases: Set<String> = ["postgres", "postmaster", "redis-server", "valkey-server", "mysqld", "mariadbd", "mongod", "clickhouse", "clickhouse-server", "clickhouse-serv", "cockroach", "influxd", "neo4j", "sqlservr", "memcached"]
let systemPaths = ["/System/Library/", "/usr/libexec/", "/usr/sbin/", "/sbin/", "/Library/Apple/", "/lib/systemd/", "/usr/lib/systemd/"]

struct Proc { let pid: Int32, ppid: Int32, uid: UInt32, mb: Double, spent: Double, path: String }
struct App { let name: String, uid: UInt32; var cpu = 0.0, mb = 0.0, pids: [Int32] = [], born: [Int32: UInt64] = [:], path = ""
    var key: String { "\(uid)/\(name)" }                       // So it isn't confused with someone else's of the same name
    /// Whether it may be touched. The rules are the same as Proc.system in procs.py.
    var mine: Bool { uid == getuid() && !systemNames.contains(name) && !guarded(path) }
}

func guarded(_ path: String) -> Bool { systemPaths.contains { path.hasPrefix($0) } || path.hasPrefix("/System/") && !path.contains("/Applications/") }

func bundled(_ path: String) -> Bool { path.contains(".app/") && !path.contains("/Python.app/") }

/// One measurement. Made in the background and handed to the main thread whole, so nothing is read while it is being written.
struct Look { var apps: [App] = [], cpu = 0.0, used = 0.0, left: [Left] = [] }

/// A server whose starter is gone. pid is what to close: npm goes on without a port of its own, and the one under it has it.
struct Left { var pid: Int32, born: UInt64, name: String, port: Int, folder: String, server: Int32, holds: UInt64      // server holds the port, and holds is when it started. It may be a child
    var key: String { "\(pid)/\(born)" }
    var under: String { "\(server)/\(holds)" }
}

func run(_ path: String, _ args: [String]) -> (Int32, String) {
    let p = Process(), pipe = Pipe()
    p.executableURL = URL(fileURLWithPath: path); p.arguments = args
    p.standardOutput = pipe; p.standardError = FileHandle.nullDevice; p.standardInput = FileHandle.nullDevice
    do { try p.run() } catch { return (-1, "") }
    let data = pipe.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return (p.terminationStatus, String(decoding: data, as: UTF8.self))
}

/// "1:02:03.45" or "2-03:04:05" to seconds.
func seconds(_ text: Substring) -> Double {
    let days = text.split(separator: "-")
    let clock = (days.last ?? "").split(separator: ":").reduce(0.0) { $0 * 60 + (Double($1) ?? 0) }       // ps may say only "-"
    return clock + (days.count > 1 ? (Double(days[0]) ?? 0) * 86400 : 0)
}

func parse(_ text: String) -> [Proc] {
    text.split(separator: "\n").compactMap { line in
        let f = line.split(separator: " ", maxSplits: 5, omittingEmptySubsequences: true)
        guard f.count == 6, let pid = Int32(f[0]), let ppid = Int32(f[1]), let uid = UInt32(f[2]), let kb = Double(f[3]) else { return nil }
        return Proc(pid: pid, ppid: ppid, uid: uid, mb: kb / 1024, spent: seconds(f[4]), path: String(f[5]).trimmingCharacters(in: .whitespaces))
    }
}

func title(_ path: String) -> String {
    if let at = path.range(of: ".app/"), !path.contains("/Python.app/") {
        let name = String(path[..<at.lowerBound].split(separator: "/").last ?? "")
        return name.hasSuffix(".app") ? String(name.dropLast(4)) : name                     // Some have it twice, like Bitwarden.app.app
    }
    let name = String(path.split(separator: "/").last ?? Substring(path))
    return name.hasPrefix("-") ? String(name.dropFirst()) : name
}

/// Options that take the next word. x.py is the name in python3 -W ignore x.py, not ignore. The same idea as HABITS in procs.py.
let takesNext: Set<String> = ["-W", "-X", "-r", "--require", "--import", "--loader", "--prefix", "--python", "--with"], shells: Set<String> = ["zsh", "bash", "sh", "fish", "nu", "dash", "ash", "tmux", "ksh", "tcsh", "cmd", "powershell", "pwsh"]      // The same as SHELLS in procs.py
let runners: Set<String> = ["python", "python3", "node", "ruby", "perl", "php", "deno", "bun", "java", "uv", "npm", "npx", "sh", "bash", "zsh"]

func runs(_ name: String) -> Bool { runners.contains(name.lowercased()) || name.range(of: #"^python[\d.]+$"#, options: .regularExpression) != nil }

/// train.py from "python3 -u tools/train.py --fast". Empty if unknown.
func script(_ line: [String], shell: Bool) -> String {
    let words = Array(line.dropFirst())
    var i = 0
    while i < words.count {
        let word = words[i]
        if shell ? word.range(of: "^-[A-Za-z]*c$", options: .regularExpression) != nil : ["-c", "-e", "-p", "--eval"].contains(word) { return "" }
        if word == "-m" || word == "-jar", i + 1 < words.count { return words[i + 1].split(separator: "/").last.map(String.init) ?? "" }
        if shell ? word == "-o" || word == "+o" : takesNext.contains(word) { i += 2; continue }
        if !word.hasPrefix("-") { return word.split(separator: "/").last.map(String.init) ?? "" }
        i += 1
    }
    return ""
}

/// The command as words, from the kernel. ps puts only spaces between them, so a script in a folder with spaces would lose its name. Empty if it can't be read. The same as argv in mac.py.
func words(_ pid: Int32) -> [String] {
    var ask: [Int32] = [CTL_KERN, KERN_PROCARGS2, pid], size = Int(sysconf(Int32(_SC_ARG_MAX)))
    var said = [UInt8](repeating: 0, count: size)
    guard sysctl(&ask, 3, &said, &size, nil, 0) == 0, size > 4 else { return [] }
    let many = Int(said[0]) | Int(said[1]) << 8 | Int(said[2]) << 16
    guard many > 0, let end = said[4..<size].firstIndex(of: 0) else { return [] }
    var at = 4 + (end - 4) / 8 * 8 + 8, out: [String] = []      // The zeros after the path only pad to 8 bytes
    while out.count < many, at < size {
        let stop = said[at..<size].firstIndex(of: 0) ?? size
        out.append(String(decoding: said[at..<stop], as: UTF8.self))
        at = stop + 1
    }
    return out
}

/// The same memory as Activity Monitor (MB). nil for other users' processes, which can't be read.
func footprint(_ pid: Int32) -> Double? {
    var info = rusage_info_v2()
    let failed = withUnsafeMutablePointer(to: &info) { $0.withMemoryRebound(to: rusage_info_t?.self, capacity: 1) { proc_pid_rusage(pid, RUSAGE_INFO_V2, $0) } }
    return failed == 0 ? Double(info.ri_phys_footprint) / 1_048_576 : nil
}

func about(_ pid: Int32) -> proc_bsdinfo? {
    var info = proc_bsdinfo()
    let size = Int32(MemoryLayout<proc_bsdinfo>.size)
    return proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &info, size) == size ? info : nil
}

/// The lowest port it listens on. Leaves out the ones the system hands out by itself, as Proc.server in procs.py does.
func port(_ pid: Int32) -> Int? {
    let one = MemoryLayout<proc_fdinfo>.stride, room = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, nil, 0)
    if room <= 0 { return nil }
    var fds = [proc_fdinfo](repeating: proc_fdinfo(), count: Int(room) / one + 8)
    let got = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, &fds, Int32(fds.count * one)), size = Int32(MemoryLayout<socket_fdinfo>.size)
    return fds.prefix(max(0, Int(got)) / one).compactMap { fd -> Int? in
        var s = socket_fdinfo()
        guard fd.proc_fdtype == UInt32(PROX_FDTYPE_SOCKET), proc_pidfdinfo(pid, fd.proc_fd, PROC_PIDFDSOCKETINFO, &s, size) == size,
              s.psi.soi_kind == Int32(SOCKINFO_TCP), s.psi.soi_proto.pri_tcp.tcpsi_state == Int32(TSI_S_LISTEN) else { return nil }
        return Int(UInt16(truncatingIfNeeded: s.psi.soi_proto.pri_tcp.tcpsi_ini.insi_lport).byteSwapped)
    }.min().flatMap { $0 < 49152 ? $0 : nil }
}

/// The folder it runs in, with ~ for home. Empty if there is nothing to tell.
func folder(_ pid: Int32) -> String {
    var info = proc_vnodepathinfo()
    let size = Int32(MemoryLayout<proc_vnodepathinfo>.size)
    guard proc_pidinfo(pid, PROC_PIDVNODEPATHINFO, 0, &info, size) == size else { return "" }
    let path = withUnsafeBytes(of: &info.pvi_cdir.vip_path) { String(decoding: $0.prefix { $0 != 0 }, as: UTF8.self) }
    return path == "/" ? "" : (path as NSString).abbreviatingWithTildeInPath
}

/// When it started, in microseconds. A number used again belongs to one that started later.
func born(_ pid: Int32) -> UInt64 { about(pid).map { $0.pbi_start_tvsec * 1_000_000 + $0.pbi_start_tvusec } ?? 0 }

final class Meter {
    private var scripts: [Int32: (String, String)] = [:]      // For each process (path, script name)

    /// python and node are called by what they run. Only new ones are asked about.
    private func learn(_ procs: [Proc]) {
        let some = procs.filter { runs(title($0.path)) }
        let new = some.filter { scripts[$0.pid]?.0 != $0.path }
        scripts = scripts.filter { old in some.contains { $0.pid == old.key } }
        if new.isEmpty { return }
        let paths = Dictionary(new.map { ($0.pid, $0.path) }, uniquingKeysWith: { a, _ in a })
        for line in run("/bin/ps", ["-wwo", "pid=,args=", "-p", new.map { String($0.pid) }.joined(separator: ",")]).1.split(separator: "\n") {
            let f = line.split(separator: " ", maxSplits: 1, omittingEmptySubsequences: true)
            guard f.count == 2, let pid = Int32(f[0]), let path = paths[pid] else { continue }
            let whole = words(pid), line = whole.count > 1 ? whole : f[1].split(separator: " ").map(String.init)        // A single word is often a title the program wrote over itself
            scripts[pid] = (path, script(line, shell: shells.contains(title(path))))
        }
    }

    let total = Double(ProcessInfo.processInfo.physicalMemory)
    private let host = mach_host_self()                       // Asked once, because every answer would have to be given back
    private var cpu = 0.0, used = 0.0
    private var before: [Int32: (Double, String)] = [:], at = 0.0, ticks: (Double, Double) = (0, 0)

    /// CPU is known from the second time on. May be called in the background. nil if ps didn't answer: nobody has ended then.
    func sample() -> Look? {
        let (code, said) = run("/bin/ps", ["-Axwwo", "pid=,ppid=,uid=,rss=,time=,comm="]), procs = parse(said)
        if code != 0 || procs.isEmpty { return nil }
        let now = ProcessInfo.processInfo.systemUptime, gone = now - at
        learn(procs)
        var found: [String: App] = [:]
        for p in procs where p.pid != getpid() && !p.path.hasSuffix("/ps") && p.path != "ps" {
            let known = scripts[p.pid]?.1 ?? "", name = known.isEmpty ? title(p.path) : known, key = "\(p.uid)/\(name)"
            var app = found[key] ?? App(name: name, uid: p.uid)
            if let old = before[p.pid], old.1 == p.path, at > 0 { app.cpu += max(0, p.spent - old.0) / gone * 100 }
            if app.pids.isEmpty || p.path.contains(".app/Contents/MacOS/") { app.path = p.path }
            app.mb += (p.uid == getuid() ? footprint(p.pid) : nil) ?? p.mb; app.pids.append(p.pid); app.born[p.pid] = born(p.pid)
            found[key] = app
        }
        before = Dictionary(procs.map { ($0.pid, ($0.spent, $0.path)) }, uniquingKeysWith: { a, _ in a })
        at = now
        whole()
        return Look(apps: found.values.sorted { ($0.cpu, $0.mb) > ($1.cpu, $1.mb) }, cpu: cpu, used: used, left: forgotten(procs))
    }

    private var cared: [String: Bool] = [:]                    // Whether launchd looks after it. It doesn't change, so each is asked about once

    /// Servers left behind. The rules are those of mark_orphans in procs.py. launchd is asked last, and only about one with a port.
    private func forgotten(_ procs: [Proc]) -> [Left] {
        let alive = Set(procs.map(\.pid)), under = Dictionary(grouping: procs, by: \.ppid)
        var out: [Left] = [], new: [String: Bool] = [:]
        for p in procs where p.ppid == 1 && p.uid == getuid() && p.pid != getpid() && !guarded(p.path) && !systemNames.contains(title(p.path)) && !databases.contains(title(p.path).lowercased()) && !bundled(p.path) {
            guard let i = about(p.pid), i.pbi_status != UInt32(SZOMB), i.pbi_flags & UInt32(PROC_FLAG_SLEADER) == 0,
                  i.pbi_pgid == UInt32(p.pid) || !alive.contains(Int32(bitPattern: i.pbi_pgid)),
                  !(i.pbi_flags & UInt32(PROC_FLAG_CONTROLT) != 0 && shells.contains(title(p.path))) else { continue }
            var family = [p], at = 0
            while at < family.count { family += (under[family[at].pid] ?? []).filter { q in !family.contains { $0.pid == q.pid } }; at += 1 }
            guard let (server, port) = family.lazy.filter({ !bundled($0.path) }).compactMap({ q in port(q.pid).map { (q, $0) } }).first else { continue }
            let known = scripts[server.pid]?.1 ?? "", one = Left(pid: p.pid, born: i.pbi_start_tvsec * 1_000_000 + i.pbi_start_tvusec, name: known.isEmpty ? title(server.path) : known, port: port, folder: folder(server.pid), server: server.pid, holds: born(server.pid))
            if new[one.key] == nil { new[one.key] = cared[one.key] ?? looksAfter(p.pid) }
            if new[one.key] == false { out.append(one) }
        }
        cared = new
        return out.sorted { $0.port < $1.port }
    }

    /// nil if launchd didn't answer. Then it isn't called left behind, and is asked about again.
    private func looksAfter(_ pid: Int32) -> Bool? {
        let (code, said) = run("/bin/launchctl", ["list"])
        return code == 0 && !said.isEmpty ? said.split(separator: "\n").contains { $0.hasPrefix("\(pid)\t") } : nil
    }

    /// Asks it to quit, or ends it at once. Checks again that it is the same one. Called on the same queue as sample.
    func close(_ one: Left, force: Bool) {
        guard let i = about(one.pid), i.pbi_uid == getuid(), one.born != 0, born(one.pid) == one.born else { return }
        if force { kill(one.pid, SIGKILL); return }
        let path = parse(run("/bin/ps", ["-wwo", "pid=,ppid=,uid=,rss=,time=,comm=", "-p", String(one.pid)]).1).first?.path ?? ""
        if shells.contains(title(path)) { kill(one.pid, SIGHUP) }        // Shells pretend not to hear the quit signal
        kill(one.pid, SIGTERM)
        if i.pbi_status == UInt32(SSTOP) { kill(one.pid, SIGCONT) }      // Something stopped must be woken up to hear it
    }

    /// Excludes ones that ended and whose number went to another, and any the system needs that only share the name. Called on the same queue (work) as sample.
    func still(_ a: App) -> [Int32] {
        parse(run("/bin/ps", ["-Axwwo", "pid=,ppid=,uid=,rss=,time=,comm="]).1)
            .filter { p in p.uid == getuid() && !guarded(p.path) && (a.born[p.pid] ?? 0) != 0 && a.born[p.pid] == born(p.pid) }.map(\.pid)
    }

    private func whole() {
        var load = host_cpu_load_info(), n = mach_msg_type_number_t(MemoryLayout<host_cpu_load_info>.size / 4)
        _ = withUnsafeMutablePointer(to: &load) { $0.withMemoryRebound(to: integer_t.self, capacity: Int(n)) { host_statistics(host, HOST_CPU_LOAD_INFO, $0, &n) } }
        let t = load.cpu_ticks, idle = Double(t.2), all = Double(t.0) + Double(t.1) + Double(t.2) + Double(t.3)
        if ticks.1 > 0, all > ticks.1 { cpu = 100 * (1 - (idle - ticks.0) / (all - ticks.1)) }
        ticks = (idle, all)
        var vm = vm_statistics64(), m = mach_msg_type_number_t(MemoryLayout<vm_statistics64>.size / 4)
        _ = withUnsafeMutablePointer(to: &vm) { $0.withMemoryRebound(to: integer_t.self, capacity: Int(m)) { host_statistics64(host, HOST_VM_INFO64, $0, &m) } }
        used = Double(UInt64(vm.internal_page_count) - min(UInt64(vm.internal_page_count), UInt64(vm.purgeable_count)) + UInt64(vm.wire_count) + UInt64(vm.compressor_page_count)) * Double(vm_kernel_page_size)
    }

    /// Reasons it may be slow, worst first.
    func reasons(cpu: Double) -> [String] {
        var out: [String] = [], level: Int32 = 1, n = 4
        let hot = ProcessInfo.processInfo.thermalState
        if hot == .serious || hot == .critical { out.append(tr("The Mac is hot and slowed down")) }
        if sysctlbyname("kern.memorystatus_vm_pressure_level", &level, &n, nil, 0) == 0, level > 1 { out.append(level > 2 ? tr("Memory has run short") : tr("Memory is tight")) }
        if cpu >= 80 { out.append(tr("Nearly all of the CPU is in use")) }
        if ProcessInfo.processInfo.isLowPowerModeEnabled { out.append(tr("Low power mode makes everything run slower")) }
        return out
    }
}

/// The words of the language bowltop runs in, from its file in src/locales. bowltop says where that is. Without one it is English.
let words: [String: String] = {
    guard let path = ProcessInfo.processInfo.environment["BOWLTOP_WORDS"], let data = FileManager.default.contents(atPath: path) else { return [:] }
    return (try? JSONSerialization.jsonObject(with: data) as? [String: Any])?["menu bar"] as? [String: String] ?? [:]
}()
/// What to show, looked up by the English
func tr(_ en: String) -> String { words[en].flatMap { $0.isEmpty ? nil : $0 } ?? en }

func ago(_ born: UInt64) -> String {
    let s = max(0, Int(Date().timeIntervalSince1970) - Int(born / 1_000_000))
    if s < 60 { return String(format: tr("%ds"), s) }
    if s < 3600 { return String(format: tr("%dm"), s / 60) }
    if s < 86400 { return s % 3600 < 60 ? String(format: tr("%dh"), s / 3600) : String(format: tr("%dh %dm"), s / 3600, s % 3600 / 60) }
    return s % 86400 < 3600 ? String(format: tr("%dd"), s / 86400) : String(format: tr("%dd %dh"), s / 86400, s % 86400 / 3600)
}

func memory(_ mb: Double) -> String { mb >= 1000 ? String(format: "%.1fGB", mb / 1024) : String(format: "%.0fMB", mb) }

// Aquarium --------------------------------------------------------------------
struct Swimmer { var key: String, cpu = 0.0, size = 0, x = 0.0, left = false, lane = 0, beat = 0.0 }

final class Tank {
    static let wide = 38, tall = 18
    var fish: [Swimmer] = [], level = 0.6, time = 0.0, light = false        // The light means a server was left behind

    /// The three apps using most. Fish already there keep their places.
    func stock(_ apps: [App], level: Double) {
        self.level = level
        let top = apps.filter { $0.cpu >= 0.5 }.prefix(3)
        var free = Set(0..<3).subtracting(fish.filter { f in top.contains { $0.key == f.key } }.map(\.lane))
        fish = top.enumerated().map { k, a in
            var f = fish.first { $0.key == a.key } ?? Swimmer(key: a.key, x: Double((k * 13 + 4) % 26), left: k % 2 == 1, lane: free.removeFirst(at: 0))
            f.cpu = a.cpu
            f.size = k == 0 && a.cpu >= 40 ? 1 : 0
            return f
        }
    }

    func step(_ dt: Double) {
        time += dt
        for i in fish.indices {
            let wide = Double(size(of: fish[i].size).0), room = Double(Tank.wide - 4) - wide
            let speed = 1 + min(5, fish[i].cpu / 25)
            fish[i].x += (fish[i].left ? -1 : 1) * speed * dt
            if fish[i].x <= 0 { fish[i].x = 0; fish[i].left = false }
            if fish[i].x >= room { fish[i].x = room; fish[i].left = true }
            fish[i].beat += dt * (0.5 + min(1.5, fish[i].cpu / 80))
        }
    }

    /// The wave moves only twice a second.
    var wave: Double { (time * 2).rounded(.down) / 2 }

    /// If this is the same, so is the picture.
    func look(dark: Bool) -> String {
        "\(dark) \(light) \(wave) \(Int(level * 40)) " + fish.map { "\(Int($0.x)),\($0.lane),\($0.size),\($0.left),\(Int($0.beat * 2) % 2),\(Int($0.cpu / 5))" }.joined(separator: " ")
    }

    func picture(dark: Bool, scale: Int = 2) -> NSImage {
        let pad = Pad(Tank.wide, Tank.tall, scale: scale), w = Tank.wide, h = Tank.tall
        let glass = dark ? Ink(0xDCDFE4, 0.55) : Ink(0x2A3038, 0.55), water = dark ? Ink(0x6F9DBD) : Ink(0x3F7296)
        let deepWater = Ink(water.r, water.g, water.b, dark ? 0.24 : 0.18)
        let top = h - 3 - Int((Double(h - 5) * min(1, max(0.25, level))).rounded())
        for x in 1..<(w - 1) {
            let y = top + Int((0.9 * sin(Double(x) / 3.2 + wave * 1.3)).rounded())
            let floor = x < 3 || x > w - 4 ? h - 2 : h - 1
            pad.dot(x, max(0, y), water)
            if y + 1 < floor { pad.dot(x, y + 1, deepWater, 1, floor - y - 1) }
        }
        pad.dot(0, 1, glass, 1, h - 3); pad.dot(w - 1, 1, glass, 1, h - 3)
        pad.dot(1, h - 2, glass); pad.dot(w - 2, h - 2, glass); pad.dot(2, h - 1, glass, w - 4)
        let low = h - 2, deep = max(3, low - top - 2)
        for f in fish.sorted(by: { $0.size < $1.size }) {
            let tall = size(of: f.size).1
            let y = min(low - tall, top + 2 + (deep - tall) * f.lane / 2)
            draw(pad, fish: f.size, x: 2 + Int(f.x), y: max(top + 1, y), left: f.left, wag: Int(f.beat * 2) % 2 == 0, ink: heat(f.cpu, dark: dark), around: deepWater, top: top + 1)
        }
        if fish.isEmpty { draw(pad, fish: 0, x: 15, y: low - 4, left: false, wag: false, ink: dark ? Ink(0x6B7884) : Ink(0x6B7884)) }
        if light { pad.dot(w - 5, 0, dark ? Ink(0xF2C14E) : Ink(0xC98A00), 3, 3) }
        return pad.image
    }
}

extension Set where Element == Int { mutating func removeFirst(at _: Int) -> Int { let n = self.min() ?? 0; remove(n); return n } }

// Menu ------------------------------------------------------------------------
final class Bar: NSObject, NSApplicationDelegate, NSMenuDelegate {
    let item = NSStatusBar.system.statusItem(withLength: CGFloat(Tank.wide + 8)), meter = Meter(), tank = Tank(), menu = NSMenu()
    var look = Look()                                          // The last measurement. Only the main thread touches it
    let work = DispatchQueue(label: "measure", qos: .utility)
    var asked: Set<String> = []                                // Asked to quit. If still here, the next time is by force
    var slowed: [Int32: UInt64] = [:]                          // What was slowed here, as (number, when it started). By name, one started again would count too
    var asleep = false, open = false, measured = 0.0, busy = false, shown = "", timer: Timer?

    func applicationDidFinishLaunching(_: Notification) {
        menu.delegate = self
        menu.autoenablesItems = false
        item.menu = menu
        item.button?.setAccessibilityLabel("bowltop")
        paint()
        measure()
        let t = Timer(timeInterval: 0.33, repeats: true) { [weak self] _ in self?.tick() }
        t.tolerance = 0.05
        RunLoop.main.add(t, forMode: .common)
        timer = t
        let space = NSWorkspace.shared.notificationCenter
        space.addObserver(forName: NSWorkspace.screensDidSleepNotification, object: nil, queue: .main) { [weak self] _ in self?.asleep = true }
        space.addObserver(forName: NSWorkspace.screensDidWakeNotification, object: nil, queue: .main) { [weak self] _ in self?.asleep = false }
    }

    func tick() {
        if asleep { return }                                 // Rest while the display is off
        let now = ProcessInfo.processInfo.systemUptime
        if now - measured > (open ? 2 : 8) { measure() }
        tank.step(0.33)
        paint()
    }

    func paint() {
        guard let button = item.button else { return }
        let dark = button.effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) != .aqua, now = tank.look(dark: dark)
        if now == shown { return }
        shown = now
        button.image = tank.picture(dark: dark)
    }

    func measure() {
        measured = ProcessInfo.processInfo.systemUptime
        if busy { return }
        busy = true
        work.async { [self] in
            let now = meter.sample()
            DispatchQueue.main.async { [self] in
                busy = false
                guard let now else { return }
                look = now
                tank.stock(look.apps, level: look.used / meter.total)
                show()
                if open { fill() }
            }
        }
    }

    func show() {
        tank.light = !look.left.isEmpty
        asked.formIntersection(look.left.flatMap { [$0.key, $0.under] })
        slowed = slowed.filter { one in look.apps.contains { $0.born[one.key] == one.value } }
        item.button?.toolTip = look.left.first.map { "\($0.name) :\($0.port) " + (look.left.count > 1 ? String(format: tr("and %d more left behind"), look.left.count - 1) : tr("was left behind")) }
    }

    func menuWillOpen(_: NSMenu) { open = true; fill(); measure() }
    func menuDidClose(_: NSMenu) { open = false }

    /// Name, CPU and memory, lined up.
    func row(_ a: App) -> NSAttributedString {
        let style = NSMutableParagraphStyle()
        style.tabStops = [NSTextTab(textAlignment: .right, location: 210), NSTextTab(textAlignment: .right, location: 280)]
        let font = NSFont.menuFont(ofSize: 0), figures = NSFont.monospacedDigitSystemFont(ofSize: font.pointSize, weight: .regular)
        let name = a.name.count > 22 ? a.name.prefix(21) + "…" : Substring(a.name)
        let out = NSMutableAttributedString(string: String(name), attributes: [.font: font, .paragraphStyle: style])
        out.append(NSAttributedString(string: String(format: "\t%.0f%%", a.cpu), attributes: [.font: figures, .paragraphStyle: style]))
        out.append(NSAttributedString(string: "\t" + memory(a.mb), attributes: [.font: figures, .paragraphStyle: style, .foregroundColor: NSColor.secondaryLabelColor]))
        return out
    }

    func icon(_ a: App) -> NSImage {
        let size = a.mb > 1500 ? 2 : a.mb > 300 ? 1 : 0, (wide, tall) = bowltopSize(size), pad = Pad(14, 12)
        draw(pad, fish: size, x: (14 - wide) / 2, y: (12 - tall) / 2, left: false, wag: true, ink: heat(a.cpu, dark: NSApp.effectiveAppearance.bestMatch(from: [.aqua, .darkAqua]) == .darkAqua))
        return pad.image
    }

    /// Keeps existing rows and changes only their text, so the highlighted row doesn't jump while the menu is open.
    func fill() {
        var want: [NSMenuItem] = []
        func add(_ title: String, _ action: Selector? = nil, on: Bool = false) -> NSMenuItem {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: "")
            i.target = self; i.isEnabled = action != nil || on
            want.append(i)
            return i
        }
        _ = add(String(format: tr("CPU %.0f%%   RAM %.0f/%.0fGB"), look.cpu, look.used / 1_073_741_824, meter.total / 1_073_741_824))
        for r in meter.reasons(cpu: look.cpu) { _ = add("● " + r) }
        if !look.left.isEmpty {
            want.append(.separator())
            _ = add(tr("Left behind"))
            for one in look.left.prefix(6) { add("\(one.name.count > 28 ? one.name.prefix(27) + "…" : Substring(one.name)) :\(one.port)", on: true).submenu = choices(one) }
        }
        want.append(.separator())
        for a in look.apps.prefix(7) {
            let i = add(a.name, on: true)
            i.attributedTitle = row(a); i.image = icon(a)
            let sub = NSMenu()
            sub.autoenablesItems = false
            func more(_ title: String, _ action: Selector?) {
                let s = NSMenuItem(title: title, action: action, keyEquivalent: "")
                s.target = self; s.representedObject = a; s.isEnabled = action != nil
                sub.addItem(s)
            }
            if a.mine {
                more(isSlow(a) ? tr("Back to full speed") : tr("Slow down"), #selector(slow(_:)))
                if NSWorkspace.shared.runningApplications.contains(where: { a.pids.contains($0.processIdentifier) && $0.activationPolicy == .regular }) { more(tr("Quit"), #selector(quit(_:))) }
            } else { more(tr("macOS needs this one, so it's left alone"), nil) }
            i.submenu = sub
        }
        want.append(.separator())
        _ = add(tr("Open the big aquarium"), #selector(big))
        _ = add(tr("Remove from menu bar"), #selector(bye))
        if open, menu.items.count == want.count, zip(menu.items, want).allSatisfy({ $0.isSeparatorItem == $1.isSeparatorItem }) {
            for (old, new) in zip(menu.items, want) where !old.isSeparatorItem && menu.highlightedItem !== old {
                old.title = new.title; old.attributedTitle = new.attributedTitle; old.image = new.image; old.action = new.action
                let sub = new.submenu; new.submenu = nil; old.submenu = sub
            }
        } else if !open || menu.highlightedItem == nil || menu.items.isEmpty {        // Rows moving away would close the branch being read. It's made anew at the next measurement
            menu.removeAllItems()
            want.forEach(menu.addItem)
        }
    }

    /// The end of a long folder, which tells more than its start. The same as brief in tray.py.
    func brief(_ place: String, _ room: Int = 40) -> String {
        if place.count <= room { return place }
        var parts = place.split(separator: "/", omittingEmptySubsequences: false).map(String.init)
        while parts.count > 1, parts.joined(separator: "/").count > room - 2 { parts.removeFirst() }
        let rest = parts.joined(separator: "/")
        return "…/" + (rest.count > room - 2 ? rest.prefix(room - 3) + "…" : rest)
    }

    /// Asks once more before killing, and the first answer is not to.
    func choices(_ one: Left) -> NSMenu {
        let force = asked.contains(one.key) && asked.contains(one.under)
        func menu(_ rows: [(String, Selector?)]) -> NSMenu {
            let m = NSMenu()
            m.autoenablesItems = false
            for (title, action) in rows {
                let i = title.isEmpty ? NSMenuItem.separator() : NSMenuItem(title: title, action: action, keyEquivalent: "")
                i.target = self; i.representedObject = one; i.isEnabled = action != nil
                m.addItem(i)
            }
            return m
        }
        var rows: [(String, Selector?)] = []                  // One by one. As a single expression, some versions of Swift give up on it
        if !one.folder.isEmpty { rows.append((brief(one.folder), nil)) }
        rows.append((String(format: tr("Running for %@"), ago(one.born)), nil))
        if force { rows.append((tr("Asked to quit, but it's still running"), nil)) }
        rows.append(("", nil))
        if !databases.contains(one.name.lowercased()) { rows.append((tr("Open in the browser"), #selector(browse(_:)))) }
        rows.append((force ? tr("Force kill") : tr("Kill"), nil))
        let out = menu(rows)
        out.items.last?.isEnabled = true
        out.items.last?.submenu = menu([(tr("Unsaved work may be lost"), nil), (tr("Don't kill"), #selector(leave)), (tr("Kill it"), #selector(end(_:)))])
        return out
    }

    @objc func leave() {}

    @objc func browse(_ sender: NSMenuItem) {
        if let one = sender.representedObject as? Left, let url = URL(string: "http://localhost:\(one.port)") { NSWorkspace.shared.open(url) }
    }

    /// A shell or npm may end without telling the server under it, which was the one the user meant. So that is asked as well.
    func follow(_ one: Left, _ server: Left, force: Bool, tries: Int = 4) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [self] in
            work.async { [self] in
                if born(server.pid) != server.born { return }
                let gone = born(one.pid) != one.born
                if gone { meter.close(server, force: force); Thread.sleep(forTimeInterval: 0.5) }
                DispatchQueue.main.async { [self] in
                    if gone { asked.insert(server.key); measure() } else if tries > 1 { follow(one, server, force: force, tries: tries - 1) }
                }
            }
        }
    }

    @objc func end(_ sender: NSMenuItem) {
        guard let seen = sender.representedObject as? Left else { return }
        guard let one = look.left.first(where: { $0.key == seen.key && $0.port == seen.port && $0.name == seen.name }) else { return measure() }       // A shell may have gone on to start something else since the menu was opened
        let force = asked.contains(one.key) && asked.contains(one.under)
        asked.formUnion([one.key, one.under])
        work.async { [self] in
            var server = one
            server.pid = one.server; server.born = one.holds       // The one that was seen, even if its number has gone to another since
            meter.close(one, force: force)
            if server.pid != one.pid, server.born != 0 { follow(one, server, force: force) }
            Thread.sleep(forTimeInterval: 0.5)                 // Give it a moment before looking again
            DispatchQueue.main.async { self.measure() }
        }
    }

    func isSlow(_ a: App) -> Bool { a.born.contains { slowed[$0.key] == $0.value } }

    /// Only those slowed here. Another of the same name may be slow for a reason of its own.
    func slowedOnes(_ a: App) -> App {
        var some = a
        some.born = a.born.filter { slowed[$0.key] == $0.value }
        return some
    }

    @objc func slow(_ sender: NSMenuItem) {
        guard let a = sender.representedObject as? App, a.mine else { return }        // As it was when the menu was drawn. One started again since then is another
        let on = !isSlow(a)
        let some = on ? a : slowedOnes(a)
        work.async { [self] in for pid in meter.still(some) { _ = run("/usr/sbin/taskpolicy", [on ? "-b" : "-B", "-p", String(pid)]) } }
        for (pid, born) in some.born { slowed[pid] = on ? born : nil }
    }

    /// The same as ⌘Q. If there is something to save, the app asks.
    @objc func quit(_ sender: NSMenuItem) {
        guard let a = sender.representedObject as? App, a.mine else { return }
        work.async { [self] in
            let sure = meter.still(a)
            DispatchQueue.main.async { NSWorkspace.shared.runningApplications.filter { sure.contains($0.processIdentifier) && $0.activationPolicy == .regular }.forEach { $0.terminate() } }
        }
    }

    @objc func big() {
        guard let file = ProcessInfo.processInfo.environment["BOWLTOP_OPEN"] else { return }        // The compiled program lives outside the install folder, so bowltop.py tells it
        NSWorkspace.shared.open(URL(fileURLWithPath: file))
    }

    @objc func bye() { NSApp.terminate(nil) }

    /// Once this is gone there is nowhere to undo it, so what was slowed here goes back to full speed.
    func applicationWillTerminate(_: Notification) {
        work.sync { for a in look.apps where a.mine && isSlow(a) { for pid in meter.still(slowedOnes(a)) { _ = run("/usr/sbin/taskpolicy", ["-B", "-p", String(pid)]) } } }
    }
}

func bowltopSize(_ n: Int) -> (Int, Int) { size(of: n) }

// Start -----------------------------------------------------------------------
let args = Array(CommandLine.arguments.dropFirst())
if args.first == "--once" {                                  // Text only
    let m = Meter()
    _ = m.sample(); Thread.sleep(forTimeInterval: 1.5); let now = m.sample() ?? Look()
    print(String(format: tr("CPU %.0f%% RAM %.1f/%.0fGB"), now.cpu, now.used / 1_073_741_824, m.total / 1_073_741_824), m.reasons(cpu: now.cpu).joined(separator: ", "))
    for a in now.apps.prefix(7) { print(String(format: "%5.1f%%  %@  ", a.cpu, memory(a.mb)) + a.name + (a.mine ? "" : " (macOS)")) }
} else if args.first == "--shot", args.count > 1 {           // The picture to a file. It doesn't capture the screen
    let cases: [([App], Double)] = [([], 0.3), ([App(name: "a", uid: 501, cpu: 6)], 0.45), ([App(name: "a", uid: 501, cpu: 70), App(name: "b", uid: 501, cpu: 12), App(name: "c", uid: 501, cpu: 4)], 0.63),
                                    ([App(name: "a", uid: 501, cpu: 480), App(name: "b", uid: 501, cpu: 95), App(name: "c", uid: 501, cpu: 40)], 0.95)]
    let s = 8, sheet = CGContext(data: nil, width: (Tank.wide + 6) * s * cases.count, height: (Tank.tall + 6) * s * 2, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!
    for (row, dark) in [true, false].enumerated() {
        sheet.setFillColor((dark ? Ink(0x23272E) : Ink(0xEDEFF2)).cg)
        sheet.fill(CGRect(x: 0, y: (1 - row) * (Tank.tall + 6) * s, width: sheet.width, height: (Tank.tall + 6) * s))
        for (k, c) in cases.enumerated() {
            let tank = Tank()
            tank.stock(c.0, level: c.1); tank.light = k == 2
            for _ in 0..<9 { tank.step(0.16) }
            var box = CGRect(x: 0, y: 0, width: Tank.wide, height: Tank.tall)
            let picture = tank.picture(dark: dark, scale: s).cgImage(forProposedRect: &box, context: nil, hints: nil)!
            sheet.draw(picture, in: CGRect(x: (k * (Tank.wide + 6) + 3) * s, y: ((1 - row) * (Tank.tall + 6) + 3) * s, width: Tank.wide * s, height: Tank.tall * s))
        }
    }
    try! NSBitmapImageRep(cgImage: sheet.makeImage()!).representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: args[1]))
} else if args.first == "--menu" {                           // Checks the text for the menu
    _ = NSApplication.shared
    let bar = Bar()
    _ = bar.meter.sample(); Thread.sleep(forTimeInterval: 1.5); bar.look = bar.meter.sample() ?? Look()
    for round in 0..<2 {                                      // Including changes while it is open
        bar.open = round == 1
        bar.fill()
    }
    func says(_ m: NSMenu) -> String { m.items.map { $0.title + ($0.submenu.map { " (" + says($0) + ")" } ?? "") }.joined(separator: " / ") }
    for i in bar.menu.items { print(i.isSeparatorItem ? "---" : (i.attributedTitle?.string ?? i.title) + (i.submenu.map { " > " + says($0) } ?? "") + (i.isEnabled ? "" : tr(" (text only)"))) }
} else {
    let app = NSApplication.shared, bar = Bar()
    app.setActivationPolicy(.accessory)
    app.delegate = bar
    app.run()
}
