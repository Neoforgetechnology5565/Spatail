#!/usr/bin/env bash
# Creates an application-menu entry and a desktop icon that launch NeoForge with one double-click.
set -e
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chmod +x "$APP_DIR/Launch_NeoForge.sh" "$APP_DIR/Stop_NeoForge.sh"
ENTRY="[Desktop Entry]
Type=Application
Version=1.0
Name=NeoForge Spatial Intelligence Studio
GenericName=Point cloud and RGB-D engineering workstation
Comment=Advanced Point Cloud Processing, Spatial Computer Vision & 3D Geometry Reconstruction
Exec=\"$APP_DIR/Launch_NeoForge.sh\"
Path=$APP_DIR
Icon=$APP_DIR/assets/neoforge.png
Terminal=false
Categories=Science;Engineering;Graphics;
StartupNotify=true"
mkdir -p "$HOME/.local/share/applications"
echo "$ENTRY" > "$HOME/.local/share/applications/neoforge-studio.desktop"
chmod +x "$HOME/.local/share/applications/neoforge-studio.desktop"
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
if [ -d "$DESK" ]; then
  echo "$ENTRY" > "$DESK/NeoForge-Studio.desktop"; chmod +x "$DESK/NeoForge-Studio.desktop"
  command -v gio >/dev/null 2>&1 && gio set "$DESK/NeoForge-Studio.desktop" metadata::trusted true 2>/dev/null || true
fi
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
echo "Shortcut created in the application menu${DESK:+ and on $DESK}. (On GNOME: right-click the desktop icon -> 'Allow Launching' once.)"
