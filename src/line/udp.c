// Counts how much UDP each port of this computer carries, for bowltop --udp on Linux. The kernel keeps no such count, so this looks at
// the packets go by. That needs one permission (CAP_NET_RAW), and it is this small program that gets it, never bowltop itself.
//
// It reads only the headers: the kernel cuts everything off after 64 bytes, and only addresses, ports and lengths are looked at.
// Nothing is stored or sent. For each line it is asked on, it answers "port received sent" for the ports used since last time, then ".".
#define _GNU_SOURCE                                              // recvmmsg
#include <arpa/inet.h>
#include <errno.h>
#include <ifaddrs.h>
#include <linux/capability.h>
#include <linux/filter.h>
#include <linux/if_ether.h>
#include <linux/if_packet.h>
#include <net/if.h>
#include <poll.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

enum { HEAD = 64, HOMES = 256, BATCH = 64 };

static uint64_t got[65536], sent[65536];
static struct { int family; uint8_t at[16]; } homes[HOMES];      // The addresses of this computer
static int many;

static int here(int family, const uint8_t *at) {
    for (int i = 0; i < many; i++)
        if (homes[i].family == family && !memcmp(homes[i].at, at, family == AF_INET ? 4 : 16)) return 1;
    return 0;
}

static void look_home(void) {
    struct ifaddrs *all, *a;
    if (getifaddrs(&all)) return;
    many = 0;
    for (a = all; a && many < HOMES; a = a->ifa_next) {
        if (!a->ifa_addr || a->ifa_flags & IFF_LOOPBACK) continue;
        homes[many].family = a->ifa_addr->sa_family;
        if (a->ifa_addr->sa_family == AF_INET) memcpy(homes[many++].at, &((struct sockaddr_in *)a->ifa_addr)->sin_addr, 4);
        else if (a->ifa_addr->sa_family == AF_INET6) memcpy(homes[many++].at, &((struct sockaddr_in6 *)a->ifa_addr)->sin6_addr, 16);
    }
    freeifaddrs(all);
}

// One packet, from its IP header on. Lengths come from the header, because the rest has been cut off
static void count(const uint8_t *p, int size, int out) {
    int family, head;
    uint32_t whole;
    const uint8_t *from, *to;
    if (size >= 28 && p[0] >> 4 == 4) {
        family = AF_INET, head = (p[0] & 15) * 4, whole = p[2] << 8 | p[3], from = p + 12, to = p + 16;
        if (p[9] != 17 || (p[6] & 31) << 8 | p[7]) return;      // Later pieces of a split packet have no port
    } else if (size >= 48 && p[0] >> 4 == 6) {
        family = AF_INET6, head = 40, whole = 40 + (p[4] << 8 | p[5]), from = p + 8, to = p + 24;
        if (p[6] != 17) return;
    } else return;
    if (head < 20 || head + 4 > size || !memcmp(from, to, family == AF_INET ? 4 : 16)) return;
    if (!here(family, out ? from : to)) return;                  // Passing through, as with containers
    const uint8_t *port = p + head + (out ? 0 : 2);
    (out ? sent : got)[port[0] << 8 | port[1]] += whole;
}

static int answer(void) {
    for (int i = 0; i < 65536; i++)
        if (got[i] || sent[i]) {
            printf("%d %llu %llu\n", i, (unsigned long long)got[i], (unsigned long long)sent[i]);
            got[i] = sent[i] = 0;
        }
    puts(".");
    return fflush(stdout);
}

int main(void) {
    int s = socket(AF_PACKET, SOCK_DGRAM, 0);                    // 0: nothing comes in before the filter is on
    if (s < 0) {
        fprintf(stderr, "%s\n", strerror(errno));
        return errno == EPERM || errno == EACCES ? 77 : 1;
    }
    struct sock_filter only[] = {                                // UDP only, and only its first bytes
        BPF_STMT(BPF_LD | BPF_H | BPF_ABS, (uint32_t)(SKF_AD_OFF + SKF_AD_PROTOCOL)),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, ETH_P_IP, 0, 2),
        BPF_STMT(BPF_LD | BPF_B | BPF_ABS, 9),
        BPF_JUMP(BPF_JMP | BPF_JA, 2, 0, 0),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, ETH_P_IPV6, 0, 3),
        BPF_STMT(BPF_LD | BPF_B | BPF_ABS, 6),
        BPF_JUMP(BPF_JMP | BPF_JEQ | BPF_K, 17, 0, 1),
        BPF_STMT(BPF_RET | BPF_K, HEAD),
        BPF_STMT(BPF_RET | BPF_K, 0),
    };
    struct sock_fprog filter = {sizeof only / sizeof *only, only};
    struct sockaddr_ll every = {.sll_family = AF_PACKET, .sll_protocol = htons(ETH_P_ALL)};
    if (setsockopt(s, SOL_SOCKET, SO_ATTACH_FILTER, &filter, sizeof filter) || bind(s, (struct sockaddr *)&every, sizeof every)) return 1;

    struct __user_cap_header_struct who = {_LINUX_CAPABILITY_VERSION_3, 0};     // The permission has done its work, so give it up for good
    struct __user_cap_data_struct none[2] = {{0}};
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) || syscall(SYS_capset, &who, none)) return 1;

    static uint8_t heads[BATCH][HEAD];
    static struct sockaddr_ll by[BATCH];
    struct iovec room[BATCH];
    struct mmsghdr in[BATCH];
    int lo = if_nametoindex("lo");
    time_t seen = 0;
    struct pollfd waits[2] = {{.fd = s, .events = POLLIN}, {.fd = 0, .events = POLLIN}};
    for (;;) {
        if (poll(waits, 2, -1) < 0 && errno != EINTR) return 1;
        time_t now = time(NULL);
        if (now < seen || now - seen >= 3) look_home(), seen = now;               // Addresses change, as when joining another Wi-Fi
        if (waits[0].revents) {
            for (int i = 0; i < BATCH; i++) {
                room[i] = (struct iovec){heads[i], HEAD};
                in[i].msg_hdr = (struct msghdr){.msg_name = &by[i], .msg_namelen = sizeof by[i], .msg_iov = &room[i], .msg_iovlen = 1};
            }
            int n = recvmmsg(s, in, BATCH, MSG_DONTWAIT, NULL);
            for (int i = 0; i < n; i++)
                if (by[i].sll_ifindex != lo && by[i].sll_pkttype != PACKET_OTHERHOST) count(heads[i], in[i].msg_len, by[i].sll_pkttype == PACKET_OUTGOING);
        }
        if (waits[1].revents) {
            char asked[64];
            if (read(0, asked, sizeof asked) <= 0 || answer()) return 0;          // bowltop has gone, so go too
        }
    }
}
