// A two-line aquarium for the status line of Claude Code, Antigravity CLI (agy), Copilot CLI and Qwen Code.
// The water level is the context left, the big fish is the AI, small fish are commands Claude is running now (those of other AIs can't be told apart yet), and crabs are servers with an open port.
// It is run afresh every second or two, so it is kept light. Where the fish were is kept in a small file (see keep in os_*.h).
// To build: cc -O2 -o bowltop-line line.c -lm      (python3 bowltop.py --line claude does it for you)
#ifndef _GNU_SOURCE
#define _GNU_SOURCE
#endif
#if defined _WIN32 && !defined _WIN32_WINNT
#define _WIN32_WINNT 0x0600                         // Old compilers think of Windows 2000 and hide newer functions
#endif
#include <ctype.h>
#include <fcntl.h>
#include <math.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
#include "glyphs.h"
#include "words.h"
#include "os.h"

#define TALL 8
#define WIDEST 120
#define MANY 5                                      // At most this many small fish
#define DEEP 512                                    // At most this many processes under one command

typedef struct { int r, g, b; } Ink;
static const Ink WATER = {38, 58, 74}, GRAY = {142, 151, 159}, FAINT = {105, 114, 125}, CORAL = {224, 122, 85}, LAMP = {190, 140, 45}, SHELL = {207, 142, 122};

static const char *lang = "ko";                      // The language, given at the end. --line writes it there after checking the system language
static const char *tr(const char *en) {              // What to show, looked up by the English
    for (size_t i = 0; i < sizeof WORDS / sizeof *WORDS; i++) if (!strcmp(WORDS[i][0], lang) && !strcmp(WORDS[i][1], en)) return WORDS[i][2];
    return en;
}

// Reading --------------------------------------------------------------------
static double now_is(void) { struct timeval t; gettimeofday(&t, NULL); return t.tv_sec + t.tv_usec / 1e6; }

static const char *skip_string(const char *s) { for (s++; *s && *s != '"'; s++) if (*s == '\\' && s[1]) s++; return *s ? s + 1 : s; }

/// In {"a": {"b": 1}}, finds "a" then "b" and returns where the value starts. NULL if missing
static const char *dig(const char *s, const char *key) {
    if (!s) return NULL;
    while (isspace((unsigned char)*s)) s++;
    if (*s != '{') return NULL;
    size_t long_ = strlen(key);
    int deep = 0;
    for (s++; *s;) {
        if (*s == '"') {
            const char *a = s + 1, *end = skip_string(s);
            bool same = !deep && (size_t)(end - a) == long_ + 1 && !strncmp(a, key, long_);
            for (s = end; isspace((unsigned char)*s);) s++;
            if (*s == ':' && same) { for (s++; isspace((unsigned char)*s);) s++; return s; }
        } else {
            if (*s == '{' || *s == '[') deep++;
            if ((*s == '}' || *s == ']') && deep-- == 0) return NULL;
            s++;
        }
    }
    return NULL;
}

static double number(const char *s, double missing) {
    char *end;
    if (!s) return missing;
    double v = strtod(s, &end);
    return end == s || !isfinite(v) ? missing : v;
}

typedef struct { double used, resets; int minutes; } Limit;      // Used %, when it resets, how many minutes the limit covers. -1, 0, 0 if unknown

/// agy's quota: {"gemini-weekly": {"remaining_fraction": 0.9, "reset_in_seconds": 5}, …}. Takes the one with the least left
static Limit tightest(const char *s, double now) {
    Limit out = {-1, 0, 0};
    if (!s || *s != '{') return out;
    for (s++; *s;) {
        while (*s && *s != '"' && *s != '}') s++;
        if (*s != '"') break;
        const char *name = s + 1, *end = skip_string(s);
        for (s = end; isspace((unsigned char)*s) || *s == ':';) s++;
        if (*s != '{') {                             // Skip numbers, lists and the like
            for (int deep = 0; *s && (deep || (*s != ',' && *s != '}'));) {
                if (*s == '"') { s = skip_string(s); continue; }
                deep += (*s == '{' || *s == '[') - (*s == '}' || *s == ']');
                s++;
            }
            continue;
        }
        double left = number(dig(s, "remaining_fraction"), -1), wait = number(dig(s, "reset_in_seconds"), 0);
        const char *off = dig(s, "disabled");
        if (left >= 0 && (1 - left) * 100 > out.used && !(off && !strncmp(off, "true", 4))) {
            char id[64];
            snprintf(id, sizeof id, "%.*s", (int)(end - name - 1 < 63 ? end - name - 1 : 63), name);
            out = (Limit){fmin(100, fmax(0, (1 - left) * 100)), wait > 0 ? now + wait : 0, strstr(id, "weekly") ? 10080 : strstr(id, "5h") || strstr(id, "five") ? 300 : 0};
        }
        int deep = 0;                                // On to the next one
        do {
            if (*s == '"') { s = skip_string(s); continue; }
            deep += (*s == '{') - (*s == '}');
            s++;
        } while (*s && deep > 0);
    }
    return out;
}

static char *read_input(void) {
    size_t have = 0, room = 1 << 16;
    char *buf = malloc(room + 1);
    if (!isatty(0))
        for (;;) {
            if (!ready(400)) break;
            ssize_t n = read(0, buf + have, room - have);
            if (n <= 0) break;
            if ((have += n) == room) { if (room > 1 << 22) break; buf = realloc(buf, (room *= 2) + 1); }
        }
    buf[have] = 0;
    return buf;
}

// Processes ------------------------------------------------------------------
static const Proc *find(int pid) { for (int i = 0; i < count; i++) if (all[i].pid == pid) return &all[i]; return NULL; }

static const char *base(const char *s) { const char *a = strrchr(s, '/'); s = a && a[1] ? a + 1 : s; return *s == '-' ? s + 1 : s; }

static bool one_of(const char *s, const char *list) {      // list looks like " sh zsh "
    char want[80];
    snprintf(want, sizeof want, " %.70s ", s);
    return strstr(list, want) != NULL;
}
static bool is_shell(const char *s) { return one_of(s, " sh bash zsh dash fish ksh login powershell pwsh cmd "); }
static bool is_power(const char *s) { return one_of(s, " powershell pwsh cmd "); }        // Their options look nothing like those of the others
static bool is_window(const char *s) { return one_of(s, " conhost openconsole "); }        // The window of a command on Windows, not the command

/// Drops a last letter that was cut in the middle. What follows a broken one isn't shown
static void whole(char *s) {
    size_t n = strlen(s), at = n;
    while (at && (s[at - 1] & 0xC0) == 0x80) at--;
    unsigned char c = at ? (unsigned char)s[at - 1] : 0;
    if (c >= 0xC0 && n - at + 1 < (c < 0xE0 ? 2u : c < 0xF0 ? 3u : 4u)) s[at - 1] = 0;
}

static char args[1 << 20];

/// A name people recognize. python3 train.py becomes train.py. Empty for a shell
static void title(int pid, char *out, size_t room) {
    char *w[64];
    int n = words(pid, args, sizeof args, w, 64);
    *out = 0;
    if (!n) return;
    const char *me = base(w[0]);
    if (is_window(me)) return;
    bool runs = !strncmp(me, "python", 6) || !strncmp(me, "Python", 6) || one_of(me, " node ruby perl uv uvx npx npm pnpm yarn bun deno java php tsx ") || is_shell(me);
    const char *said = is_shell(me) ? "" : me;
    for (int i = 1; runs && i < n; i++) {
        if (is_power(me)) { if (!strcasecmp(w[i], "-file") && i + 1 < n) { said = base(w[i + 1]); break; } continue; }
        if (one_of(w[i], is_shell(me) ? " -o +o -O +O --rcfile --init-file " : " -W -X --require --import --loader --prefix --python --with ")) { i++; continue; }      // These take the next word
        if (is_shell(me) ? w[i][0] == '-' && w[i][1] != '-' && w[i][strlen(w[i]) - 1] == 'c' : one_of(w[i], " -c -e -p --eval -cp -classpath ")) break;
        if (one_of(w[i], " -m -jar ") && i + 1 < n) { said = base(w[i + 1]); break; }
        if (*w[i] == '-' || one_of(w[i], " run tool x exec start ")) continue;
        said = base(w[i]);
        break;
    }
    snprintf(out, room, "%s", said);
    whole(out);
    for (; *out; out++) if ((unsigned char)*out < 32 || *out == 127) *out = ' ';
}

// Fish -----------------------------------------------------------------------
typedef struct { int pid; double start, x, cpu, used; int way, port; char name[64]; bool seen, quiet; } Fish;       // quiet: nothing ran in its shell the last time

typedef struct { double at; Fish self, some[64]; int many; double ended, lasted; char last[64]; Limit limit; double left; } Tank;

static void tank_path(char *out, size_t room, int pid) {
    char folder[512];
    keep(folder, sizeof folder);
    snprintf(out, room, "%s/bowltop-line-%d", folder, pid);
}

static void load(Tank *t, int pid, double born) {
    char path[600], line[256];
    tank_path(path, sizeof path, pid);
    int fd = open(path, O_RDONLY | O_NOFOLLOW);
    FILE *f = fd < 0 ? NULL : fdopen(fd, "r");
    if (!f) return;
    double was = 0;
    if (fgets(line, sizeof line, f)) sscanf(line, "%lf %lf %lf %d %lf", &t->at, &was, &t->self.x, &t->self.way, &t->self.used);
    if (fabs(was - born) > 1) { fclose(f); memset(t, 0, sizeof *t); return; }      // Another Claude that only shares the number
    if (fgets(line, sizeof line, f)) sscanf(line, "%lf %lf %63[^\n]", &t->ended, &t->lasted, t->last);
    while (t->many < 64 && fgets(line, sizeof line, f)) {
        Fish *a = &t->some[t->many];
        if (sscanf(line, "%d %lf %lf %d %lf %d %63[^\n]", &a->pid, &a->start, &a->x, &a->way, &a->used, &a->port, a->name) < 6) continue;
        if (a->port < 0) a->quiet = true, a->port = 0;
        t->many++;
    }
    fclose(f);
}

static void store(const Tank *t, int pid, double born) {
    char path[600], rough[640];
    tank_path(path, sizeof path, pid);
    snprintf(rough, sizeof rough, "%s.%d", path, getpid());
    int fd = open(rough, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0600);
    FILE *f = fd < 0 ? NULL : fdopen(fd, "w");
    if (!f) return;
    // The big aquarium reads the last four on the first line (noted in usage.py)
    fprintf(f, "%.3f %.3f %.2f %d %.3f %.1f %.1f %d %.0f\n%.3f %.1f %s\n", t->at, born, t->self.x, t->self.way, t->self.used, t->left, t->limit.used, t->limit.minutes, t->limit.resets, t->ended, t->lasted, t->last);
    for (int i = 0; i < t->many; i++) {
        const Fish *a = &t->some[i];
        if (a->seen) fprintf(f, "%d %.3f %.2f %d %.3f %d %s\n", a->pid, a->start, a->x, a->way, a->used, a->quiet ? -1 : a->port, a->name);
    }
    if (fclose(f) || !swap(rough, path)) unlink(rough);
}

/// Whether this word is anywhere in its command line
static bool mentions(int pid, const char *mark) {
    char *w[256];
    int n = words(pid, args, sizeof args, w, 256);
    for (int i = 0; i < n; i++) if (strstr(w[i], mark)) return true;
    return false;
}

/// When the work under a shell began. 0 if there are only shells that run no script, so it is just waiting
static double begun(int root) {
    int line[DEEP] = {root}, n = 1;
    double first = 0;
    char *w[2], said[64];
    for (int i = 0; i < n; i++)
        for (int k = 0; k < count; k++) {
            if (all[k].parent != line[i] || all[k].pid == line[i] || n == DEEP) continue;
            line[n++] = all[k].pid;
            if (!words(all[k].pid, args, sizeof args, w, 2) || is_window(base(w[0]))) continue;
            bool shell = is_shell(base(w[0]));
            if (shell) title(all[k].pid, said, sizeof said);
            if ((!shell || *said) && (!first || all[k].start < first)) first = all[k].start;
        }
    return first;
}

/// When the command a shell under Claude runs was started. 0 if it isn't one. Seen in Claude Code 2.1.358
static double command(int pid, double born, int ai) {
    char *w[8];
    int n = words(pid, args, sizeof args, w, 8);
    bool ahead = false;
    if (!n || !is_shell(base(w[0]))) return 0;
    for (int k = 1; k < n && k < 5; k++) if (one_of(w[k], " /q /Q ")) ahead = true;
    for (int k = 1; k < n && k < 4; k++) if (strstr(w[k], "/shell-snapshots/")) { adopt(pid, ai); return born; }        // Most start by reading a snapshot
    if (mentions(pid, "__CLAUDE_MARK_PATH")) { adopt(pid, ai); return begun(pid); }        // A shell opened ahead of time, which is given its command later
    bool power = mentions(pid, "__claudeCodeScript");                                      // The PowerShell tool, on Windows with a cmd in between
    for (int k = 0; k < count && !power; k++) power = all[k].parent == pid && mentions(all[k].pid, "__claudeCodeScript");
    return !power ? 0 : ahead ? begun(pid) : born;                                         // That cmd has /q only when it was opened ahead of time
}

/// Gathers everything under one shell into one fish
static void gather(Fish *a, int root) {
    int line[DEEP] = {root}, n = 1;
    double best = -1, sum = 0;
    bool named = false;                             // By what holds the port. npm and the like only stand above it
    char said[64], *w[1];
    const bool shell = !words(root, args, sizeof args, w, 1) || is_shell(base(w[0]));       // With exec it has become the command itself
    a->port = 0;                                    // Look again every time, so it doesn't stay a crab after the server stops
    for (int i = 0; i < n; i++) {
        double cpu = spent(line[i]);
        sum += cpu;
        int port = port_of(line[i]);
        title(line[i], said, sizeof said);
        if (port) {
            a->port = port;
            if ((i || !shell) && *said) { named = true; snprintf(a->name, sizeof a->name, "%s", said); }
        }
        if ((i || !shell) && !named && *said && cpu + i * 1e-6 >= best) { best = cpu + i * 1e-6; snprintf(a->name, sizeof a->name, "%s", said); }
        for (int k = 0; k < count && n < DEEP; k++) if (all[k].parent == line[i] && all[k].pid != line[i]) line[n++] = all[k].pid;
    }
    a->cpu = sum;                                   // Here this is still the total time used so far
}

// Drawing --------------------------------------------------------------------
// 'o' is an open eye, '-' a closed one, and 'x' stays empty in both. Everyone faces right
static const char *BIG[2][6] = {
    {".....##...", "#..#####..", "##.######.", ".#####-x##", "##.#######", "#..#####.."},
    {".....##...", "...#####..", "#..######.", "######-x##", "#..#######", "...#####.."},
};
static const char *SMALL[2][3] = {{"#.###.", ".#####", "#.###."}, {"..###.", "######", "..###."}};
static const char *CRAB[2][4] = {{"#..#..#..#", ".########.", "##.####.##", "#.#.##.#.#"}, {"#..#..#..#", "##########", ".#.####.#.", ".#..##..#."}};

// For terminals that can only split a cell into quarters. One row here is two dots tall, and shrinking the art above turned it to mush
static const char *BIG4[2][3] = {{"##..####..", ".#####-x##", "#...####.."}, {"#...####..", ".#####-x##", "##..####.."}};
static const char *SMALL4[2][2] = {{"#..###.", ".####x#"}, {"#..###.", "#####x#"}};
static const char *CRAB4[2][2] = {{"#.######.#", ".#.#..#.#."}, {"#.######.#", "#..#..#..#"}};

static bool solid;                                  // Whether the terminal has characters for 2x4 dots (Ghostty). Others get quarter blocks
static unsigned char dot[TALL][WIDEST * 2];         // 0 empty, 1 water, 2 and up are fish
static Ink ink[MANY + 3];
static int wide;

static void lay(const char *const *rows, int tall, int x, int y, int way, int who, bool awake) {
    int w = (int)strlen(rows[0]), each = solid ? 1 : 2;
    if (!solid) y += y % 2;
    for (int j = 0; j < tall * each; j++)
        for (int i = 0; i < w; i++) {
            char c = rows[j / each][way < 0 ? w - 1 - i : i];
            int px = x + i, py = y + j;
            if (px < 0 || px >= wide * 2 || py < 0 || py >= TALL) continue;
            if (c == '#' || (c == '-' && awake)) dot[py][px] = who;
        }
}

static Ink mix(Ink a, Ink b, double t) { return (Ink){(int)(a.r + (b.r - a.r) * t), (int)(a.g + (b.g - a.g) * t), (int)(a.b + (b.b - a.b) * t)}; }

static Ink heat(double cpu) {
    static const Ink stops[] = {{126, 146, 165}, {180, 186, 184}, {226, 180, 138}, {224, 122, 85}};
    static const double at[] = {0, 0.45, 0.75, 1};
    double t = fmin(1, sqrt(fmax(0, cpu) / 100));
    for (int i = 0; i < 3; i++) if (t <= at[i + 1]) return mix(stops[i], stops[i + 1], (t - at[i]) / (at[i + 1] - at[i]));
    return stops[3];
}

static void put(unsigned c) {
    if (c < 0x80) putchar(c);
    else if (c < 0x800) printf("%c%c", 0xC0 | c >> 6, 0x80 | (c & 63));
    else if (c < 0x10000) printf("%c%c%c", 0xE0 | c >> 12, 0x80 | (c >> 6 & 63), 0x80 | (c & 63));
    else printf("%c%c%c%c", 0xF0 | c >> 18, 0x80 | (c >> 12 & 63), 0x80 | (c >> 6 & 63), 0x80 | (c & 63));
}

static unsigned glyph(int bits, bool fish) {
    static const unsigned quarter[] = {0x20, 0x2598, 0x259D, 0x2580, 0x2596, 0x258C, 0x259E, 0x259B, 0x2597, 0x259A, 0x2590, 0x259C, 0x2584, 0x2599, 0x259F, 0x2588};
    if (solid || !bits) return SOLID[bits];
    if (!fish) return bits == 255 ? 0x2588 : bits & 12 ? 0x2586 : bits & 48 ? 0x2584 : 0x2582;       // Water is flat, so nearly every font can show its height finer than quarters
    return quarter[(bits & 5 ? 1 : 0) + (bits & 10 ? 2 : 0) + (bits & 80 ? 4 : 0) + (bits & 160 ? 8 : 0)];
}

static void row_of(int y, int surface) {
    char was[64] = "";
    for (int x = 0; x < wide; x++) {
        int seen[MANY + 3] = {0}, top = 0;
        for (int j = 0; j < 4; j++) for (int i = 0; i < 2; i++) seen[dot[y * 4 + j][x * 2 + i]]++;
        for (int k = 2; k < MANY + 3; k++) if (seen[k] && (!top || seen[k] > seen[top])) top = k;
        int front = top ? top : 1, bits = 0;
        bool wet = top && seen[1] * 2 + (y * 4 > surface) > seen[0];            // Water shows behind the fish
        if (!top && seen[1] == 8) { front = 0; wet = true; }
        for (int j = 0; j < 4; j++) for (int i = 0; i < 2; i++) if (front && dot[y * 4 + j][x * 2 + i] == front) bits |= 1 << (j * 2 + i);
        if (!top && front) wet = false;
        char style[64];
        Ink f = front > 1 ? ink[front] : WATER;
        int n = snprintf(style, sizeof style, "\x1b[0;38;2;%d;%d;%d", f.r, f.g, f.b);
        snprintf(style + n, sizeof style - n, wet ? ";48;2;%d;%d;%dm" : "m", WATER.r, WATER.g, WATER.b);
        if (strcmp(style, was)) { fputs(style, stdout); strcpy(was, style); }
        put(glyph(bits, front > 1));
    }
    fputs("\x1b[0m", stdout);
}

// Text -----------------------------------------------------------------------
static int step(const char *s, int *cells) {        // Bytes and cells of the next character. 0 if it is broken or could disturb the screen
    unsigned char c = (unsigned char)*s;
    int n = c < 0x80 ? 1 : c < 0xE0 ? 2 : c < 0xF0 ? 3 : 4;
    if (c < 32 || c == 127 || (c >= 0x80 && c < 0xC2) || (c == 0xC2 && (unsigned char)s[1] < 0xA0)) return 0;
    for (int i = 1; i < n; i++) if ((s[i] & 0xC0) != 0x80) return 0;
    unsigned v = n == 1 ? c : n == 2 ? (c & 31u) << 6 | (s[1] & 63u) : n == 3 ? (c & 15u) << 12 | (s[1] & 63u) << 6 | (s[2] & 63u) : 0x1F000;
    *cells = (v >= 0x1100 && v <= 0x115F) || (v >= 0x2E80 && v <= 0xA4CF) || (v >= 0xAC00 && v <= 0xD7A3) || (v >= 0xF900 && v <= 0xFAFF) || (v >= 0xFE30 && v <= 0xFE6F) || (v >= 0xFF00 && v <= 0xFF60) || v == 0x1F000 ? 2 : 1;
    return n;
}

static int say(Ink c, const char *s, int room) {    // Writes it cut to fit, and returns the cells left
    int cells, n, total = 0;
    for (const char *p = s; (n = step(p, &cells)); p += n) total += cells;
    if (room <= 1) return room;
    double light = 0.3 * c.r + 0.59 * c.g + 0.11 * c.b;      // The background can't be known here, so nothing is too bright to read on white
    if (light > 150) c = mix((Ink){0, 0, 0}, c, 150 / light);
    printf("\x1b[38;2;%d;%d;%dm", c.r, c.g, c.b);
    int left = total > room ? room - 1 : room;
    while ((n = step(s, &cells)) && cells <= left) {
        fwrite(s, 1, n, stdout);
        s += n, left -= cells;
    }
    if (total > room) { fputs("…", stdout); left = 0; }
    fputs("\x1b[0m", stdout);
    return left;
}

static void span(double s, char *out, size_t room) {
    long v = (long)fmin(fmax(0, s), 2e9);           // long has 32 bits on Windows
    if (v < 60) snprintf(out, room, tr("%lds"), v);
    else if (v < 600) snprintf(out, room, tr("%ldm %lds"), v / 60, v % 60);
    else if (v < 3600) snprintf(out, room, tr("%ldm"), v / 60);
    else snprintf(out, room, tr("%ldh %ldm"), v / 3600, v / 60 % 60);
}

static int by_age(const void *a, const void *b) { double d = ((const Fish *)a)->start - ((const Fish *)b)->start; return d < 0 ? -1 : d > 0; }

int main(int argc, char **argv) {
    const char *env;
    if (argc > 1) lang = argv[1];
    if ((env = getenv("TERM_PROGRAM")) && !strcasecmp(env, "ghostty")) {
        int big = 0, small = 0;                     // 1.10 is newer than 1.2, so don't read it as a decimal
        solid = !(env = getenv("TERM_PROGRAM_VERSION")) || (sscanf(env, "%d.%d", &big, &small) > 0 && (big > 1 || (big == 1 && small >= 2)));
    }

    char *in = read_input();
    const char *window = dig(in, "context_window"), *five = dig(dig(in, "rate_limits"), "five_hour");
    double shown = number(dig(window, "current_context_used_percentage"), -1), now = now_is();       // The value Copilot shows on its own screen
    double left = shown >= 0 ? fmax(0, 100 - shown) : number(dig(window, "remaining_percentage"), -1);
    bool known = left >= 0;
    left = known ? fmin(100, left) : 100;
    Limit limit = {number(dig(five, "used_percentage"), -1), number(dig(five, "resets_at"), 0), 300};
    if (limit.used < 0) limit = tightest(dig(in, "quota"), now);
    double used = limit.used, resets = limit.resets;

    look();
    char *w[64], name[64];
    int me = above(), came = 0;                     // came is the shell right under the AI that called us
    if ((env = getenv("BOWLTOP_LINE_PID"))) me = atoi(env);
    else for (int i = 0; i < 6; i++) {              // If called through a shell, go up to the Claude above it
        const Proc *p = find(me);
        if (!p || !words(me, args, sizeof args, w, 64) || !is_shell(base(w[0]))) break;
        came = me;
        me = p->parent;
    }
    const Proc *claude = find(me);
    double born = claude ? claude->start : 0;

    static Tank t;
    load(&t, me, born);
    double gap = t.at > 0 && now > t.at ? fmin(30, now - t.at) : 0, cpu = spent(me);
    t.self.cpu = gap > 0.05 ? (cpu - t.self.used) / (now - t.at) * 100 : 0;
    t.self.used = cpu;
    if (!t.self.way) t.self.way = 1, t.self.x = 6;

    for (int i = 0; i < count; i++) {
        double since = all[i].parent != me || all[i].pid == came ? 0 : command(all[i].pid, all[i].start, me);
        Fish *a = NULL;
        for (int k = 0; k < t.many; k++) if (t.some[k].pid == all[i].pid && t.some[k].start > all[i].start - 1) a = &t.some[k];
        if (!since && a && all[i].parent == me && words(a->pid, args, sizeof args, w, 64) && !is_shell(base(w[0]))) since = a->start;       // A shell that became its command with exec
        if (!since && (!a || a->quiet || all[i].parent != me)) continue;
        bool fresh = !a;
        if (a) a->quiet = !since;                   // Between two short commands nothing may be running, so once is let pass
        if (!a) {
            if (t.many == 64) continue;
            a = &t.some[t.many++];
            *a = (Fish){.pid = all[i].pid, .start = since, .x = all[i].pid * 37 % 73, .way = all[i].pid % 2 ? 1 : -1};
        }
        a->seen = true;
        gather(a, a->pid);
        double total = a->cpu;
        a->cpu = fresh || gap <= 0.05 ? total / fmax(1, now - a->start) * 100 : fmax(0, total - a->used) / (now - t.at) * 100;
        a->used = total;
    }
    for (int k = 0; k < t.many; k++)                // What just ended
        if (!t.some[k].seen && t.at - t.some[k].start >= 5) {
            t.ended = now, t.lasted = t.at - t.some[k].start;
            snprintf(t.last, sizeof t.last, "%s", *t.some[k].name ? t.some[k].name : tr("command"));
        }
    t.at = now, t.limit = limit, t.left = known ? left : -1;
    if (!(fabs(t.limit.resets) < 1e15)) t.limit.resets = 0;

    // Draw
    int cols = (env = getenv("COLUMNS")) && atoi(env) > 0 ? atoi(env) - 4 : 76;
    int room = cols >= 60 ? 34 : cols * 2 / 5;
    wide = cols - room - 2;
    wide = wide > 48 ? 48 : wide;
    if (wide < 12) wide = 0, room = cols;
    else room = cols - wide - 2;
    int surface = (int)lround((100 - left) / 100 * 6), beat = (int)((long long)now % 2200);
    for (int x = 0; x < wide * 2; x++) {
        int top = surface + (((solid ? x : x & ~1) + beat * 3) % 22 < 9);
        for (int y = 0; y < TALL; y++) dot[y][x] = y >= top;
    }
    ink[2] = t.self.cpu > 4 ? heat(t.self.cpu * 1.6) : (Ink){98, 116, 133};
    const int reach = wide * 2 - 10;
    #define SWIM(a, speed, span) do { (a)->x += (a)->way * (speed) * gap; if ((a)->x > (span)) (a)->x = (span), (a)->way = -1; if ((a)->x < 0) (a)->x = 0, (a)->way = 1; } while (0)
    int busy = 0, servers = 0;
    Fish *lead = NULL;
    qsort(t.some, t.many, sizeof *t.some, by_age);
    if (wide) {
        SWIM(&t.self, t.self.cpu > 4 ? fmin(5, 1.4 + sqrt(t.self.cpu) / 4) : 0.5, reach);
        int y = surface + 1;
        lay(solid ? BIG[beat & 1] : BIG4[beat & 1], solid ? 6 : 3, (int)lround(t.self.x), y > 2 ? 2 : y, t.self.way, 2, t.self.cpu > 4);
    }
    for (int k = 0, drawn = 0; k < t.many; k++) {
        Fish *a = &t.some[k];
        if (!a->seen) continue;
        a->port ? servers++ : busy++;
        if (!lead || (!a->port && lead->port) || (!a->port == !lead->port && a->cpu > lead->cpu + 20)) lead = a;
        if (!wide || drawn == MANY) continue;
        ink[3 + drawn] = a->port ? SHELL : heat(a->cpu);
        if (a->port) {
            SWIM(a, 0.6, reach);
            lay(solid ? CRAB[beat & 1] : CRAB4[beat & 1], solid ? 4 : 2, (int)lround(a->x), TALL - 4, a->way, 3 + drawn, true);
        } else {
            SWIM(a, fmin(7, 2 + sqrt(a->cpu) / 2.5), reach + (solid ? 4 : 3));
            int low = TALL - (solid ? 3 : 4), y = surface + 1 + (a->pid * 7 + k) % 5;
            lay(solid ? SMALL[beat & 1] : SMALL4[beat & 1], solid ? 3 : 2, (int)lround(a->x), y > low ? low : y, a->way, 3 + drawn, true);
        }
        drawn++;
    }
    store(&t, me, born);

    char text[256], took[64];
    if (wide) { row_of(0, surface); fputs("  ", stdout); }
    snprintf(text, sizeof text, tr("%.0f%% context left"), left);
    say(left < 15 ? CORAL : left < 30 ? LAMP : GRAY, text, room);
    putchar('\n');
    if (wide) { row_of(1, surface); fputs("  ", stdout); }
    if (lead) {
        span(now - lead->start, took, sizeof took);
        snprintf(name, sizeof name, "%.48s", *lead->name ? lead->name : tr("command"));
        whole(name);
        if (lead->port) snprintf(text, sizeof text, "%s :%d", name, lead->port);
        else snprintf(text, sizeof text, "%s %s", name, took);
        int rest = say(lead->port ? SHELL : heat(lead->cpu), text, room);
        for (int k = 0; k < t.many; k++) {          // The rest by name, as many as fit
            const Fish *a = &t.some[k];
            if (!a->seen || a == lead) continue;
            snprintf(name, sizeof name, "%.48s", *a->name ? a->name : tr("command"));
            whole(name);
            if (a->port) snprintf(text, sizeof text, " · %s :%d", name, a->port);
            else snprintf(text, sizeof text, " · %s", name);
            rest = say(FAINT, text, rest);
        }
    } else if (now - t.ended < 8 && *t.last) {
        span(t.lasted, took, sizeof took);
        snprintf(text, sizeof text, tr("%s done, %s"), t.last, took);
        say(GRAY, text, room);
    } else if (used >= 0) {
        int rest = room;
        const char *which = limit.minutes == 300 ? tr("%.0f%% of 5-hour limit used") : limit.minutes == 10080 ? tr("%.0f%% of weekly limit used") : tr("%.0f%% of limit used");
        snprintf(text, sizeof text, which, used);
        rest = say(used >= 80 ? CORAL : used >= 60 ? LAMP : FAINT, text, room);
        if (used >= 60 && resets > now) { span(resets - now, took, sizeof took); snprintf(text, sizeof text, tr(", back in %s"), took); say(FAINT, text, rest); }
    }
    fputs("\n", stdout);
    free(in);
    return 0;
}
