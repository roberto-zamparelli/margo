<p align="center"><img src="assets/margo.svg" width="96" alt="Margo icon"></p>

# Margo

**A PDF reader and annotator for people who read, annotate and comment scientific papers.**

Margo writes your comments *into the white space of the page*: you draw a rectangle over
a margin or a gap, and the text flows only into the white parts, column by column,
shrinking the font when it needs more room. A comment can carry a thin arrow to the
exact word it refers to, routed through the gaps between text lines. Everything is
saved as **standard PDF annotations**, so the result can be read in Okular, Evince,
Acrobat and other PDF readers.

![Margo screenshot](assets/screenshot.png)

> **Margo for Android tablets** is available too:
> [roberto-zamparelli/margo-android](https://github.com/roberto-zamparelli/margo-android)
> ([download the latest version](https://github.com/roberto-zamparelli/margo-android/releases/latest)).
> It is designed for pen input and uses the same annotation format, so a PDF annotated
> on the tablet stays fully editable in desktop Margo, and vice versa.

## Features

- **Shaped comments** that use only the white space inside the rectangle you draw and
  avoid text, figures and colored areas; the font shrinks automatically, down to a
  minimum size.
- **Between the lines**: zoom in and draw a thin rectangle between two lines of text to
  write a small correction there (the font goes below the usual minimum, as small as
  stays readable at that zoom).
- **Anchored comments**: click a word first, then draw the comment. The comment gets a
  light box and an arrow that runs horizontally and vertically between the lines.
- Full **editing** of comments: cursor, selection, cut/copy/paste; click a comment to
  select it, drag it elsewhere (the text re-flows and the arrow is re-routed), press Del
  to delete it, double-click to edit it.
- **Mark** tool, letter by letter, following text lines and columns: highlight,
  underline, strike out, red wavy underline, in six colors; **Clear** removes marks
  from the text you drag over (also partly, from the middle of a highlight).
- **Freehand drawing**; hold the mouse still for half a second to make the line straight.
  **Erase** (E) removes the drawings you drag across or click.
- **Comments panel** (F9): all comments of the document, searchable; edit a comment
  from the list or jump to it.
- **Text search** (Ctrl+F) with match case and whole words; finds phrases and
  hyphenated words across line breaks.
- **Text selection and copy**, with line breaks and hyphenation undone, also across
  pages (the document scrolls when the mouse nears the top or bottom edge); **rectangular
  selection** for table columns (rows become lines, cells are separated by tabs).
- **Links**: citations, cross-references and URLs; **back/forward** history.
- **Automatic reload** when the PDF changes on disk — handy while writing LaTeX.
- **Several documents** open at once, each with its own annotations and undo; switch
  from the Window menu or with Ctrl+Tab. Recent files in File › Open Recent.
- **Printing**, with the annotations; **Save Clean Copy** (File menu) saves a copy
  without comments, marks and/or drawings.
- **Digital signatures**: a signed PDF shows who signed it, when and why, and Margo
  checks each signature (with pyHanko): signed content intact, signature matching its
  certificate, and what changed after signing. Whether the signer's certificate comes
  from a trusted authority is not checked. Margo warns before anything that would
  affect the signatures; annotations are saved after the signature, which stays valid.
- **Facing pages**, **presentation mode** (F5), **dark mode** (View menu: light and dark
  swapped, colours kept; the PDF does not change), zoom with percentage, page counter.
- Unlimited **undo** (Ctrl+Z).

## Download (Windows, macOS, Linux)

Ready-to-run versions, which need no Python, are on the
[Releases page](https://github.com/roberto-zamparelli/margo/releases):
download the zip for your system, unzip it and start Margo.

- **Windows**: open the `Margo` folder and double-click `Margo.exe`. The first time,
  Windows SmartScreen may warn that the app is from an unknown publisher: choose
  *More info › Run anyway*. To open PDFs with Margo, right-click a PDF ›
  *Open with › Choose another app* and pick `Margo.exe`.
- **macOS** (Apple Silicon): move `Margo.app` to *Applications*. Because the app is not
  signed by an Apple developer account, the first time macOS refuses to open it: go
  to *System Settings › Privacy & Security* and click *Open Anyway* (or run
  `xattr -cr /Applications/Margo.app` in Terminal).
- **Linux**: unzip and run `Margo/Margo`; or use the installer below, which also adds a
  menu entry and the "Open with" association.

These packages are built automatically by GitHub from the code in this repository
(see `.github/workflows/build.yml`). To build one yourself, run `python3 build.py`
(on Windows: `py build.py`); the result appears in the `dist` folder.

For Android tablets: [download Margo for Android](https://github.com/roberto-zamparelli/margo-android/releases/latest)
(see [its page](https://github.com/roberto-zamparelli/margo-android) for installation).

## Installation from source (Linux)

Margo needs Python 3.10 or later. On Debian, Ubuntu, Kubuntu and similar systems:

```bash
sudo apt install python3-venv git
git clone https://github.com/roberto-zamparelli/margo.git
cd margo
bash install.sh
```

The installer works for the current user only (no root needed): it creates a private
Python environment in `~/.local/share/margo` with PyMuPDF, PySide6, NumPy and pyHanko, adds a
`margo` command and a menu entry with its icon, and registers Margo for PDF files
(right-click a PDF in your file manager › *Open with* › *Margo*).

Run it with:

```bash
margo paper.pdf
```

To update, pull the new version (`git pull`) and run `bash install.sh` again.
To remove it: `bash uninstall.sh` (your PDF files are not touched).

### Command line

```
margo [-p N] [-z PERCENT] [-f] [--find TEXT] [--present] [file.pdf]

  -p, --page N        open at page N
  -z, --zoom PERCENT  zoom in percent of the printed size (default: fit width)
  -f, --facing        show facing pages
  --find TEXT         search for TEXT and go to the first match
  --present           start in presentation mode
  -v, --version       show the version
  -h, --help          show this help
```

### Running without installing (any system)

```bash
python3 -m pip install -r requirements.txt
python3 margo.py paper.pdf
```

This should also work on Windows and macOS, where it has not been tested yet.

## Quick reference

| Key | Action |
|---|---|
| S / C / D | Select, Comment, Draw tools (V, Esc or clicking the active tool again: back to plain viewing) |
| Ctrl+drag (Select) | Rectangular selection: only the text inside, e.g. table columns |
| H / U / X / W / E | Mark tool: highlight, underline, strike out, wavy underline, clear marks |
| E (in Draw) | Eraser for drawings; D goes back to the pen |
| 1–6 | Color for marks and drawing |
| Right-click on empty space | Comment ↔ Mark; in Draw: next color (with the eraser: back to the pen) |
| Del | Delete the selected annotation |
| Ctrl+Z | Undo |
| Ctrl+F, F3, Shift+F3 | Find, next, previous |
| F9 | Comments panel |
| Alt+← / Alt+→ | Back / forward |
| Page Down / Page Up, Space | Next / previous screen, stopping at the top of each page |
| Ctrl+G | Go to page |
| Ctrl+wheel, Ctrl++ / Ctrl+- | Zoom |
| Fit button | Cycles: fit width → width without white margins (comments and drawings kept in view) → whole page |
| Ctrl+0 / Ctrl+9 / Ctrl+8 | Fit width / width without white margins / whole page |
| F | Facing pages |
| F5 | Presentation mode (Esc leaves) |
| Ctrl+O, Ctrl+W | Open (each document in its own view), close |
| Ctrl+Tab, Ctrl+Shift+Tab | Next / previous open document (also in the Window menu) |
| Ctrl+S, Ctrl+Shift+S | Save into the PDF, save as |
| Ctrl+P | Print (annotations included) |
| F1 | Quick reference inside the program |

## How annotations are stored

Comments are PDF *FreeText* annotations whose appearance is drawn by Margo; their plain
text is also stored in the standard *Contents* field, so every reader shows it in its
list of comments. Arrows are *PolyLine* annotations; highlights, underlines, strike-outs
and wavy lines are the standard text-markup annotations. Margo keeps a small private
record (`/MargoData`) in each of its annotations, which other readers ignore and which
lets Margo edit and move them later.

Annotations made with other programs are displayed and can be deleted, but not edited.
Note that Okular keeps annotations in its own storage until you save them into the PDF.

## Known limitations

- Comments use the standard Helvetica font, which covers Western European languages;
  other scripts are not supported yet.
- Text search and selection need a PDF with a text layer (not plain scans).
- Editing a Margo comment in another program may replace its shaped layout with a
  plain rectangle.

## License and credits

Margo is free software, released under the **GNU Affero General Public License,
version 3 or later** (see `LICENSE`). It is built on
[PyMuPDF](https://pymupdf.readthedocs.io/) / MuPDF by Artifex (AGPL),
[Qt](https://www.qt.io/) via [PySide6](https://doc.qt.io/qtforpython-6/) (LGPL) and
[NumPy](https://numpy.org/) (BSD) and [pyHanko](https://pyhanko.readthedocs.io/) (MIT).

Vibe-coded by **Roberto Zamparelli** with **Claude Opus 5.5** (Anthropic), 2026.
