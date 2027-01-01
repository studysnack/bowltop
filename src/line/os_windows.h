// How Windows is asked. Asks the same functions as windows.py. Only kernel32 is loaded at the start, because every other library makes it slower to open.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define O_NOFOLLOW 0                                // The folder is the user's own (see keep)

/// The start of SYSTEM_PROCESS_INFORMATION. The rest isn't needed
typedef struct { ULONG next, threads; LONGLONG set; ULONG faults, most; LONGLONG cycles, born, user, system; struct { USHORT bytes, room; WCHAR *at; } name; LONG priority; HANDLE pid, parent; } Life;
typedef struct { USHORT bytes, room; WCHAR *at; } Text;
typedef LONG (WINAPI *AskAll)(ULONG, void *, ULONG, ULONG *);
typedef LONG (WINAPI *AskOne)(HANDLE, ULONG, void *, ULONG, ULONG *);
typedef DWORD (WINAPI *AskPorts)(void *, DWORD *, BOOL, ULONG, ULONG, ULONG);

static void *call(const char *library, const char *name) {
    HMODULE m = LoadLibraryA(library);
    return m ? (void *)(size_t)GetProcAddress(m, name) : NULL;
}

/// Bytes go in and out as they are. Otherwise every line end would gain a \r
__attribute__((constructor)) static void plain(void) { _setmode(0, _O_BINARY); _setmode(1, _O_BINARY); _fmode = _O_BINARY; }

static void look(void) {
    AskAll ask = (AskAll)call("ntdll.dll", "NtQuerySystemInformation");
    ULONG size = 1 << 20, need = 0;
    char *buf = NULL;
    LONG status = -1;
    for (int i = 0; ask && i < 6; i++) {
        free(buf);
        if (!(buf = malloc(size))) return;
        if ((status = ask(5, buf, size, &need)) != (LONG)0xC0000004) break;      // The buffer is too small
        size = (need > size ? need : size) + (1 << 18);
    }
    if (status) { free(buf); return; }
    int room = 0;
    for (char *at = buf;; at += ((Life *)at)->next) {
        const Life *p = (const Life *)at;
        if (count == room) {
            Proc *more = realloc(all, sizeof *all * (room = room ? room * 2 : 512));
            if (!more) break;
            all = more;
        }
        if (p->pid) all[count++] = (Proc){(int)(size_t)p->pid, (int)(size_t)p->parent, (double)(p->born / 10000) / 1e3 - 11644473600.0, (double)(p->user + p->system) / 1e7};
        if (!p->next) break;
    }
    free(buf);
    for (int i = 0; i < count; i++) {               // When a parent ends, its number stays on the child, and another process may take it
        const Proc *up = NULL;
        for (int k = 0; k < count && !up; k++) if (all[k].pid == all[i].parent) up = &all[k];
        if (!up || up->start > all[i].start) all[i].parent = 0;
    }
}

static HANDLE door(int pid, DWORD more) { return OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | more, FALSE, (DWORD)pid); }

/// The command line as Windows keeps it, one string. NULL if it can't be read
static const WCHAR *said(int pid, int *length) {
    static union { Text text; char room[1 << 17]; } raw;
    static WCHAR old[1 << 15];
    static AskOne ask;
    const WCHAR *found = NULL;
    ULONG need = 0;
    HANDLE h = door(pid, 0);
    if (!h) return NULL;
    if (!ask) ask = (AskOne)call("ntdll.dll", "NtQueryInformationProcess");
    if (ask && !ask(h, 60, &raw, sizeof raw, &need)) {                  // ProcessCommandLineInformation
        found = raw.text.at;
        *length = raw.text.bytes / 2;
    } else if (ask && sizeof(void *) == 8) {                            // Wine doesn't know it, so look where the process keeps it itself, as windows.py does
        char *basic[6] = {0}, *given = NULL;
        Text text = {0};
        CloseHandle(h);
        if (!(h = door(pid, PROCESS_VM_READ))) return NULL;
        if (!ask(h, 0, basic, sizeof basic, &need) && basic[1] && ReadProcessMemory(h, basic[1] + 0x20, &given, sizeof given, NULL) && given && ReadProcessMemory(h, given + 0x70, &text, sizeof text, NULL)
            && ReadProcessMemory(h, text.at, old, text.bytes, NULL)) {       // Its length is 16 bits, so it always fits
            found = old;
            *length = text.bytes / 2;
        }
    }
    CloseHandle(h);
    return found;
}

/// Cuts it by the rules programs use themselves. \ in paths becomes / and the first word loses .exe, so it reads like on other systems
static int words(int pid, char *buf, size_t room, char **out, int most) {
    int length = 0, n = 0;
    const WCHAR *text = said(pid, &length);
    static char flat[1 << 18];
    int size = text ? WideCharToMultiByte(CP_UTF8, 0, text, length, flat, sizeof flat - 1, NULL, NULL) : 0;
    char *to = buf, *end = buf + room - 2;
    flat[size] = 0;
    for (const char *s = flat; n < most && to < end;) {
        while (*s == ' ' || *s == '\t') s++;
        if (!*s) break;
        bool quoted = false;
        char *start = out[n++] = to;
        for (; *s && (quoted || (*s != ' ' && *s != '\t')) && to < end; s++) {
            int bars = 0;
            while (n > 1 && *s == '\\') bars++, s++;
            bool literal = *s == '"' && bars % 2;
            for (int i = *s == '"' ? bars / 2 : bars; i > 0 && to < end; i--) *to++ = '/';
            if (!*s || (!quoted && (*s == ' ' || *s == '\t'))) break;
            if (*s == '"' && !literal) quoted = !quoted;
            else if (to < end) *to++ = *s == '\\' ? '/' : *s;
        }
        *to++ = 0;
        size_t w = strlen(start);
        if (n == 1 && w > 4 && !_stricmp(start + w - 4, ".exe")) start[w - 4] = 0;
    }
    if (n < most) out[n] = NULL;                    // The reader stops here
    return n;
}

static double spent(int pid) {
    for (int i = 0; i < count; i++) if (all[i].pid == pid) return all[i].used;
    return 0;
}

static int port_of(int pid) {
    static struct { int pid, port; } open_[2048];   // Every listening port. Gathered once
    static int many = -1;
    if (many < 0) {
        static const struct { ULONG family; int row, port, pid; } kinds[] = {{2, 24, 8, 20}, {23, 56, 20, 52}};       // IPv4 and IPv6. The size of a row and the places in it
        AskPorts ask = (AskPorts)call("iphlpapi.dll", "GetExtendedTcpTable");
        many = 0;
        for (int k = 0; ask && k < 2; k++) {
            DWORD size = 0, rows, port, who;
            ask(NULL, &size, FALSE, kinds[k].family, 3, 0);              // TCP_TABLE_OWNER_PID_LISTENER
            char *buf = malloc(size += 4096);
            if (buf && !ask(buf, &size, FALSE, kinds[k].family, 3, 0)) {
                memcpy(&rows, buf, 4);
                for (DWORD i = 0; i < rows && many < 2048; i++) {
                    memcpy(&port, buf + 4 + i * kinds[k].row + kinds[k].port, 4);
                    memcpy(&who, buf + 4 + i * kinds[k].row + kinds[k].pid, 4);
                    open_[many].pid = (int)who;
                    open_[many++].port = (int)((port & 0xFF) << 8 | (port >> 8 & 0xFF));
                }
            }
            free(buf);
        }
    }
    int found = 0;
    for (int i = 0; i < many; i++) if (open_[i].pid == pid && open_[i].port < PASSING && (!found || open_[i].port < found)) found = open_[i].port;
    return found;
}

/// %LOCALAPPDATA%\bowltop, which only the user can open. Goes into that folder, because the name may hold letters that ordinary file functions can't
static void keep(char *out, size_t room) {
    static int there = -1;
    if (there < 0) {
        WCHAR path[1024];
        DWORD n = GetEnvironmentVariableW(L"LOCALAPPDATA", path, 1000);
        there = n > 0 && n < 1000;
        if (there) {
            wcscat(path, L"\\bowltop");
            CreateDirectoryW(path, NULL);
            there = SetCurrentDirectoryW(path);
        }
        WIN32_FIND_DATAW f;
        FILETIME now;
        GetSystemTimeAsFileTime(&now);
        HANDLE h = there ? FindFirstFileW(L"bowltop-line-*", &f) : INVALID_HANDLE_VALUE;
        if (h != INVALID_HANDLE_VALUE) {            // Nobody empties this folder, so clear out what hasn't been written for a day
            do {
                ULONGLONG a = (ULONGLONG)now.dwHighDateTime << 32 | now.dwLowDateTime, b = (ULONGLONG)f.ftLastWriteTime.dwHighDateTime << 32 | f.ftLastWriteTime.dwLowDateTime;
                if (a > b && a - b > 864000000000ULL) DeleteFileW(f.cFileName);
            } while (FindNextFileW(h, &f));
            FindClose(h);
        }
    }
    snprintf(out, room, there ? "." : "?");         // No file can be in a folder called ?, so nothing is written
}

static int above(void) { const int me = (int)GetCurrentProcessId(); for (int i = 0; i < count; i++) if (all[i].pid == me) return all[i].parent; return 0; }

/// In Git Bash a shell that turns into another program ends and starts anew, so npm run dev has no parent. But Claude gives every command a console of its own, and Windows tells who is in it.
static void adopt(int pid, int ai) {
    DWORD mates[256], n = 0;
    int line[8] = {pid}, many = 1;                  // The command and what is right under it. The outer bash of Git has no console, only the inner one
    double since = 0;
    if (GetFileType(GetStdHandle(STD_OUTPUT_HANDLE)) != FILE_TYPE_PIPE) return;        // Someone is looking at the output in our own console
    for (int i = 0; i < count; i++) if (all[i].pid == pid) since = all[i].start;
    FreeConsole();
    for (int k = 0; k < many && !n; k++) {
        if (AttachConsole((DWORD)line[k])) n = GetConsoleProcessList(mates, 256);
        for (int i = 0; i < count && many < 8; i++) if (all[i].parent == line[k]) line[many++] = all[i].pid;
    }
    FreeConsole();
    if (n > 256) return;
    for (DWORD k = 0; k < n; k++) if ((int)mates[k] == ai) return;      // They all share the AI's console, so there is no telling whose it is
    for (DWORD k = 0; k < n; k++)
        for (int i = 0; i < count; i++) if (all[i].pid == (int)mates[k] && !all[i].parent && all[i].pid != pid && all[i].start >= since) all[i].parent = pid;
}

static bool ready(int ms) {
    HANDLE h = GetStdHandle(STD_INPUT_HANDLE);
    if (GetFileType(h) != FILE_TYPE_PIPE) return true;
    for (DWORD since = GetTickCount();; Sleep(1)) {              // GetTickCount64 is missing from the headers of MinGW gcc 6.3
        DWORD n = 0;
        if (!PeekNamedPipe(h, NULL, 0, NULL, &n, NULL) || n) return true;        // Closed counts as well: reading then says it has ended
        if (GetTickCount() - since >= (DWORD)ms) return false;
    }
}

static bool swap(const char *from, const char *to) { return MoveFileExA(from, to, MOVEFILE_REPLACE_EXISTING); }
