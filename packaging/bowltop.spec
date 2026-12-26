# Copr uses this to build the RPM. .copr/Makefile fills in @VERSION@ from VERSION in src/__init__.py
Name:           bowltop
Version:        @VERSION@
Release:        1%{?dist}
Summary:        Terminal aquarium where your running programs swim as fish
License:        MIT
URL:            https://github.com/studysnack/bowltop
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  python3-devel >= 3.9
Requires:       python3 >= 3.9
# Only --line needs it
Suggests:       gcc
Suggests:       pulseaudio-utils

%description
Each running program is a fish: size is memory, color and speed are CPU.
Find the ones that were left behind or are eating your CPU, and close them.

%prep
%autosetup

%build

%install
install -d %{buildroot}%{_datadir}/bowltop/src/line %{buildroot}%{_datadir}/bowltop/src/locales %{buildroot}%{_bindir}
install -pm 755 bowltop.py %{buildroot}%{_datadir}/bowltop/
install -pm 644 src/*.py %{buildroot}%{_datadir}/bowltop/src/
install -pm 644 src/line/* %{buildroot}%{_datadir}/bowltop/src/line/
install -pm 644 src/locales/* %{buildroot}%{_datadir}/bowltop/src/locales/
install -pm 755 packaging/bowltop.sh %{buildroot}%{_bindir}/bowltop
ln -s bowltop %{buildroot}%{_bindir}/bowl
%py_byte_compile %{python3} %{buildroot}%{_datadir}/bowltop

%check
PYTHONDONTWRITEBYTECODE=1 %{python3} bowltop.py --demo --photo --lang en > /dev/null

%files
%license LICENSE
%doc README.md
%{_bindir}/bowltop
%{_bindir}/bowl
%{_datadir}/bowltop/
