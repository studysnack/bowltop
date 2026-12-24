# Copr calls this to build the SRPM from GitHub (SRPM build method: make srpm)
version := $(shell sed -n 's/^VERSION = "\([^"]*\)".*/\1/p' src/__init__.py)
work := $(shell mktemp -d)

srpm:
	command -v rpmbuild >/dev/null && command -v git >/dev/null || dnf -y install rpm-build git-core
	git -c safe.directory='*' archive --prefix=bowltop-$(version)/ -o $(work)/bowltop-$(version).tar.gz HEAD
	sed 's/@VERSION@/$(version)/' packaging/bowltop.spec > $(work)/bowltop.spec
	rpmbuild -bs --define "_sourcedir $(work)" --define "_srcrpmdir $(outdir)" $(work)/bowltop.spec
