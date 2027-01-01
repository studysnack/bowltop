// How Linux is asked. Reads only /proc, the same way as linux.py.
#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static int slurp(const char *path, char *buf, size_t room) {      // Returns the length, or -1
    int fd = open(path, O_RDONLY | O_CLOEXEC), have = 0;
    if (fd < 0) return -1;
    for (ssize_t n; have < (int)room - 1 && (n = read(fd, buf + have, room - 1 - have)) > 0;) have += (int)n;
    close(fd);
    buf[have] = 0;
    return have;
}

static double booted(void) {                        // When the computer was started. Start times count from here
    static char text[1 << 20];                      // Servers with many cores have a lot before the line we want
    char path[] = "/proc/stat";
    if (slurp(path, text, sizeof text) < 0) return 0;
    const char *at = strstr(text, "\nbtime ");
    return at ? atof(at + 7) : 0;
}

static void look(void) {
    DIR *d = opendir("/proc");
    if (!d) return;
    double boot = booted(), tick = (double)sysconf(_SC_CLK_TCK);
    int room = 0;
    for (struct dirent *e; (e = readdir(d));) {
        int pid = atoi(e->d_name), parent;
        char path[64], text[1024], *rest;
        struct stat s;
        unsigned long long user, system, born;
        if (pid <= 0) continue;
        snprintf(path, sizeof path, "/proc/%d", pid);
        if (stat(path, &s) || s.st_uid != getuid()) continue;
        snprintf(path, sizeof path, "/proc/%d/stat", pid);
        if (slurp(path, text, sizeof text) < 0 || !(rest = strrchr(text, ')'))) continue;        // Names can hold parentheses and spaces, so cut at the last one
        if (sscanf(rest + 1, " %*c %d %*d %*d %*d %*d %*u %*u %*u %*u %*u %llu %llu %*d %*d %*d %*d %*d %*d %llu", &parent, &user, &system, &born) != 4) continue;
        if (count == room) {
            Proc *more = realloc(all, sizeof *all * (room = room ? room * 2 : 256));
            if (!more) break;
            all = more;
        }
        all[count++] = (Proc){pid, parent, boot + (double)born / tick, (double)(user + system) / tick};
    }
    closedir(d);
}

static int words(int pid, char *buf, size_t room, char **out, int most) {
    char path[64];
    snprintf(path, sizeof path, "/proc/%d/cmdline", pid);
    int size = slurp(path, buf, room), n = 0;
    if (size <= 0) return out[0] = NULL, 0;         // It has just ended
    while (size > 0 && !buf[size - 1]) size--;      // A program that wrote its own title leaves zeros behind
    for (char *s = buf; n < most && s < buf + size; s += strlen(s) + 1) out[n++] = s;
    if (n < most) out[n] = NULL;                    // The reader stops here
    return n;
}

static double spent(int pid) {
    for (int i = 0; i < count; i++) if (all[i].pid == pid) return all[i].used;
    return 0;
}

static int port_of(int pid) {
    static struct { unsigned long inode; int port; } open_[1024];        // The user's listening sockets. Gathered once
    static int many = -1;
    if (many < 0) {
        const char *tables[] = {"/proc/net/tcp", "/proc/net/tcp6"};
        many = 0;
        for (int k = 0; k < 2; k++) {
            FILE *f = fopen(tables[k], "r");
            char line[512];
            unsigned port, state, uid;
            unsigned long inode;
            while (f && many < 1024 && fgets(line, sizeof line, f))
                if (sscanf(line, " %*d: %*[0-9A-Fa-f]:%x %*[0-9A-Fa-f]:%*x %x %*x:%*x %*x:%*x %*x %u %*d %lu", &port, &state, &uid, &inode) == 4 && state == 0x0A && uid == getuid() && port < PASSING) {        // 0A is LISTEN
                    open_[many].inode = inode;
                    open_[many++].port = (int)port;
                }
            if (f) fclose(f);
        }
    }
    if (!many) return 0;
    char path[64], to[64];
    snprintf(path, sizeof path, "/proc/%d/fd", pid);
    DIR *d = opendir(path);
    int found = 0;
    for (struct dirent *e; d && (e = readdir(d));) {
        ssize_t n = readlinkat(dirfd(d), e->d_name, to, sizeof to - 1);
        unsigned long inode;
        if (n <= 0) continue;
        to[n] = 0;
        if (sscanf(to, "socket:[%lu]", &inode) == 1) for (int i = 0; i < many; i++) if (open_[i].inode == inode && (!found || open_[i].port < found)) found = open_[i].port;
    }
    if (d) closedir(d);
    return found;
}

/// /run/user/ID belongs to the user alone and is emptied at logout. Without it, a folder at home. Never /tmp, where someone else could have put a file of the same name.
static void keep(char *out, size_t room) {
    struct stat s;
    snprintf(out, room, "/run/user/%u", getuid());
    if (!stat(out, &s) && S_ISDIR(s.st_mode) && s.st_uid == getuid()) return;
    const char *home = getenv("HOME");
    snprintf(out, room, "%s/.cache", home ? home : "");
    mkdir(out, 0700);
    snprintf(out, room, "%s/.cache/bowltop", home ? home : "");
    if (!mkdir(out, 0700)) return;
    DIR *d = opendir(out);                          // Nobody empties this one, so clear out what hasn't been written for a day
    for (struct dirent *e; d && (e = readdir(d));)
        if (!strncmp(e->d_name, "bowltop-line-", 13) && !fstatat(dirfd(d), e->d_name, &s, AT_SYMLINK_NOFOLLOW) && time(NULL) - s.st_mtime > 86400) unlinkat(dirfd(d), e->d_name, 0);
    if (d) closedir(d);
}
