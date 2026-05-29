#!/usr/bin/env bash
# Build a portable AppImage from a PyInstaller one-folder bundle.
# Expects dist/PiOSD/ to exist (created by `pyinstaller piosd.spec`).
set -euo pipefail

VERSION="${VERSION:-0.1.0}"
ARCH="${ARCH:-x86_64}"
APPDIR="dist/PiOSD.AppDir"

rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin"
mkdir -p "$APPDIR/usr/share/applications"
mkdir -p "$APPDIR/usr/share/icons/hicolor/256x256/apps"

cp -r dist/PiOSD/. "$APPDIR/usr/bin/"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/PiOSD" "$@"
EOF
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/piosd.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PiOSD
Exec=PiOSD
Icon=piosd
Categories=Utility;
EOF
cp "$APPDIR/piosd.desktop" "$APPDIR/usr/share/applications/"

# Placeholder 256x256 transparent PNG (real icon can replace this later).
python3 - <<'PY'
import struct, zlib, pathlib
W = H = 256
sig = b"\x89PNG\r\n\x1a\n"
def chunk(t, d):
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0))
raw = b"".join(b"\x00" + b"\x00\x00\x00\x00" * W for _ in range(H))
idat = chunk(b"IDAT", zlib.compress(raw))
iend = chunk(b"IEND", b"")
pathlib.Path("dist/PiOSD.AppDir/piosd.png").write_bytes(sig + ihdr + idat + iend)
PY
cp "$APPDIR/piosd.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/piosd.png"
ln -sf piosd.png "$APPDIR/.DirIcon"

# Fetch and extract appimagetool (FUSE is unavailable in many CI containers,
# so we use the --appimage-extract trick).
if [ ! -x "./squashfs-root/AppRun" ]; then
    TOOL_URL="https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-${ARCH}.AppImage"
    curl -fSL "$TOOL_URL" -o appimagetool.AppImage
    chmod +x appimagetool.AppImage
    ./appimagetool.AppImage --appimage-extract >/dev/null
fi

ARCH="$ARCH" ./squashfs-root/AppRun "$APPDIR" "dist/PiOSD-${VERSION}-${ARCH}.AppImage"
echo "Built: dist/PiOSD-${VERSION}-${ARCH}.AppImage"
