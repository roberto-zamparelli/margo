#!/bin/bash
# Removes Margo from the current user's account (PDF files are not touched).
rm -rf "$HOME/.local/share/margo"
rm -f "$HOME/.local/bin/margo"
rm -f "$HOME/.local/share/applications/margo.desktop"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/margo.svg"
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
if command -v kbuildsycoca6 >/dev/null; then kbuildsycoca6 >/dev/null 2>&1 || true; fi
echo "Margo removed."
