# Security

bowltop can close, pause and slow down programs, so a mistake here matters. 한국어로 알려 주셔도 됩니다.

## Reporting

Please **don't open a public issue** for a security problem. Use [Report a vulnerability](https://github.com/studysnack/bowltop/security/advisories/new) instead. Only the maintainer can see it.

This is a small project run by one person, so there is no promised response time, but these reports come first. Fixes go into the newest version only.

## What counts

- closing or changing a program that should be protected: system programs, other people's programs, the terminal bowltop runs in
- acting on the wrong program, for example after a PID was reused
- a program's name or arguments making bowltop run a command, or sending control codes to your terminal
- anything leaving your computer. bowltop makes no network requests

It is not a security problem that bowltop can close your own programs. That is what it is for, and it runs with the same rights as you do.
