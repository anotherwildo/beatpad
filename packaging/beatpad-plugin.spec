# BeatPad as a CLAP and VST3 plugin. Built on Fedora Copr from a source RPM
# made by .copr/Makefile, which also bundles the Rust crates (Source1) so the
# build itself needs no network. The version comes from plugin/Cargo.toml.
%global fallback_version 0.3.1
# The plugin is stripped and has no useful debug info.
%global debug_package %{nil}

Name:           beatpad-plugin
Version:        %{?pkg_version}%{!?pkg_version:%{fallback_version}}
Release:        1%{?dist}
Summary:        BeatPad drum machine as a CLAP and VST3 plugin (for Bitwig)

License:        GPL-3.0-or-later
URL:            https://github.com/anotherwildo/beatpad
Source0:        %{name}-%{version}.tar.gz
Source1:        %{name}-vendor-%{version}.tar.xz

ExclusiveArch:  x86_64
BuildRequires:  cargo
BuildRequires:  rust
BuildRequires:  gcc
BuildRequires:  pkgconfig(x11)
BuildRequires:  pkgconfig(x11-xcb)
BuildRequires:  pkgconfig(xcb)
BuildRequires:  pkgconfig(gl)
BuildRequires:  pkgconfig(wayland-client)

%description
BeatPad is a 16-step drum machine played from the Akai MPD218. This package
is the plugin version for Bitwig Studio and other Linux DAWs: the same sounds,
kits, patterns and pad layout, locked to the host's tempo and transport.
It installs BeatPad.clap in /usr/lib/clap and BeatPad.vst3 in /usr/lib/vst3.

%prep
%autosetup -n %{name}-%{version}
tar -xJf %{SOURCE1} -C plugin
cat plugin/vendor-config.toml >> plugin/.cargo/config.toml

%build
cd plugin
export CARGO_HOME=$PWD/.cargo-home
cargo build --release --offline --frozen --lib

%install
install -Dpm 0755 plugin/target/release/libbeatpad_plugin.so \
    %{buildroot}%{_prefix}/lib/clap/BeatPad.clap
# The VST3 is the same library, so link to it rather than install it twice.
mkdir -p %{buildroot}%{_prefix}/lib/vst3/BeatPad.vst3/Contents/x86_64-linux
ln -s ../../../../clap/BeatPad.clap \
    %{buildroot}%{_prefix}/lib/vst3/BeatPad.vst3/Contents/x86_64-linux/BeatPad.so

%check
cd plugin
export CARGO_HOME=$PWD/.cargo-home
cargo test --release --offline --frozen --lib

%files
%license plugin/LICENSE
%doc plugin/README.md
%dir %{_prefix}/lib/clap
%{_prefix}/lib/clap/BeatPad.clap
%dir %{_prefix}/lib/vst3
%{_prefix}/lib/vst3/BeatPad.vst3

%changelog
* Sun Dec 27 2026 anotherwildo - 0.3.1-1
- Saved sessions are the same whether Pattern was changed while playing or stopped (CLAP validator)

* Sun Dec 27 2026 anotherwildo - 0.3.0-1
- Shown as Ouroboros BeatPad in your DAW

* Fri Dec 18 2026 anotherwildo - 0.2.0-1
- SR-16 style kit, dynamic articulation, A/B variations, intro/outro,
  Perform mode and count-in, note repeat, 16 Levels and sample chopping

* Thu Dec 10 2026 anotherwildo - 0.1.0-1
- First package of the BeatPad plugin
