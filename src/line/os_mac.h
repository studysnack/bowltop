// How macOS is asked.
#include <arpa/inet.h>
#include <libproc.h>
#include <mach/mach_time.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

static void look(void) {
    int name[] = {CTL_KERN, KERN_PROC, KERN_PROC_UID, getuid()};
    size_t size = 0;
    if (sysctl(name, 4, NULL, &size, NULL, 0)) return;
    size += 64 * sizeof(struct kinfo_proc);
    struct kinfo_proc *some = malloc(size);
    if (sysctl(name, 4, some, &size, NULL, 0)) return;
    count = (int)(size / sizeof *some);
    all = malloc(sizeof *all * (count + 1));
    for (int i = 0; i < count; i++)
        all[i] = (Proc){some[i].kp_proc.p_pid, some[i].kp_eproc.e_ppid, some[i].kp_proc.p_starttime.tv_sec + some[i].kp_proc.p_starttime.tv_usec / 1e6, 0};
    free(some);
}

/// The command line split into words with NULs. Returns the number of words
static int words(int pid, char *buf, size_t room, char **out, int most) {
    int name[] = {CTL_KERN, KERN_PROCARGS2, pid};
    size_t size = room - 1;
    if (sysctl(name, 3, buf, &size, NULL, 0) || size <= sizeof(int)) return 0;
    buf[size] = 0;
    int total, n = 0;
    memcpy(&total, buf, sizeof total);
    char *s = buf + sizeof total, *end = buf + size;
    s += strlen(s) / 8 * 8 + 8;                     // The executable's place. Skip only the padding to 8 bytes, or environment variables get read too
    for (; n < total && n < most && s < end; s += strlen(s) + 1) out[n++] = s;
    if (n < most) out[n] = NULL;                    // The reader stops here
    return n;
}

static double spent(int pid) {                      // CPU used so far, in seconds
    static mach_timebase_info_data_t t;
    struct proc_taskinfo info;
    if (!t.denom) mach_timebase_info(&t);
    if (proc_pidinfo(pid, PROC_PIDTASKINFO, 0, &info, sizeof info) != sizeof info) return 0;
    return (double)(info.pti_total_user + info.pti_total_system) * t.numer / t.denom / 1e9;
}

static int port_of(int pid) {
    int found = 0;
    struct proc_fdinfo fds[1024];
    int n = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, fds, sizeof fds) / (int)sizeof *fds;
    for (int i = 0; i < n; i++) {
        struct socket_fdinfo s;
        if (fds[i].proc_fdtype != PROX_FDTYPE_SOCKET || proc_pidfdinfo(pid, fds[i].proc_fd, PROC_PIDFDSOCKETINFO, &s, sizeof s) < (int)sizeof s) continue;
        if (s.psi.soi_kind == SOCKINFO_TCP && s.psi.soi_proto.pri_tcp.tcpsi_state == TSI_S_LISTEN) {
            int port = ntohs((unsigned short)s.psi.soi_proto.pri_tcp.tcpsi_ini.insi_lport);
            if (port < PASSING && (!found || port < found)) found = port;
        }
    }
    return found;
}

static void keep(char *out, size_t room) {
    if (!confstr(_CS_DARWIN_USER_TEMP_DIR, out, room)) snprintf(out, room, "/tmp");
    size_t n = strlen(out);
    if (n > 1 && out[n - 1] == '/') out[n - 1] = 0;
}
