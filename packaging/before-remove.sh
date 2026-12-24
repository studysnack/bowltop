#!/bin/sh
# The compiled files aren't in the package list, so remove them here. rpm also calls this with 1 on upgrades; leave them alone then.
[ "${1:-}" = 1 ] || rm -rf /usr/share/bowltop/__pycache__ /usr/share/bowltop/src/__pycache__
