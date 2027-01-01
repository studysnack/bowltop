// What line.c asks the system. Each os_*.h fills in the same functions.
#pragma once
#include <stdbool.h>
#include <stddef.h>

#ifdef __linux__
#define PASSING 32768                               // From here up the system hands out ports to anyone who asks for any, so they say nothing. The same as EPHEMERAL in procs.py
#else
#define PASSING 49152
#endif

typedef struct { int pid, parent; double start, used; } Proc;      // used is the CPU time so far (seconds), where look() already knows it
static Proc *all;                                   // The user's own processes
static int count;

static void look(void);                             // Fills in all and count
static int words(int pid, char *buf, size_t room, char **out, int most);      // The command line split into words. Returns how many
static double spent(int pid);                       // CPU used so far, in seconds
static int port_of(int pid);                        // The port it is listening on, the lowest of several. 0 if none
static void keep(char *out, size_t room);           // The folder for where the fish were. usage.py looks in the same place
static int above(void);                             // The PID of what called us. Only after look()
static void adopt(int pid, int ai);                 // Gives back to a command the family that lost its parent on the way
static bool ready(int ms);                          // Whether there is input to read, or it has ended. Waits at most this long
static bool swap(const char *from, const char *to); // Puts one file in the place of another, in one go

#ifdef _WIN32
#include "os_windows.h"
#else
#include <poll.h>
#include <unistd.h>
static int above(void) { return getppid(); }
static void adopt(int pid, int ai) { (void)pid, (void)ai; }        // Here a shell that turns into another program keeps its number
static bool ready(int ms) { struct pollfd p = {0, POLLIN, 0}; return poll(&p, 1, ms) > 0; }
static bool swap(const char *from, const char *to) { return !rename(from, to); }
#ifdef __APPLE__
#include "os_mac.h"
#else
#include "os_linux.h"
#endif
#endif
