#!/bin/sh
# The launcher shared by bowltop and bowl. The deb and rpm put it in /usr/bin.
exec python3 /usr/share/bowltop/bowltop.py "$@"
