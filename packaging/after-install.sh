#!/bin/sh
# Compile ahead of time so it isn't redone on every start. It runs fine even if this fails.
python3 -m compileall -q /usr/share/bowltop >/dev/null 2>&1 || true
