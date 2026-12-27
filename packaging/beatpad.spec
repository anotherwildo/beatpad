# Built on Fedora Copr. The version comes from pyproject.toml (see .copr/Makefile);
# the fallback below is only used for a manual rpmbuild.
%global fallback_version 0.5.0

Name:           beatpad
Version:        %{?pkg_version}%{!?pkg_version:%{fallback_version}}
Release:        1%{?dist}
Summary:        Drum machine for the Akai MPD218 with analog-modeled classic kits

License:        MIT
URL:            https://github.com/anotherwildo/beatpad
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  python3-devel
BuildRequires:  desktop-file-utils
BuildRequires:  python3dist(pytest)

Recommends:     python3-scipy

%description
BeatPad is a 16-step drum machine for Linux, played from the Akai MPD218,
with analog-modeled classic kits, presets and patterns.

%prep
%autosetup -n %{name}-%{version}

%generate_buildrequires
%pyproject_buildrequires

%build
%pyproject_wheel

%install
%pyproject_install
%pyproject_save_files -L beatpad
desktop-file-install --dir=%{buildroot}%{_datadir}/applications \
    data/beatpad.desktop
install -Dpm 0644 beatpad/icons/beatpad.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/beatpad.svg

%check
desktop-file-validate %{buildroot}%{_datadir}/applications/beatpad.desktop
%pyproject_check_import -e 'beatpad.gui'
export QT_QPA_PLATFORM=offscreen
%pytest -v tests

%files -f %{pyproject_files}
%license LICENSE
%doc README.md
%{_bindir}/beatpad
%{_datadir}/applications/beatpad.desktop
%{_datadir}/icons/hicolor/scalable/apps/beatpad.svg

%changelog
* Sun Dec 27 2026 anotherwildo - 0.5.0-1
- Now called Ouroboros BeatPad
- Plays from any MIDI controller you tick, not only the MPD218
- Import and export controller maps to share on williammaitland.net
- macOS and Windows versions; ASIO on Windows

* Sun Dec 20 2026 anotherwildo - 0.4.0-1
- Help › Ask the Tutor: learn BeatPad with a local AI tutor through Ollama, answering
  from this app's manual (optional: it appears only while Ollama is running)

* Fri Dec 18 2026 anotherwildo - 0.3.0-1
- SR-16 style kit, dynamic articulation, A/B variations, intro/outro,
  Perform mode and count-in (Alesis SR-16 features)
- Note repeat, 16 Levels and sample chopping (Akai MPC features)

* Wed Dec 09 2026 anotherwildo - 0.2.0-1
- First RPM package, built on Fedora Copr
