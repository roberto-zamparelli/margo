#!/bin/bash
# Installs Margo for the current user (no root needed, except for python3-venv).
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DIR="$HOME/.local/share/margo"

if ! python3 -m venv --help >/dev/null 2>&1; then
    echo "Please run first:  sudo apt install python3-venv"; exit 1
fi

mkdir -p "$DIR" "$HOME/.local/bin" "$HOME/.local/share/applications"
[ -d "$DIR/venv" ] || python3 -m venv "$DIR/venv"
"$DIR/venv/bin/pip" install --quiet --upgrade pip
"$DIR/venv/bin/pip" install --quiet --upgrade pymupdf PySide6 numpy pyhanko
cp "$SRC/margo.py" "$DIR/margo.py"
mkdir -p "$HOME/.local/share/icons/hicolor/scalable/apps"
ICON="$HOME/.local/share/icons/hicolor/scalable/apps/margo.svg"
"$DIR/venv/bin/python" "$DIR/margo.py" --write-icon "$ICON"

cat > "$HOME/.local/bin/margo" <<EOS
#!/bin/bash
exec "$DIR/venv/bin/python" "$DIR/margo.py" "\$@"
EOS
chmod +x "$HOME/.local/bin/margo"

cat > "$HOME/.local/share/applications/margo.desktop" <<EOS
[Desktop Entry]
Type=Application
Name=Margo
Comment=PDF viewer and annotator
Exec=$HOME/.local/bin/margo %f
Icon=$ICON
StartupWMClass=Margo
MimeType=application/pdf;
Categories=Office;Viewer;
Terminal=false
EOS
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
gtk-update-icon-cache -q "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
# make KDE notice the new menu entry and icon right away
if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 >/dev/null 2>&1 || true; fi

echo "Installed. Run:  margo paper.pdf"
echo "(or right-click a PDF in Dolphin > Open With > Margo)"
