#!/usr/bin/env bash
# Build a Debian package from a PyInstaller one-folder bundle.
# Expects dist/PiOSD/ to exist (created by `pyinstaller piosd.spec`).
set -euo pipefail

VERSION="${VERSION:-0.1.0}"
ARCH="$(dpkg --print-architecture)"
PKG="piosd_${VERSION}_${ARCH}"
ROOT="dist/${PKG}"

rm -rf "$ROOT"
mkdir -p "$ROOT/DEBIAN"
mkdir -p "$ROOT/opt/piosd"
mkdir -p "$ROOT/usr/bin"
mkdir -p "$ROOT/usr/share/applications"

cp -r dist/PiOSD/. "$ROOT/opt/piosd/"
ln -sf /opt/piosd/PiOSD "$ROOT/usr/bin/piosd"

cat > "$ROOT/DEBIAN/control" <<EOF
Package: piosd
Version: ${VERSION}
Section: utility
Priority: optional
Architecture: ${ARCH}
Maintainer: PiOSD <noreply@example.com>
Description: MAVLink/Ardupilot camera OSD configurator
 Two-screen Python GUI that overlays MAVLink telemetry on a live camera feed.
EOF

cat > "$ROOT/usr/share/applications/piosd.desktop" <<EOF
[Desktop Entry]
Name=PiOSD
Comment=MAVLink camera OSD
Exec=/opt/piosd/PiOSD
Terminal=false
Type=Application
Categories=Utility;
EOF

dpkg-deb --build --root-owner-group "$ROOT" "dist/${PKG}.deb"
echo "Built: dist/${PKG}.deb"
