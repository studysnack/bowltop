// What line.c asks the system. Each os_*.h fills in the same five functions.
#pragma once
#include <stdbool.h>
#include <stddef.h>

typedef struct { int pid, parent; double start, used; } Proc;      // used is the CPU time so far (seconds), where look() already knows it
static Proc *all;                                   // The user's own processes
static int count;

static void look(void);                             // Fills in all and count
static int words(int pid, char *buf, size_t room, char **out, int most);      // The command line split into words. Returns how many
static double spent(int pid);                       // CPU used so far, in seconds
static int port_of(int pid);                        // The port it is listening on. 0 if none
static void keep(char *out, size_t room);           // The folder for where the fish were. usage.py looks in the same place

#ifdef __APPLE__
#include "os_mac.h"
#else
#include "os_linux.h"
#endif
