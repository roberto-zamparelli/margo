#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Roberto Zamparelli
#
# Margo is free software: you can redistribute it and/or modify it under the
# terms of the GNU Affero General Public License as published by the Free
# Software Foundation, either version 3 of the License, or (at your option)
# any later version. It is distributed WITHOUT ANY WARRANTY; see the GNU
# Affero General Public License for more details.
"""
Margo - a PDF viewer / annotator for scientific papers

TOOLS (top toolbar row; the second row shows the options of the current tool)
  View mode (no tool selected; V, Esc, or click the active tool again):
               drag to move the page; click a link to follow it. Click an
               annotation to select it (Del deletes it, a comment can be
               dragged elsewhere); double-click a comment to edit it.
  S  Select    drag over the text, then Ctrl+C to copy it. Right-click the
               selection to copy, highlight, underline or strike it out.
               Rectangle mode (second row, or Ctrl+drag): only the text inside
               the rectangle, row by row, cells separated by tabs (tables).
  C  Comment   drag a rectangle and type: the text fills only the white parts
               of the rectangle, column by column, and shrinks when needed.
               Click on a word first to get a comment with a box and an arrow
               pointing to that word. Enter = new paragraph, Esc = finish.
               While typing: arrows, Home/End, Shift+movement to select,
               Ctrl+A/C/X/V. Right-click on empty space: switch to Mark.
     Mark      H highlight, U underline, X strike out, W wavy underline,
               E clear (removes these marks); 1-6 choose the color. Drag over the text, letter by letter.
               Right-click on empty space: back to Comment.
  D  Draw      freehand; hold the mouse still for half a second to make the
               line straight. Right-click: next color.

NAVIGATION
  Alt+Left / Alt+Right (or mouse side buttons)  back / forward after links,
  Ctrl+G (go to page) or long scroll-bar jumps.  Ctrl+click follows a link
  from any tool.  F facing pages.  F5 presentation (Esc leaves).
  Ctrl+wheel, Ctrl++ / Ctrl+- zoom (the % button has presets). Fit button: width,
  width without white margins, whole page (Ctrl+0, Ctrl+9, Ctrl+8).

SEARCH AND COMMENTS
  Ctrl+F find text (Enter / F3 next, Shift+Enter / Shift+F3 previous,
  options: match case, whole words).  F9 list of all comments, with search:
  click one to edit its text, double-click to go to it.

FILES AND DOCUMENTS (File, View, Window and Help menus)
  Ctrl+O open (several files at once are fine: each gets its own view),
  Ctrl+W close, Ctrl+S save annotations into the PDF, Ctrl+Shift+S save as,
  Ctrl+P print (annotations included), Ctrl+Z undo. File > Save Clean Copy
  saves a copy without comments, marks and/or drawings. Digitally signed PDFs
  show a green strip with the signer, date and reason (File > Digital
  Signatures for details). Each signature is checked: content intact,
  signature matching its certificate, changes after signing (the signer's
  identity is not checked). With two or more documents
  open, the Window menu lists them; Ctrl+Tab / Ctrl+Shift+Tab switch between
  them. The PDF is reloaded automatically when it changes on disk
  (e.g. after a LaTeX run). Annotations are standard PDF annotations,
  visible in Okular, Evince, Acrobat, etc.
"""

import sys
import os

VERSION = "0.23"
REPO_URL = "https://github.com/roberto-zamparelli/margo"
import json
import math
import re
import getpass
from collections import OrderedDict

import numpy as np

try:
    import pymupdf as fitz
except ImportError:  # older PyMuPDF
    import fitz

from PySide6.QtCore import (Qt, QTimer, QPointF, QRectF, QEvent, QByteArray, QUrl, QPoint, QSize,
                            QLoggingCategory, QSettings)
from PySide6.QtGui import (QImage, QPainter, QColor, QPen, QFont, QKeySequence, QCursor,
                           QAction, QActionGroup, QGuiApplication, QPolygonF,
                           QPalette, QFontDatabase, QDesktopServices, QPixmap,
                           QIcon, QClipboard, QShortcut, QPageLayout)
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QScrollArea,
                               QVBoxLayout, QFileDialog, QMessageBox, QMenu,
                               QInputDialog, QLabel, QToolButton, QSizePolicy, QDockWidget,
                               QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit,
                               QPushButton, QToolBar, QStackedWidget, QProgressDialog,
                               QDialog, QDialogButtonBox, QCheckBox, QFrame, QHBoxLayout)
from PySide6.QtPrintSupport import QPrinter, QPrintDialog, QAbstractPrintDialog

# ---------------------------------------------------------------- settings
COMMENT_COLOR = (0.78, 0.0, 0.0)     # RGB 0..1 (the default: red)
COMMENT_COLORS = [("red", (0.78, 0.0, 0.0)), ("black", (0.10, 0.10, 0.10)),
                  ("blue", (0.05, 0.25, 0.75))]
COMMENT_MAX_FS = 9.0                 # largest font size for comments (pt)
COMMENT_MIN_FS = 4.0                 # below this, typing is blocked
COMMENT_FS_STEP = 0.25
COMMENT_PAD = 1.5                    # clearance kept around page content (pt)
BOX_PAD = 3.0                        # space between an anchored comment and its box (pt)
LEADER_WIDTH = 0.5                   # line width of boxes and leader arrows (pt)
LEADER_SEARCH = 40                   # how far (pt) to look for a white gap
ARROW_LEN = 3.0                      # length of the arrowhead (pt)
LEADER_LIGHTEN = 0.55                # box and arrow: comment color mixed with white
LINE_SPACING = 1.15                  # line height = font size * this
CONT_MARK = ">"                      # marks a jump to the next column
MIN_SLOT_EM = 5.0                    # ignore white gaps narrower than 5 x font size
INK_COLOR = (0.78, 0.0, 0.0)
INK_WIDTH = 1.0                      # pt
HIGHLIGHT_LIGHTEN = 0.5               # 0 = full color, 1 = white
HOLD_MS = 500                        # hold time that straightens a stroke
MASK_SCALE = 4                       # pixels per pt for white-space detection
# Writing between the lines (as in Margo for Android): when a rectangle has no white
# space by the rules above, a zoomed-in view may use a thinner clearance and fonts
# below COMMENT_MIN_FS; a comment smaller than that is such a "tight" comment.
TIGHT_PAD = 0.3                      # clearance around page content (pt)
TIGHT_MIN_FS = 1.5                   # smallest font size at any zoom
TIGHT_MAX_FS = COMMENT_MIN_FS - COMMENT_FS_STEP
TIGHT_BOX_PAD = 0.3                  # box around an anchored tight comment
TIGHT_READABLE_PX = 8.0              # font size on screen below which it is not offered
ENLARGE_HINT = " To write between the lines, enlarge the text (zoom in) and try again."
INK_THRESHOLD = 242                  # a pixel is "occupied" if any of R, G, B is below this
                                     # (so pale colored areas count, not only dark ink)
POLL_MS = 700                        # how often to check the file for changes
AUTHOR = getpass.getuser()

HELV = fitz.Font("helv")
try:                                            # no MuPDF chatter on the terminal
    fitz.TOOLS.mupdf_display_errors(False)
    fitz.TOOLS.mupdf_display_warnings(False)
    fitz.set_messages(path=os.devnull)
except Exception:
    pass


def text_w(s, fs):
    return HELV.text_length(s, fontsize=fs)


def encodable(ch):
    """Characters that the standard Helvetica font of the PDF can show."""
    try:
        ch.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


# ======================================================== layout engine
def _dilate(m, r):
    """Grow occupied areas of boolean mask m by r pixels (box dilation)."""
    if r <= 0:
        return m
    k = 2 * r + 1
    c = np.cumsum(np.pad(m.astype(np.int32), ((0, 0), (r + 1, r))), axis=1)
    h = (c[:, k:] - c[:, :-k]) > 0
    c = np.cumsum(np.pad(h.astype(np.int32), ((r + 1, r), (0, 0))), axis=0)
    return (c[k:, :] - c[:-k, :]) > 0


def _runs(free):
    """(start, end) index pairs of the True runs in a boolean vector."""
    d = np.diff(np.concatenate(([0], free.astype(np.int8), [0])))
    return zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1))


class Layout:
    def __init__(self, fs, lines, marks, slots, pieces, nl_starts):
        self.fs = fs              # font size
        self.lines = lines        # [(x, baseline_y, text)]
        self.marks = marks        # [(x, baseline_y, ">")]
        self.slots = slots        # [(y, x0, x1)] white strips (for preview)
        self.pieces = pieces      # [(start, end, x, baseline_y, strip_right_edge)]
        self.nl_starts = nl_starts  # {char index after a newline: (x, baseline_y, right)}

    def carets(self, text):
        """Screen position (x, baseline) of every cursor position 0..len(text)."""
        fs = self.fs
        sp = text_w(" ", fs)
        pos = [None] * (len(text) + 1)
        lim = [None] * (len(text) + 1)
        for c, (x, b, xr) in self.nl_starts.items():
            pos[c], lim[c] = (x, b), xr
        for s, e, x, b, xr in self.pieces:
            for c in range(s, e + 1):
                pos[c], lim[c] = (x + text_w(text[s:c], fs), b), xr
        for c in range(len(pos)):
            if pos[c] is None:
                if c == 0:
                    if self.slots:
                        y, x0, x1 = self.slots[0]
                        pos[0] = (x0, y + fs * LINE_SPACING * 0.5 + fs * 0.35)
                        lim[0] = x1
                    else:
                        pos[0], lim[0] = (0.0, 0.0), 0.0
                else:
                    px, pb = pos[c - 1]
                    lim[c] = lim[c - 1]
                    nx = px + (sp if text[c - 1] == " " else 0.0)
                    pos[c] = (min(nx, lim[c]), pb)
        return pos


def occupancy(page, scale, clip=None, threshold=None):
    """Boolean mask of the non-white pixels of a page (any color counts)."""
    t = INK_THRESHOLD if threshold is None else threshold
    pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip,
                          colorspace=fitz.csRGB, alpha=False, annots=True)
    a = np.frombuffer(pix.samples, dtype=np.uint8)
    a = a.reshape(pix.height, pix.stride)[:, :pix.width * 3].reshape(pix.height, pix.width, 3)
    return a.min(axis=2) < t, pix.x, pix.y


# Dark mode: light and dark swapped but colours kept (CSS invert + hue-rotate(180deg),
# as in Margo for Android), so a yellow highlight stays yellowish, red comments reddish.
_HUE180 = np.array([[-0.574, 1.430, 0.144],
                    [0.426, 0.430, 0.144],
                    [0.426, 1.430, -0.856]], dtype=np.float32)


def dark_samples(pix):
    """The RGB samples of pix (alpha=False) in dark mode, as bytes."""
    a = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.stride)
    rgb = a[:, :pix.width * 3].reshape(pix.height, pix.width, 3).astype(np.float32)
    out = np.empty_like(a)
    # hue-rotate(invert(v)) = 255 - H v, since each row of H sums to 1
    v = 255.0 - rgb @ _HUE180.T
    out[:, :pix.width * 3] = np.clip(v + 0.5, 0, 255).astype(np.uint8).reshape(pix.height, -1)
    out[:, pix.width * 3:] = 0
    return out.tobytes()


class FreeSpace:
    """The white space inside a rectangle of a page, and text flow into it."""

    def __init__(self, page, rect, tight_min=None):
        """tight_min: the between-the-lines rules, from that font size."""
        self.rect = fitz.Rect(rect)
        pad = COMMENT_PAD if tight_min is None else TIGHT_PAD
        self.min_fs = COMMENT_MIN_FS if tight_min is None else tight_min
        self.max_fs = COMMENT_MAX_FS if tight_min is None else TIGHT_MAX_FS
        s = MASK_SCALE
        occ, px, py = occupancy(page, s, clip=self.rect)
        occ = _dilate(occ, int(np.ceil(pad * s - 1e-9)))
        self.h, self.w = occ.shape
        self.ox, self.oy = px / s, py / s            # page coords of pixel (0,0)
        self.cum = np.zeros((self.h + 1, self.w), dtype=np.int32)
        np.cumsum(occ, axis=0, out=self.cum[1:])
        self._regions = {}

    def _intervals(self, y, lh, min_w):
        s, r = MASK_SCALE, self.rect
        ry0 = max(0, int(np.floor((y - self.oy) * s)))
        ry1 = min(self.h, int(np.ceil((y + lh - self.oy) * s)))
        free = (self.cum[ry1] - self.cum[ry0]) == 0
        ivs = []
        for a, b in _runs(free):
            x0 = max(r.x0, self.ox + a / s)
            x1 = min(r.x1, self.ox + b / s)
            if x1 - x0 >= min_w:
                ivs.append((x0, x1))
        return ivs

    # -- horizontal white strips, one text line high
    def _bands(self, fs):
        r = self.rect
        lh = fs * LINE_SPACING
        min_w = MIN_SLOT_EM * fs
        out = []
        y = r.y0
        while y + lh <= r.y1 + 1e-6:
            # look up to half a line further down for a wider strip, so that
            # descenders of the line above do not cut notches into the band
            best = None
            yy = y
            while (yy <= (best[0] if best and best[2] else y) + 0.5 * lh + 1e-6
                   and yy + lh <= r.y1 + 1e-6):
                ivs = self._intervals(yy, lh, min_w)
                tot = sum(b - a for a, b in ivs)
                if best is None or tot > best[1] + 0.5:
                    best = (yy, tot, ivs)
                yy += 0.5
            if best and best[2]:
                out.append((best[0], best[2]))
                y = best[0] + lh
            else:
                y = yy
        return out

    # -- strips chained into columns ("regions"), in reading order
    def regions(self, fs):
        key = round(fs * 100)
        if key in self._regions:
            return self._regions[key]

        def ov(a0, a1, b0, b1):
            return min(a1, b1) - max(a0, b0)

        def linked(p, x0, x1):
            return ov(p[1], p[2], x0, x1) >= 0.5 * min(p[2] - p[1], x1 - x0)

        regions, prev = [], []
        for y, ivs in self._bands(fs):
            cur = []
            for x0, x1 in ivs:
                idx = None
                cands = [p for p in prev if linked(p, x0, x1)]
                if len(cands) == 1:
                    p = cands[0]
                    if sum(1 for u0, u1 in ivs if linked(p, u0, u1)) == 1:
                        idx = p[0]          # one-to-one continuation
                if idx is None:
                    regions.append([])
                    idx = len(regions) - 1
                regions[idx].append((y, x0, x1))
                cur.append((idx, x0, x1))
            prev = cur
        regions.sort(key=lambda reg: (reg[0][0], reg[0][1]))
        self._regions[key] = regions
        return regions

    # -- put text into the regions at a given font size
    def flow(self, text, fs):
        regions = self.regions(fs)
        slots = [(ri, y, x0, x1) for ri, reg in enumerate(regions)
                 for (y, x0, x1) in reg]
        # tokens: [start, end] of a word in text, or ("nl", index of the newline)
        tokens = []
        for m in re.finditer(r"\n|[^\s]+", text):
            if m.group() == "\n":
                tokens.append(("nl", m.start()))
            else:
                tokens.append([m.start(), m.end()])
        lh = fs * LINE_SPACING
        sp = text_w(" ", fs)
        mark_w = text_w(" " + CONT_MARK, fs)

        def baseline(y):
            return y + lh * 0.5 + fs * 0.35

        widest = max((x1 - x0 for _, _, x0, x1 in slots), default=0.0)
        lines, marks, pieces, nl_starts = [], [], [], {}
        i = k = 0
        while i < len(tokens) and k < len(slots):
            ri, y, x0, x1 = slots[k]
            jump = (k + 1 < len(slots) and slots[k + 1][0] != ri
                    and slots[k + 1][1] <= y + 0.5)   # next column is beside, not below
            avail = x1 - x0 - (mark_w if jump else 0.0)
            words, w = [], 0.0
            while i < len(tokens):
                t = tokens[i]
                if t[0] == "nl":
                    i += 1
                    if k + 1 < len(slots):
                        _, ny, nx0, nx1 = slots[k + 1]
                        nl_starts[t[1] + 1] = (nx0, baseline(ny), nx1)
                    break
                a, e = t
                word = text[a:e]
                tw_ = text_w(word, fs)
                extra = sp if words else 0.0
                if w + extra + tw_ <= avail:
                    pieces.append((a, e, x0 + w + extra, baseline(y), x1))
                    words.append(word)
                    w += extra + tw_
                    i += 1
                elif not words and tw_ > widest - mark_w:   # longer than any strip: split
                    n = 0
                    while n < len(word) and text_w(word[:n + 1], fs) <= avail:
                        n += 1
                    if n:
                        pieces.append((a, a + n, x0, baseline(y), x1))
                        words.append(word[:n])
                        tokens[i] = [a + n, e]
                    break
                else:
                    break
            if words:
                lines.append((x0, baseline(y), " ".join(words)))
            if jump and i < len(tokens):
                marks.append((x1 - text_w(CONT_MARK, fs), baseline(y), CONT_MARK))
            k += 1
        fits = i >= len(tokens)
        return Layout(fs, lines, marks, [(y, x0, x1) for _, y, x0, x1 in slots],
                      pieces, nl_starts), fits

    # -- largest font size at which the text fits (None: does not fit)
    def has_room(self):
        """Whether any text at all fits (at the smallest font size)."""
        return bool(self.regions(self.min_fs))

    def fit(self, text):
        sizes = np.arange(self.min_fs, self.max_fs + 1e-9, COMMENT_FS_STEP)

        def attempt(j):
            lay, ok = self.flow(text, float(sizes[j]))
            return lay if ok else None

        best = attempt(len(sizes) - 1)
        if best is not None:
            return best
        lo_lay = attempt(0)
        if lo_lay is None:
            return None
        lo, hi = 0, len(sizes) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lay = attempt(mid)
            if lay is not None:
                lo, lo_lay = mid, lay
            else:
                hi = mid
        return lo_lay




# ======================================================== writing annotations
def _pdf_string(s):
    out = []
    for c in s.encode("cp1252", errors="replace"):
        if c in (0x28, 0x29, 0x5C):
            out.append("\\" + chr(c))
        elif 32 <= c < 127:
            out.append(chr(c))
        else:
            out.append("\\%03o" % c)
    return "(" + "".join(out) + ")"


def text_box(lay, rect):
    """Box around the placed text of a comment (inside its rectangle)."""
    boxes = [fitz.Rect(x, b - lay.fs * 0.8, x + text_w(t, lay.fs), b + lay.fs * 0.25)
             for x, b, t in list(lay.lines) + list(lay.marks)]
    if not boxes:
        return None
    r = boxes[0]
    for q in boxes[1:]:
        r |= q
    pad = TIGHT_BOX_PAD if lay.fs < COMMENT_MIN_FS else BOX_PAD
    return fitz.Rect(r.x0 - pad, r.y0 - pad, r.x1 + pad, r.y1 + pad)


def layout_for(page, rect, text, old_fs):
    """Lay out a comment that had font size old_fs: a tight one may stay tight."""
    lay = FreeSpace(page, rect).fit(text)
    if lay is None and old_fs < COMMENT_MIN_FS:
        lay = FreeSpace(page, rect, tight_min=old_fs).fit(text)
    return lay


def annots_signature(page):
    """What a page's annotations look like (to tell whether they differ from the file)."""
    out = []
    for a in page.annots():
        r = a.rect
        stroke = (a.colors or {}).get("stroke") or ()
        out.append((a.type[0], round(r.x0, 1), round(r.y0, 1), round(r.x1, 1), round(r.y1, 1),
                    (a.info or {}).get("content", ""), tuple(round(c, 3) for c in stroke)))
    return sorted(out)


def write_comment(page, rect, text, lay, color=COMMENT_COLOR, anchor=None, leader=None):
    """A FreeText annotation whose appearance is our own shaped layout.
    With an anchor point, the text gets a box and a leader line with an
    arrow pointing at the anchor (routed if 'leader' is not given)."""
    doc = page.parent
    rect = fitz.Rect(rect)
    color = tuple(color)
    box = text_box(lay, rect) if anchor else None
    if box is not None and leader is None:
        leader = route_leader(InkMap(page), anchor[0], anchor[1], box)
    area = fitz.Rect(rect) if box is None else (fitz.Rect(rect) | box) & page.rect
    annot = page.add_freetext_annot(area, text, fontsize=lay.fs,
                                    fontname="helv", text_color=color)
    annot.set_info(title=AUTHOR, content=text)
    annot.update()          # let MuPDF finish its own work first ...
    xref = annot.xref       # ... then replace the appearance with ours

    res = ("<< /Font << /MargoF << /Type /Font /Subtype /Type1 "
           "/BaseFont /Helvetica /Encoding /WinAnsiEncoding >> >> >>")
    ap = doc.get_new_xref()
    doc.update_object(ap, "<< /Type /XObject /Subtype /Form /BBox [0 0 %.3f %.3f] "
                      "/Resources %s >>" % (area.width, area.height, res))
    ops = ["q"]
    if box is not None:
        ops.append("%.3f %.3f %.3f RG %.2f w" % (lighter(color, LEADER_LIGHTEN) + (LEADER_WIDTH,)))
        ops.append("%.2f %.2f %.2f %.2f re S" % (box.x0 - area.x0, area.y1 - box.y1,
                                                 box.width, box.height))
    ops += ["%.3f %.3f %.3f rg" % color, "BT", "/MargoF %.2f Tf" % lay.fs]
    for x, b, t in list(lay.lines) + list(lay.marks):
        ops.append("1 0 0 1 %.2f %.2f Tm %s Tj" % (x - area.x0, area.y1 - b, _pdf_string(t)))
    ops += ["ET", "Q"]
    doc.update_stream(ap, "\n".join(ops).encode("latin-1"))
    doc.xref_set_key(xref, "AP", "<< /N %d 0 R >>" % ap)
    doc.xref_set_key(xref, "BS", "<< /W 0 >>")
    doc.xref_set_key(xref, "CL", "null")
    cid = "margo-%d-%d" % (page.number, xref)
    data = {"v": 3, "id": cid, "rect": [float(v) for v in rect], "text": text,
            "fs": float(lay.fs), "color": list(color),
            "lines": [[float(x), float(b), t] for x, b, t in lay.lines],
            "marks": [[float(x), float(b), t] for x, b, t in lay.marks]}
    if box is not None and leader and len(leader) >= 2:
        data["anchor"] = [float(anchor[0]), float(anchor[1])]
        data["leader"] = [[float(x), float(y)] for x, y in leader]
        la = page.add_polyline_annot([fitz.Point(x, y) for x, y in leader])
        la.set_colors(stroke=lighter(color, LEADER_LIGHTEN))
        la.set_border(width=LEADER_WIDTH)
        la.set_line_ends(fitz.PDF_ANNOT_LE_OPEN_ARROW, fitz.PDF_ANNOT_LE_NONE)
        la.set_info(title=AUTHOR)
        la.update()
        _leader_appearance(doc, la, leader, lighter(color, LEADER_LIGHTEN))
        doc.xref_set_key(la.xref, "MargoData",
                         fitz.get_pdf_str(json.dumps({"kind": "leader", "id": cid})))
    elif anchor:
        data["anchor"] = [float(anchor[0]), float(anchor[1])]
    doc.xref_set_key(xref, "MargoData", fitz.get_pdf_str(json.dumps(data)))
    return xref


def _leader_appearance(doc, annot, pts, color):
    """Thin line with a small open arrowhead at the first point."""
    r = annot.rect
    loc = [(x - r.x0, r.y1 - y) for x, y in pts]
    ops = ["q", "%.3f %.3f %.3f RG %.2f w 1 J 1 j" % (tuple(color) + (LEADER_WIDTH,))]
    ops.append("%.2f %.2f m " % loc[0] + " ".join("%.2f %.2f l" % p for p in loc[1:]) + " S")
    (tx, ty), (nx, ny) = loc[0], loc[1]
    dx, dy = nx - tx, ny - ty
    n = (dx * dx + dy * dy) ** 0.5 or 1.0
    dx, dy = dx / n, dy / n
    L, W = ARROW_LEN, ARROW_LEN * 0.45
    for sgn in (1, -1):
        ops.append("%.2f %.2f m %.2f %.2f l S" % (
            tx + L * dx - sgn * W * dy, ty + L * dy + sgn * W * dx, tx, ty))
    ops.append("Q")
    ap = doc.get_new_xref()
    doc.update_object(ap, "<< /Type /XObject /Subtype /Form /BBox [0 0 %.3f %.3f] >>"
                      % (r.width, r.height))
    doc.update_stream(ap, "\n".join(ops).encode("latin-1"))
    doc.xref_set_key(annot.xref, "AP", "<< /N %d 0 R >>" % ap)


def margo_data(doc, xref):
    k = doc.xref_get_key(xref, "MargoData")
    if k[0] != "string":
        return None
    try:
        return json.loads(k[1])
    except ValueError:
        return None


def remove_annot(page, xref):
    """Delete an annotation; for a comment, also its leader line."""
    doc = page.parent
    a = find_annot(page, xref)
    if a is None:
        return
    d = margo_data(doc, xref)
    page.delete_annot(a)
    cid = d.get("id") if d else None
    if cid:
        for l in [x.xref for x in page.annots() if x.type[1] == "PolyLine"]:
            ld = margo_data(doc, l)
            if ld and ld.get("kind") == "leader" and ld.get("id") == cid:
                page.delete_annot(find_annot(page, l))


# ======================================================== leader routing
class InkMap:
    """Where the page has ink, with prefix sums for fast segment tests."""
    S = 2                                   # pixels per pt

    def __init__(self, page):
        s = self.S
        dark, _, _ = occupancy(page, s)
        # ink itself costs fully; being very close to ink costs a little, so
        # that lines run in the middle of the gaps between text lines
        ink = (10 * _dilate(dark, 2).astype(np.int32)       # within 1 pt: like ink
               + 4 * _dilate(dark, 5).astype(np.int32))      # within 2.5 pt: avoid
        self.h, self.w = ink.shape
        self.rc = np.zeros((self.h, self.w + 1), dtype=np.int32)
        self.rc[:, 1:] = np.cumsum(ink, axis=1)
        self.cc = np.zeros((self.h + 1, self.w), dtype=np.int32)
        self.cc[1:, :] = np.cumsum(ink, axis=0)
        self.width, self.height = self.w / s, self.h / s

    def _ix(self, x):
        return np.clip(np.round(np.asarray(x, dtype=float) * self.S).astype(int), 0, self.w - 1)

    def _iy(self, y):
        return np.clip(np.round(np.asarray(y, dtype=float) * self.S).astype(int), 0, self.h - 1)

    def hink(self, y, x0, x1):
        """pt of ink along the horizontal segment(s) y, x0..x1 (broadcasting)."""
        yi = self._iy(y)
        a = self._ix(np.minimum(x0, x1))
        b = self._ix(np.maximum(x0, x1))
        return (self.rc[yi, b + 1] - self.rc[yi, a]) / (10.0 * self.S)

    def vink(self, x, y0, y1):
        xi = self._ix(x)
        a = self._iy(np.minimum(y0, y1))
        b = self._iy(np.maximum(y0, y1))
        return (self.cc[b + 1, xi] - self.cc[a, xi]) / (10.0 * self.S)


def _simplify(pts):
    out = []
    for p in pts:
        p = (round(float(p[0]), 2), round(float(p[1]), 2))
        if out and abs(out[-1][0] - p[0]) < 0.05 and abs(out[-1][1] - p[1]) < 0.05:
            continue
        out.append(p)
    i = 1
    while i < len(out) - 1:                 # drop middle points of straight runs
        (x0, y0), (x1, y1), (x2, y2) = out[i - 1], out[i], out[i + 1]
        if (abs(x0 - x1) < 0.05 and abs(x1 - x2) < 0.05) or \
           (abs(y0 - y1) < 0.05 and abs(y1 - y2) < 0.05):
            out.pop(i)
        else:
            i += 1
    return out


def route_leader(ink, ax, ay, box, w_ink=30.0, w_turn=6.0):
    """Orthogonal path from the anchor (ax, ay) to the edge of box, preferring
    the white gaps between text lines. Tries every route of the form
    vertical-horizontal-vertical-horizontal and keeps the cheapest
    (length + ink crossed + turns)."""
    B = fitz.Rect(box)
    if B.contains(fitz.Point(ax, ay)):
        return []
    step = 0.5
    if B.x0 > ax + 2 or B.x1 < ax - 2:              # box to the side: enter left/right
        xe = B.x0 if B.x0 > ax else B.x1
        sg = 1.0 if xe > ax else -1.0
        Y = np.arange(max(1.0, ay - LEADER_SEARCH), min(ink.height - 1, ay + LEADER_SEARCH), step)
        X = np.append(np.arange(ax + sg * step, xe, sg * step), xe)
        ye = np.clip(Y, B.y0 + 2, B.y1 - 2)
        YY, XX, YE = Y[:, None], X[None, :], ye[:, None]
        v1 = (np.abs(Y - ay) + w_ink * ink.vink(ax, ay, Y))[:, None]
        h1 = np.abs(XX - ax) + w_ink * ink.hink(YY, ax, XX)
        v2 = np.abs(YE - YY) + w_ink * ink.vink(XX, YY, YE) * (np.abs(YE - YY) > 0.1)
        h2 = np.abs(xe - XX) + w_ink * ink.hink(YE, XX, xe) * (np.abs(xe - XX) > 0.1)
        segs = ((np.abs(Y - ay) > 0.1)[:, None] + 1 + (np.abs(YE - YY) > 0.1)
                + (np.abs(xe - XX) > 0.1))
        cost = v1 + h1 + v2 + h2 + w_turn * (segs - 1)
        iy, ix = np.unravel_index(int(np.argmin(cost)), cost.shape)
        yg, xc, y_e = Y[iy], X[ix], ye[iy]
        pts = [(ax, ay), (ax, yg), (xc, yg), (xc, y_e), (xe, y_e)]
    else:                                           # box above/below: enter top/bottom
        ye = B.y0 if B.y0 > ay else B.y1
        sg = 1.0 if ye > ay else -1.0
        Y = np.append(np.arange(ay, ye, sg * step), ye)
        X = np.arange(B.x0 + 2, B.x1 - 2 + 1e-6, step)
        if not len(X):
            X = np.array([(B.x0 + B.x1) / 2])
        YY, XX = Y[:, None], X[None, :]
        v1 = (np.abs(Y - ay) + w_ink * ink.vink(ax, ay, Y))[:, None]
        h1 = np.abs(XX - ax) + w_ink * ink.hink(YY, ax, XX) * (np.abs(XX - ax) > 0.1)
        v2 = np.abs(ye - YY) + w_ink * ink.vink(XX, YY, ye) * (np.abs(ye - YY) > 0.1)
        segs = ((np.abs(Y - ay) > 0.1)[:, None] + (np.abs(XX - ax) > 0.1)
                + (np.abs(ye - YY) > 0.1))
        cost = v1 + h1 + v2 + w_turn * np.maximum(segs - 1, 0)
        iy, ix = np.unravel_index(int(np.argmin(cost)), cost.shape)
        yg, xc = Y[iy], X[ix]
        pts = [(ax, ay), (ax, yg), (xc, yg), (xc, ye)]
    return _simplify(pts)


def lighter(rgb, k=None):
    """Mix a color with white (highlights look better pale)."""
    k = HIGHLIGHT_LIGHTEN if k is None else k
    return tuple(c + (1.0 - c) * k for c in rgb)


MARKUP_TYPES = {"Highlight": "highlight", "Underline": "underline",
                "StrikeOut": "strikeout", "Squiggly": "squiggly"}


def write_highlight(page, rects, color, style="highlight", raw=False):
    """Text markup: highlight, underline, strikeout or squiggly (wavy) line."""
    add = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
           "strikeout": page.add_strikeout_annot, "squiggly": page.add_squiggly_annot}[style]
    if style == "highlight" and not raw:
        color = lighter(color)
    annot = add(quads=[fitz.Rect(r).quad for r in rects])
    annot.set_colors(stroke=tuple(color))
    annot.set_info(title=AUTHOR)
    annot.update()
    return annot.xref


def write_ink(page, strokes, color=INK_COLOR, width=INK_WIDTH):  # noqa
    annot = page.add_ink_annot([[(float(x), float(y)) for x, y in st] for st in strokes])
    annot.set_colors(stroke=tuple(color))
    annot.set_border(width=width)
    annot.set_info(title=AUTHOR)
    annot.update()
    return annot.xref


def write_line(page, p1, p2, color=INK_COLOR, width=INK_WIDTH):
    annot = page.add_line_annot(fitz.Point(*p1), fitz.Point(*p2))
    annot.set_colors(stroke=tuple(color))
    annot.set_border(width=width)
    annot.set_info(title=AUTHOR)
    annot.update()
    return annot.xref


# ======================================================== digital signatures
SIG_KINDS = {"/adbe.pkcs7.detached": "PKCS#7", "/adbe.pkcs7.sha1": "PKCS#7 (SHA-1)",
             "/adbe.x509.rsa_sha1": "X.509 (RSA-SHA1)", "/ETSI.CAdES.detached": "PAdES",
             "/ETSI.RFC3161": "document timestamp"}


def _pdf_date(s):
    """'D:20261203101500+01'00'' -> '3 Dec 2026, 10:15'."""
    m = re.match(r"D?:?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?", s or "")
    if not m:
        return s or ""
    y, mo, d, h, mi = [int(g) if g else None for g in m.groups()]
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
    out = "%s %s %d" % (d or "", months[(mo or 1) - 1], y) if mo else str(y)
    if h is not None:
        out += ", %02d:%02d" % (h, mi or 0)
    return out.strip()


def _signer_from_certificate(data, byterange):
    """Signer's name from the certificate inside the signature (needs the
    'cryptography' library; returns '' if it is not available)."""
    try:
        from cryptography.hazmat.primitives.serialization import pkcs7
        from cryptography.x509.oid import NameOID
        seg = data[byterange[1]:byterange[2]].strip().strip(b"<>")
        raw = bytes.fromhex(seg.decode("ascii")).rstrip(b"\x00")
        certs = pkcs7.load_der_pkcs7_certificates(raw)
        for c in certs:          # the signer's certificate is normally not a CA
            cn = c.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
            if cn:
                return cn[0].value
    except Exception:
        pass
    return ""


def read_signatures(doc, path):
    """What the digital signatures of a PDF state (not verified):
    [{name, date, reason, location, kind, page, rect, field, covers_all, certified}]."""
    try:
        if doc.get_sigflags() < 1:
            return []
    except Exception:
        return []
    data = b""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        pass
    size = len(data)

    def get(x, key):
        try:
            k = doc.xref_get_key(x, key)
        except Exception:
            return ""
        return k[1] if k[0] not in ("null",) else ""

    def info(vx, pno, rect, field):
        br = [int(n) for n in re.findall(r"\d+", get(vx, "ByteRange"))]
        end = br[2] + br[3] if len(br) == 4 else 0
        name = get(vx, "Name")
        if not name and len(br) == 4 and data:
            name = _signer_from_certificate(data, br)
        ref = get(vx, "Reference")
        for n in re.findall(r"(\d+) 0 R", ref):
            try:
                ref += doc.xref_object(int(n))
            except Exception:
                pass
        certified = None
        if "/DocMDP" in ref:
            m = re.search(r"/P\s+(\d)", ref)
            certified = int(m.group(1)) if m else 2
        return {"name": name, "date": _pdf_date(get(vx, "M")),
                "reason": get(vx, "Reason"), "location": get(vx, "Location"),
                "contact": get(vx, "ContactInfo"),
                "kind": SIG_KINDS.get(get(vx, "SubFilter"), get(vx, "SubFilter").lstrip("/")),
                "page": pno, "rect": rect, "field": field,
                "covers_all": bool(end and size and end >= size),
                "changed_after": bool(end and size and size > end),
                "certified": certified}

    sigs, seen = [], set()
    for page in doc:
        for w in page.widgets(types=[fitz.PDF_WIDGET_TYPE_SIGNATURE]):
            try:
                k = doc.xref_get_key(w.xref, "V")
            except Exception:
                continue
            if k[0] != "xref":                # an empty field, not signed
                continue
            vx = int(k[1].split()[0])
            if vx not in seen:
                seen.add(vx)
                r = fitz.Rect(w.rect)
                sigs.append(info(vx, page.number, r if not r.is_empty else None, w.field_name))
    for x in range(1, doc.xref_length()):   # signatures whose field is on no page
        if x in seen:
            continue
        try:
            t = doc.xref_get_key(x, "Type")
        except Exception:
            continue
        if t in (("name", "/Sig"), ("name", "/DocTimeStamp")) and get(x, "ByteRange"):
            seen.add(x)
            sigs.append(info(x, None, None, ""))
    return sigs


MOD_LEVELS = {"NONE": "nothing changed since signing",
              "LTA_UPDATES": "only validation data added since signing",
              "FORM_FILLING": "only form filling or signatures added since signing",
              "ANNOTATIONS": "only annotations added since signing",
              "OTHER": "changed after signing (beyond annotations)"}


def verify_signatures(path):
    """Check every signature of the PDF file with pyHanko: is the signed content
    intact, does the signature match its certificate, what changed afterwards.
    Whether the signer's certificate is trusted is NOT checked.
    Returns a list of dicts (one per signature, in file order), or None if
    pyHanko is not installed."""
    try:
        import logging
        from pyhanko.pdf_utils.reader import PdfFileReader
        from pyhanko.sign.validation import validate_pdf_signature, validate_pdf_timestamp
        from pyhanko_certvalidator import ValidationContext
    except Exception:
        return None
    logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
    logging.getLogger("pyhanko_certvalidator").setLevel(logging.CRITICAL)
    out = []
    with open(path, "rb") as f:
        reader = PdfFileReader(f, strict=False)
        vc = ValidationContext(allow_fetching=False)        # no trust check, offline
        for es in reader.embedded_signatures:
            res = {"field": es.field_name or "", "error": None}
            try:
                if getattr(es, "sig_object_type", None) == "/DocTimeStamp":
                    st = validate_pdf_timestamp(es, validation_context=vc)
                else:
                    st = validate_pdf_signature(es, vc)
                mod = getattr(st, "modification_level", None)
                cert = getattr(st, "signing_cert", None)
                res.update(intact=bool(st.intact), valid=bool(st.valid),
                           coverage=getattr(getattr(st, "coverage", None), "name", ""),
                           mod=getattr(mod, "name", None),
                           docmdp_ok=getattr(st, "docmdp_ok", None),
                           signer=_cert_name(cert))
            except Exception as ex:
                res["error"] = str(ex).split("\n")[0][:200]
            out.append(res)
    return out


def _cert_name(cert):
    if cert is None:
        return ""
    try:
        n = cert.subject.native
        return n.get("common_name") or n.get("organization_name") or cert.subject.human_friendly
    except Exception:
        return ""


def verdict(v, certified=None):
    """(level, short text) for one verification result; level is 'ok',
    'warn' (signature valid, document changed afterwards) or 'bad'."""
    if v is None:
        return None, "not verified"
    if v.get("error"):
        return "bad", "could not be verified (%s)" % v["error"]
    if not v.get("intact"):
        return "bad", "BROKEN: the signed content has been altered"
    if not v.get("valid"):
        return "bad", "INVALID: the signature does not match its certificate"
    if v.get("docmdp_ok") is False and certified is not None:
        return "bad", "changed in a way the certification does not allow"
    mod = v.get("mod") or "NONE"
    if mod == "OTHER":
        return "warn", "signature valid, but the document was changed after signing"
    return "ok", "valid; " + MOD_LEVELS.get(mod, "")


def _pkg_version(name, module=None):
    """Version of an installed library, whatever the library exposes."""
    try:
        from importlib.metadata import version
        return version(name)
    except Exception:
        pass
    if module is None:
        try:
            module = __import__(name)
        except Exception:
            return "?"
    for attr in ("__version__", "VersionBind", "version"):
        v = getattr(module, attr, None)
        if isinstance(v, str):
            return v
    return "?"


def clean_copy(doc, path, kinds):
    """Write a copy of doc without the annotations whose type is in 'kinds'
    (Margo's comment arrows go with the comments). Returns how many were removed."""
    copy = fitz.open("pdf", doc.tobytes())
    removed = 0
    leaders = "FreeText" in kinds
    for page in copy:
        doomed = []
        for a in page.annots():
            t = a.type[1]
            d = margo_data(copy, a.xref) or {}
            if t in kinds and not (t == "PolyLine" and d.get("kind") == "leader" and not leaders):
                doomed.append(a.xref)
            elif t == "PolyLine" and d.get("kind") == "leader" and leaders:
                doomed.append(a.xref)
        for x in doomed:
            a = find_annot(page, x)
            if a is not None:
                page.delete_annot(a)
                removed += 1
    copy.save(path, garbage=3, deflate=True)
    copy.close()
    return removed


def find_annot(page, xref):
    for a in page.annots():
        if a.xref == xref:
            return a
    return None


def snapshot(doc, annot):
    """Everything needed to re-create an annotation made by Margo (None if
    it is somebody else's annotation)."""
    t = annot.type[1]
    stroke = (annot.colors or {}).get("stroke") or INK_COLOR
    width = (annot.border or {}).get("width", INK_WIDTH)
    if width is None or width < 0:
        width = INK_WIDTH
    if t == "FreeText":
        d = margo_data(doc, annot.xref)
        return {"kind": "comment", "data": d, "xref": annot.xref} if d else None
    if t in MARKUP_TYPES:
        v = annot.vertices or []
        rects = [list(fitz.Quad(*v[i:i + 4]).rect) for i in range(0, len(v) - 3, 4)]
        return {"kind": "highlight", "style": MARKUP_TYPES[t], "rects": rects,
                "color": stroke, "xref": annot.xref}
    if t == "Ink":
        return {"kind": "ink", "strokes": annot.vertices, "color": stroke,
                "width": width, "xref": annot.xref}
    if t == "Line":
        v = annot.vertices
        return {"kind": "line", "pts": [v[0], v[1]], "color": stroke,
                "width": width, "xref": annot.xref}
    return None


class _Lay:
    def __init__(self, fs, lines, marks):
        self.fs, self.lines, self.marks = fs, lines, marks


def recreate(page, snap):
    k = snap["kind"]
    if k == "comment":
        d = snap["data"]
        rect = fitz.Rect(d["rect"])
        if "lines" in d:
            lay = _Lay(d["fs"], [tuple(l) for l in d["lines"]], [tuple(m) for m in d["marks"]])
        else:
            lay = (layout_for(page, rect, d["text"], d.get("fs", COMMENT_MAX_FS))
                   or _Lay(COMMENT_MIN_FS, [], []))
        return write_comment(page, rect, d["text"], lay, d.get("color", COMMENT_COLOR),
                             anchor=d.get("anchor"), leader=d.get("leader"))
    if k == "highlight":
        return write_highlight(page, snap["rects"], snap["color"], snap.get("style", "highlight"),
                               raw=True)
    if k == "ink":
        return write_ink(page, snap["strokes"], snap["color"], snap["width"])
    if k == "line":
        return write_line(page, snap["pts"][0], snap["pts"][1], snap["color"], snap["width"])
    return None


def _seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L))
    return ((p[0] - ax - t * dx) ** 2 + (p[1] - ay - t * dy) ** 2) ** 0.5


def _seg_seg_dist(a, b, c, d):
    """Distance between segments a-b and c-d."""
    def cross(o, p, q):
        return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])
    d1, d2, d3, d4 = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return 0.0
    return min(_seg_dist(a, c, d), _seg_dist(b, c, d), _seg_dist(c, a, b), _seg_dist(d, a, b))


def drawings_on(page):
    """[(xref, strokes)] of the drawings on a page (ink and straight lines; not
    the arrows of comments)."""
    out = []
    for a in page.annots():
        t = a.type[1]
        if t not in ("Ink", "Line"):
            continue
        v = a.vertices or []
        strokes = v if (v and isinstance(v[0], (list, tuple)) and v[0]
                        and isinstance(v[0][0], (list, tuple))) else [v]
        out.append((a.xref, [[(float(x), float(y)) for x, y in st] for st in strokes if st]))
    return out


def annot_at(page, x, y):
    """xref of the topmost annotation under (x, y), or None."""
    hit = None
    for a in page.annots():
        t = a.type[1]
        if t in MARKUP_TYPES:
            v = a.vertices or []
            if any(fitz.Quad(*v[i:i + 4]).rect.contains(fitz.Point(x, y))
                   for i in range(0, len(v) - 3, 4)):
                hit = a.xref
        elif t in ("Ink", "Line", "PolyLine"):
            if t == "PolyLine" and (margo_data(page.parent, a.xref) or {}).get("kind") == "leader":
                continue                    # leader lines belong to their comment
            v = a.vertices or []
            strokes = v if (v and isinstance(v[0], list)) else [v]
            for st in strokes:
                if any(_seg_dist((x, y), st[i], st[i + 1]) < 4 for i in range(len(st) - 1)):
                    hit = a.xref
        elif t == "FreeText" and (margo_data(page.parent, a.xref) or {}).get("lines"):
            if comment_box(margo_data(page.parent, a.xref)).contains(fitz.Point(x, y)):
                hit = a.xref
        elif a.rect.contains(fitz.Point(x, y)):
            hit = a.xref
    return hit


def comment_box(d):
    """Visible area of a Margo comment, from its stored data."""
    lay = _Lay(d["fs"], [tuple(l) for l in d["lines"]], [tuple(m) for m in d.get("marks", [])])
    r = text_box(lay, fitz.Rect(d["rect"])) or fitz.Rect(d["rect"])
    return fitz.Rect(r.x0 - 2, r.y0 - 2, r.x1 + 2, r.y1 + 2)


# ======================================================== characters, for highlighting
class PageText:
    """Characters of a page in reading order, with their (block, line)."""

    def __init__(self, page):
        boxes, keys, chars = [], [], []
        for b in page.get_text("rawdict")["blocks"]:
            if b.get("type", 0) != 0:
                continue
            for li, line in enumerate(b["lines"]):
                for span in line["spans"]:
                    for ch in span["chars"]:
                        boxes.append(ch["bbox"])
                        keys.append((b["number"], li))
                        chars.append(ch["c"])
        self.arr = np.array(boxes, dtype=float).reshape(-1, 4)
        self.keys = keys
        self.chars = chars

    def search(self, query, case=False, word=False):
        """Character ranges (i, j) matching query; lines are joined with a
        space and words hyphenated across lines are put back together."""
        if not hasattr(self, "_flat"):
            buf, idx = [], []
            for n, ch in enumerate(self.chars):
                if n and self.keys[n] != self.keys[n - 1]:
                    if buf and buf[-1] == "-" and ch.islower():
                        buf.pop()
                        idx.pop()
                    elif buf and not buf[-1].isspace():
                        buf.append(" ")
                        idx.append(-1)
                if ch.isspace():
                    if buf and buf[-1].isspace():
                        continue
                    ch = " "
                buf.append(ch)
                idx.append(n)
            self._flat, self._idx = "".join(buf), idx
        q = re.escape(" ".join(query.split())).replace("\\ ", "\\s+")
        if word:
            q = r"(?<!\w)" + q + r"(?!\w)"
        out = []
        for m in re.finditer(q, self._flat, 0 if case else re.IGNORECASE):
            ids = [self._idx[k] for k in range(m.start(), m.end()) if self._idx[k] >= 0]
            if ids:
                out.append((ids[0], ids[-1]))
        return out

    def rect_select(self, rect):
        """Characters whose center lies inside rect, arranged in rows: returns
        (text, row_rects). Cells far apart in a row are separated by a tab, so
        a table pasted into a spreadsheet keeps its columns."""
        if not len(self.keys):
            return "", []
        a = self.arr
        cx, cy = (a[:, 0] + a[:, 2]) / 2, (a[:, 1] + a[:, 3]) / 2
        idx = np.flatnonzero((cx >= rect.x0) & (cx <= rect.x1) & (cy >= rect.y0) & (cy <= rect.y1))
        if not len(idx):
            return "", []
        idx = idx[np.argsort(cy[idx], kind="stable")]
        rows, cur, cur_y = [], [], None
        for n in idx:
            h = max(1.0, a[n, 3] - a[n, 1])
            if cur and abs(cy[n] - cur_y) > 0.5 * h:
                rows.append(cur)
                cur = []
            if not cur:
                cur_y = cy[n]
            cur.append(n)
        rows.append(cur)
        lines, rects = [], []
        for row in rows:
            row = sorted(row, key=lambda n: a[n, 0])
            out, prev = [], None
            seg = None
            for n in row:
                ch = self.chars[n]
                h = max(1.0, a[n, 3] - a[n, 1])
                if prev is not None:
                    gap = a[n, 0] - a[prev, 2]
                    if gap > max(2.0, 0.9 * h):                 # a different cell
                        out.append("\t")
                        rects.append(seg)
                        seg = None
                    elif gap > 0.12 * h and out and not out[-1].isspace() and not ch.isspace():
                        out.append(" ")
                if ch.isspace() and (not out or out[-1].isspace()):
                    prev = n
                    continue
                out.append(ch)
                r = fitz.Rect(*a[n].tolist())
                seg = r if seg is None else seg | r
                prev = n
            if seg is not None:
                rects.append(seg)
            line = re.sub(r"[ ]*\t[ \t]*", "\t", "".join(out)).strip()
            if line:
                lines.append(line)
        return "\n".join(lines), [r for r in rects if r is not None and r.width > 0]

    def text(self, i, j):
        """The text of characters i..j, joining lines (and undoing hyphenation)."""
        if i > j:
            i, j = j, i
        out = []
        for n in range(i, j + 1):
            if n > i and self.keys[n] != self.keys[n - 1]:
                if self.keys[n][0] != self.keys[n - 1][0]:
                    out.append("\n")
                elif out and out[-1] == "-" and self.chars[n].islower():
                    out.pop()
                elif out and not out[-1].isspace():
                    out.append(" ")
            out.append(self.chars[n])
        return "".join(out).strip()

    def nearest(self, x, y):
        if not len(self.keys):
            return None
        a = self.arr
        dx = np.maximum(np.maximum(a[:, 0] - x, 0), x - a[:, 2])
        dy = np.maximum(np.maximum(a[:, 1] - y, 0), y - a[:, 3])
        return int(np.argmin(dx * dx + 4 * dy * dy))

    def line_rects(self, i, j):
        if i > j:
            i, j = j, i
        groups = OrderedDict()
        for n in range(i, j + 1):
            r = fitz.Rect(*self.arr[n].tolist())
            k = self.keys[n]
            groups[k] = groups[k] | r if k in groups else r
        return [r for r in groups.values() if r.width > 0]


# ======================================================== GUI
_PREVIEW_FAMILY = None


def preview_family():
    """Register PyMuPDF's Helvetica with Qt, so the preview has the exact
    widths of the text that will be written into the PDF."""
    global _PREVIEW_FAMILY
    if _PREVIEW_FAMILY is None:
        fid = QFontDatabase.addApplicationFontFromData(QByteArray(bytes(HELV.buffer)))
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _PREVIEW_FAMILY = fams[0] if fams else "Helvetica"
    return _PREVIEW_FAMILY


class CommentSession:
    def __init__(self, pno, rect, space, text="", orig=None, anchor=None, color=COMMENT_COLOR):
        self.pno, self.rect, self.space = pno, rect, space
        self.color = tuple(color)
        self.orig = orig                 # snapshot of the comment being edited
        self.anchor_pt = anchor          # point in the text the comment refers to
        lay = space.fit(text)
        if lay is None:                  # should not happen; keep what fits
            text, lay = "", space.fit("")
        self.text, self.layout = text, lay
        self.cur = len(text)             # cursor position in text
        self.anchor = None               # other end of the selection
        self.carets = lay.carets(text) if lay else [(rect.x0, rect.y0)]

    def sel(self):
        if self.anchor is None or self.anchor == self.cur:
            return None
        return (min(self.anchor, self.cur), max(self.anchor, self.cur))


def _dist(a, b):
    return ((a.x() - b.x()) ** 2 + (a.y() - b.y()) ** 2) ** 0.5


class PageWidget(QWidget):
    def __init__(self, viewer, pno):
        super().__init__()
        self.viewer, self.pno = viewer, pno
        self.setFocusPolicy(Qt.ClickFocus)
        self.setMouseTracking(True)       # for link hovering
        self.setAttribute(Qt.WA_InputMethodEnabled, True)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.drawImage(QPointF(0, 0), self.viewer.page_image(self.pno))
        self.viewer.paint_overlay(p, self.pno)
        p.end()

    def event(self, e):
        # while typing a comment, plain keys must not trigger tool shortcuts
        if (e.type() == QEvent.ShortcutOverride and self.viewer.session is not None
                and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier))):
            e.accept()
            return True
        return super().event(e)

    def keyPressEvent(self, e):
        if not self.viewer.key_press(e):
            super().keyPressEvent(e)

    def inputMethodEvent(self, e):
        """Letters composed by the keyboard system (e.g. è typed with a dead key
        on macOS) arrive here instead of as key presses."""
        v = self.viewer
        t = e.commitString()
        if v.session is not None and t:
            if all(encodable(c) for c in t):
                v.insert(t)
            else:
                QApplication.beep()
                v.status("That character is not supported yet.")
        e.accept()

    def inputMethodQuery(self, query):
        v = self.viewer
        s = v.session
        if query == Qt.ImEnabled:
            return s is not None
        if query == Qt.ImCursorRectangle and s is not None and s.carets:
            cx, cb = s.carets[min(s.cur, len(s.carets) - 1)]
            z, fs = v.zoom, (s.layout.fs if s.layout else 9)
            return QRectF(cx * z, (cb - fs) * z, 1, fs * 1.2 * z).toRect()
        return super().inputMethodQuery(query)

    def mousePressEvent(self, e):
        self.viewer.mouse_press(self.pno, e)

    def mouseMoveEvent(self, e):
        self.viewer.mouse_move(self.pno, e)

    def mouseReleaseEvent(self, e):
        self.viewer.mouse_release(self.pno, e)

    def mouseDoubleClickEvent(self, e):
        self.viewer.double_click(self.pno, e)


class Viewer(QScrollArea):
    HINTS = {
        "view": "Drag to move, click a link to follow it (Alt+Left = back). Click an "
                "annotation to select it (Del deletes); double-click a comment to edit it.",
        "comment": "Drag a rectangle and type. Click on a word first to add an arrow to it. "
                   "Click a comment to select it (drag = move, Del = delete, "
                   "double-click = edit).",
        "highlight": "Drag over the text to mark it. H highlight, U underline, X strike out, "
                     "W wavy, E clear marks; keys 1-6 change the color.",
        "select": "Drag over the text to select it; Ctrl+C copies (middle-click pastes too). "
                  "Right-click the selection to copy or highlight it.",
        "draw": "Draw freely; hold the mouse still for half a second to make a straight line. "
                "E: eraser.",
    }
    CURSORS = {"view": Qt.OpenHandCursor, "comment": Qt.CrossCursor,
               "highlight": Qt.IBeamCursor, "draw": Qt.CrossCursor,
               "select": Qt.IBeamCursor}

    def __init__(self, win):
        super().__init__()
        self.win = win
        # The pages are placed by hand (see relayout): Qt's layouts cannot handle
        # more than about 524,000 pixels, i.e. long documents.
        self.container = QWidget()
        self.setWidget(self.container)
        self.setWidgetResizable(False)
        self.setBackgroundRole(QPalette.Dark)

        self.doc = None
        self.path = None
        self.zoom = 1.5
        self.pages = []
        self.rows = []
        self.facing = False
        self.cache = OrderedDict()
        self.set_dark(win.dark)
        self.texts = {}
        self.links = {}
        self.tool = "view"
        self.mark_style = "highlight"
        self.draw_mode = "pen"          # "pen" or "erase"
        self.colors = {"comment": 0, "highlight": 0, "underline": 5, "strikeout": 5, "squiggly": 5, "clear": 0,
                       "draw": 5}
        self.session = None
        self.drag = None
        self.undo = []
        self.saved_len = 0
        self.stamp = None
        self.pending = None
        self.asking = False
        self.back, self.fwd = [], []
        self.hover_link = False
        self._slider_from = None
        self.presentation = None
        self.signatures = []             # what the PDF's digital signatures state
        self.sig_warned = False
        self.find_hits = []              # [(pno, Rect)] matches of the text search
        self.find_cur = -1
        self.find_query = ""
        self.text_sel = None             # {"parts": [(pno, rects)], "text": str} selected text
        self.sel_rect_mode = False       # Select tool: rectangle instead of text flow
        self.sel_annot = None            # (pno, xref, rect) selected annotation
        self.pending_anchor = None       # (pno, QPointF, current mouse QPointF)

        self.hold_timer = QTimer(self)
        self.hold_timer.setSingleShot(True)
        self.hold_timer.timeout.connect(self.on_hold)
        self.sel_timer = QTimer(self)            # scrolls while selecting near an edge
        self.sel_timer.setInterval(16)
        self.sel_timer.timeout.connect(self.on_sel_scroll)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.check_file)
        self.poll.start(POLL_MS)
        vb = self.verticalScrollBar()
        vb.valueChanged.connect(lambda _: self.win.update_counter())
        vb.sliderPressed.connect(self._slider_pressed)
        vb.sliderReleased.connect(self._slider_released)

    # ---------------------------------------------------- state
    @property
    def dirty(self):
        return len(self.undo) != self.saved_len

    def same_as_file(self):
        """Whether the annotations are back to what the file holds (e.g. comments added
        and then deleted): only the pages changed since saving are compared."""
        if not self.path or not os.path.exists(self.path):
            return False
        pages = (range(self.doc.page_count) if self.saved_len < 0
                 else {e["pno"] for e in self.undo[self.saved_len:]})
        try:
            with fitz.open(self.path) as disk:
                if disk.page_count != self.doc.page_count:
                    return False
                return all(annots_signature(self.doc[p]) == annots_signature(disk[p])
                           for p in pages)
        except Exception:
            return False

    def status(self, msg):
        self.win.statusBar().showMessage(msg)

    def changed(self):
        self.win.update_title()
        self.win.refresh_comments()

    def all_comments(self):
        """[(pno, xref, text, rect, editable)] for every comment-like annotation."""
        out = []
        if not self.doc:
            return out
        for pno in range(self.doc.page_count):
            page = self.doc[pno]
            for a in page.annots():
                d = margo_data(self.doc, a.xref)
                if d and "text" in d:
                    out.append((pno, a.xref, d["text"], comment_box(d) if d.get("lines")
                                else fitz.Rect(d["rect"]), True))
                elif a.type[1] in ("Text", "FreeText") or (a.info.get("content") or "").strip():
                    if d and d.get("kind") == "leader":
                        continue
                    txt = (a.info.get("content") or "").strip()
                    if txt:
                        out.append((pno, a.xref, txt, fitz.Rect(a.rect), False))
            del page
        out.sort(key=lambda c: (c[0], round(c[3].y0), c[3].x0))   # reading order
        return out

    def show_comment(self, pno, xref, rect):
        """Scroll to a comment and select it."""
        self.commit_comment()
        self.go_to(pno, max(0.0, rect.y0 - 40))
        w = self.pages[pno]
        left = w.mapTo(self.container, QPoint(0, 0)).x()
        cx = left + (rect.x0 + rect.x1) / 2 * self.zoom
        hb = self.horizontalScrollBar()
        if not (hb.value() + 20 <= cx <= hb.value() + self.viewport().width() - 20):
            hb.setValue(int(cx - self.viewport().width() / 2))
        if margo_data(self.doc, xref):
            self.select_annot(pno, xref)

    # ---------------------------------------------------- loading
    def load(self, path, keep_pos=False):
        doc = fitz.open(path)
        if doc.page_count == 0:
            doc.close()
            raise RuntimeError("the file has no pages")
        new_file = os.path.abspath(path) != self.path
        pos = self.save_pos() if keep_pos else None
        if self.doc is not None:
            self.doc.close()
        self.doc, self.path = doc, os.path.abspath(path)
        try:
            self.signatures = read_signatures(doc, self.path)
        except Exception:
            self.signatures = []
        self.sig_warned = False
        self.verify = None                  # results of verify_signatures (or None)
        if self.signatures:
            self.start_verification()
        self.stamp, self.pending = self.file_stamp(), None
        self.session = self.drag = None
        self.text_sel = self.pending_anchor = self.sel_annot = None
        self.find_hits, self.find_cur, self.find_query = [], -1, ""
        self.undo, self.saved_len = [], 0
        self.texts.clear()
        self.links.clear()
        self.cache.clear()
        if new_file:
            self.back, self.fwd = [], []
        for w in self.pages:
            w.setParent(None)
            w.deleteLater()
        self.pages = []
        for pno in range(doc.page_count):
            w = PageWidget(self, pno)
            w.setCursor(self.CURSORS[self.tool])
            self.pages.append(w)
        self.build_rows()
        self.apply_sizes()
        if keep_pos:
            self.restore_pos(pos)
            self.status("Reloaded (file changed on disk).")
        else:
            QTimer.singleShot(0, self.fit_width)
            self.status(self.HINTS[self.tool])
        self.changed()
        QTimer.singleShot(50, self.win.update_counter)

    def file_stamp(self):
        try:
            st = os.stat(self.path)
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return None

    def check_file(self):
        if not self.path or self.asking:
            return
        st = self.file_stamp()
        if st is None or st == self.stamp:
            self.pending = None
            return
        if st != self.pending:          # wait until the file stops changing
            self.pending = st
            return
        if self.dirty or (self.session and self.session.text):
            self.asking = True
            ans = QMessageBox.question(
                self.win, "File changed",
                "The PDF changed on disk. Reload it and discard your unsaved annotations?")
            self.asking = False
            if ans != QMessageBox.Yes:
                self.stamp, self.pending = st, None
                return
        try:
            self.load(self.path, keep_pos=True)
        except Exception:
            pass                        # probably still being written: retry later

    # ---------------------------------------------------- geometry
    MARGIN = 10                         # around the pages (pixels)
    SPACING = 10                        # between pages

    def build_rows(self):
        """Put the pages in rows: one per row, or two side by side (facing)."""
        step = 2 if self.facing else 1
        self.rows = [self.pages[i:i + step] for i in range(0, len(self.pages), step)]
        for w in self.pages:
            if w.parent() is not self.container:
                w.setParent(self.container)
            w.show()
        self.relayout()

    def relayout(self):
        """Place the pages: rows centered horizontally, one below the other."""
        if not self.rows:
            self.container.setFixedSize(self.viewport().size())
            return
        m, sp = self.MARGIN, self.SPACING
        widths = [sum(w.width() for w in row) + sp * (len(row) - 1) for row in self.rows]
        cw = max(self.viewport().width(), max(widths) + 2 * m)
        y = m
        for row, rw in zip(self.rows, widths):
            x = max(m, (cw - rw) // 2)
            for w in row:
                w.move(x, y)
                x += w.width() + sp
            y += max(w.height() for w in row) + sp
        self.container.setFixedSize(cw, max(self.viewport().height(), y - sp + m))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.relayout()

    def set_facing(self, on):
        if on == self.facing:
            return
        pos = self.save_pos()
        self.facing = on
        if self.doc:
            self.build_rows()
            self.fit_width()
            self.restore_pos(pos)

    def page_top(self, w):
        return w.mapTo(self.container, QPoint(0, 0)).y()

    def current_page(self):
        """Page at the middle of the window."""
        if not self.pages:
            return 0
        y = self.verticalScrollBar().value() + self.viewport().height() / 2
        best, best_top = 0, None
        for w in self.pages:                 # in facing mode: the left page of the row
            top = self.page_top(w)
            if top <= y and (best_top is None or top > best_top):
                best, best_top = w.pno, top
        return best

    def apply_sizes(self):
        for w in self.pages:
            r = self.doc[w.pno].rect
            w.setFixedSize(int(r.width * self.zoom + 0.5), int(r.height * self.zoom + 0.5))
        self.cache.clear()
        self.relayout()

    def save_pos(self):
        if not self.pages:
            return None
        y = self.verticalScrollBar().value()
        for w in self.pages:
            top = self.page_top(w)
            if top + w.height() > y:
                return (w.pno, (y - top) / max(1, w.height()))
        return (len(self.pages) - 1, 0.0)

    def restore_pos(self, pos):
        if not pos or not self.pages:
            return

        def go():
            pno, f = pos[0], pos[1]
            w = self.pages[min(pno, len(self.pages) - 1)]
            self.verticalScrollBar().setValue(int(self.page_top(w) + f * w.height()))
            if len(pos) > 2:
                self.horizontalScrollBar().setValue(pos[2])
        go()
        QTimer.singleShot(0, go)

    def set_zoom(self, z, anchor=None):
        """Change the zoom keeping the same spot of the page under 'anchor'
        (a point of the window; default: its center)."""
        if not self.doc:
            return
        z = max(0.25, min(8.0, z))
        if not getattr(self, "_fitting", False):
            self.fit_mode = None                 # zoomed by hand: the Fit cycle restarts
        vp = self.viewport()
        ax = anchor.x() if anchor is not None else vp.width() / 2
        ay = anchor.y() if anchor is not None else vp.height() / 2
        vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
        # which page, and which point of it (in page units), is under the anchor
        cy, cx = vb.value() + ay, hb.value() + ax
        target = None
        for w in self.pages:
            pos = w.mapTo(self.container, QPoint(0, 0))
            if pos.y() <= cy:
                target = (w.pno, (cx - pos.x()) / self.zoom, (cy - pos.y()) / self.zoom)
        self.zoom = z
        self.apply_sizes()
        if target is None:
            self.win.update_zoom()
            return
        pno, px, py = target

        def place():
            w = self.pages[pno]
            pos = w.mapTo(self.container, QPoint(0, 0))
            vb.setValue(int(round(pos.y() + py * self.zoom - ay)))
            hb.setValue(int(round(pos.x() + px * self.zoom - ax)))
        place()
        QTimer.singleShot(0, place)          # once more after any late layout pass
        self.win.update_zoom()

    def actual_size(self):
        """Zoom at which the page appears at its real (printed) size."""
        return self.logicalDpiY() / 72.0

    def percent(self):
        return 100.0 * self.zoom / self.actual_size()

    def set_percent(self, pc):
        self.set_zoom(pc / 100.0 * self.actual_size())

    def zoom_step(self, direction):
        """Smooth steps of 10%, landing on round values (90, 100, 110, ...)."""
        pc = self.percent()
        step = 10 if pc < 200 else 25
        if direction > 0:
            new = (math.floor(pc / step + 1e-6) + 1) * step
        else:
            new = (math.ceil(pc / step - 1e-6) - 1) * step
        self.set_percent(max(10, new))

    FIT_NEXT = {"width": "content", "content": "page", "page": "width"}
    FIT_NAMES = {"width": "Fit width", "content": "Fit width without white margins",
                 "page": "Fit page"}

    def fit_cycle(self):
        """The Fit button: width -> width without white margins -> whole page -> ..."""
        mode = self.FIT_NEXT.get(getattr(self, "fit_mode", None), "width")
        self.fit(mode)
        self.status("%s · Fit again: %s" % (self.FIT_NAMES[mode],
                                            self.FIT_NAMES[self.FIT_NEXT[mode]].lower()))

    def fit(self, mode):
        if not self.doc:
            return
        self._fitting = True
        try:
            {"width": self.fit_width, "content": self.fit_content,
             "page": self.fit_page}[mode]()
        finally:
            self._fitting = False
        self.fit_mode = mode
        self.win.update_zoom()

    def avail_width(self):
        avail = self.viewport().width() - 2 * self.MARGIN - 4
        if not self.verticalScrollBar().isVisible():
            avail -= self.verticalScrollBar().sizeHint().width()
        return avail

    def fit_page(self):
        """The whole current page (or row of facing pages) in the window."""
        pno = self.current_page()
        r = self.doc[pno].rect
        row = next((rw for rw in self.rows if any(w.pno == pno for w in rw)), None)
        wpt = sum(self.doc[w.pno].rect.width for w in row) if self.facing and row else r.width
        h = self.viewport().height() - 2 * self.MARGIN
        z = min((self.avail_width() - (12 if wpt > r.width else 0)) / wpt, h / r.height)
        self.set_zoom(z)
        self.go_to(pno)
        self.horizontalScrollBar().setValue(0)

    def content_x(self, pno):
        """Left and right edge (pt) of what is printed or annotated on a page."""
        page = self.doc[pno]
        s = 0.5
        mask, ox, _ = occupancy(page, s, threshold=235)
        cols = np.nonzero(mask[3:-3].any(axis=0))[0] if mask.shape[0] > 6 else []
        if len(cols) == 0:
            return None
        return ((cols[0] + ox) / s - 4, (cols[-1] + 1 + ox) / s + 4)

    def fit_content(self):
        """Fit width without the white side margins, comments and drawings
        included. The current page and its neighbours of the same size are
        measured together, so that odd and even pages give the same zoom."""
        pno = self.current_page()
        size = self.doc[pno].rect
        row = next((r for r in self.rows if any(w.pno == pno for w in r)), None)
        if self.facing and row and len(row) == 2:
            left, right = row[0].pno, row[1].pno
            lx = self.content_x(left)
            rx = self.content_x(right) if right is not None else None
            if not lx or not rx:
                return self.fit_width()
            span = (size.width - lx[0]) + rx[1]
            z = (self.avail_width() - 12) / span
            x0, ref = lx[0], left
        else:
            xs = [self.content_x(i) for i in (pno - 1, pno, pno + 1)
                  if 0 <= i < self.doc.page_count
                  and abs(self.doc[i].rect.width - size.width) < 1]
            xs = [x for x in xs if x]
            if not xs:
                return self.fit_width()
            x0 = max(0.0, min(x[0] for x in xs))
            x1 = min(size.width, max(x[1] for x in xs))
            z = self.avail_width() / max(20.0, x1 - x0)
            ref = pno
        self.set_zoom(z)

        def align():
            w = self.pages[ref]
            pos = w.mapTo(self.container, QPoint(0, 0))
            self.horizontalScrollBar().setValue(int(pos.x() + x0 * self.zoom - 2))
        align()
        QTimer.singleShot(0, align)          # after set_zoom's own late placement
        QTimer.singleShot(30, align)

    def fit_width(self):
        if not self.doc:
            return
        maxw = max(self.doc[i].rect.width for i in range(self.doc.page_count))
        avail = self.viewport().width() - 2 * self.MARGIN - 4
        if not self.verticalScrollBar().isVisible():
            avail -= self.verticalScrollBar().sizeHint().width()
        if self.facing and self.doc.page_count > 1:
            self.set_zoom((avail - 12) / (2 * maxw))
        else:
            self.set_zoom(avail / maxw)

    def keyPressEvent(self, e):
        k = e.key()
        shift = bool(e.modifiers() & Qt.ShiftModifier)
        if k == Qt.Key_PageDown or (k == Qt.Key_Space and not shift):
            self.page_step(1)
        elif k == Qt.Key_PageUp or (k == Qt.Key_Space and shift):
            self.page_step(-1)
        else:
            super().keyPressEvent(e)

    def page_step(self, direction):
        """Page Down / Page Up, aligned to the pages: a page (or row of facing
        pages) taller than the window is shown in steps that end with its
        bottom edge at the bottom of the window; the next step starts at the
        top of the following page. Two half pages are never shown together."""
        if not self.rows:
            return
        vb = self.verticalScrollBar()
        y, H = vb.value(), self.viewport().height()
        ov = 30                                            # overlap between steps
        rows = []
        for row in self.rows:
            top = self.page_top(row[0])
            rows.append((top, top + max(w.height() for w in row)))
        # the row at the top of the window
        i = 0
        for k, (top, _) in enumerate(rows):
            if top <= y + 2:
                i = k
        top, bottom = rows[i]
        if direction > 0:
            if y < top - 2:                                # in the gap above a page
                target = top
            elif bottom - (y + H) > 2:                     # the page continues below
                rest = bottom - (y + H)
                target = bottom - H if rest <= H - ov else y + H - ov
            else:                                          # page end visible: next page
                target = rows[i + 1][0] if i + 1 < len(rows) else bottom - H + self.MARGIN
        else:
            if y > top + 2:                                # inside the page: go up in it
                target = top if y - top <= H - ov else y - H + ov
            elif i > 0:                                    # at a page top: previous page
                ptop, pbottom = rows[i - 1]
                target = ptop if pbottom - ptop <= H else pbottom - H
            else:
                target = 0
        vb.setValue(int(max(0, target)))

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.set_zoom(self.zoom * 1.1 ** (e.angleDelta().y() / 120),
                          anchor=e.position())        # keep the spot under the mouse
            e.accept()
        else:
            super().wheelEvent(e)

    # ---------------------------------------------------- history and links
    def cur_pos(self):
        p = self.save_pos()
        return None if p is None else (p[0], p[1], self.horizontalScrollBar().value())

    def push_history(self, pos=None):
        pos = pos or self.cur_pos()
        if pos is None:
            return
        if not self.back or self.back[-1] != pos:
            self.back.append(pos)
            del self.back[:-100]
        self.fwd.clear()
        self.win.update_nav()

    def go_back(self):
        if not self.back:
            self.status("No earlier position.")
            return
        self.fwd.append(self.cur_pos())
        self.restore_pos(self.back.pop())
        self.win.update_nav()

    def go_forward(self):
        if not self.fwd:
            self.status("No later position.")
            return
        self.back.append(self.cur_pos())
        self.restore_pos(self.fwd.pop())
        self.win.update_nav()

    def go_to(self, pno, y=None):
        """Jump to page pno (0-based), y in page coordinates."""
        if not self.doc or not (0 <= pno < len(self.pages)):
            return
        self.push_history()
        w = self.pages[pno]
        top = self.page_top(w) + (y * self.zoom - 30 if y is not None else -5)
        self.verticalScrollBar().setValue(int(max(0, top)))

    def _slider_pressed(self):
        self._slider_from = (self.cur_pos(), self.verticalScrollBar().value())

    def _slider_released(self):
        if self._slider_from and abs(self.verticalScrollBar().value()
                                     - self._slider_from[1]) > self.viewport().height():
            self.push_history(self._slider_from[0])
        self._slider_from = None

    def page_links(self, pno):
        if pno not in self.links:
            self.links[pno] = self.doc[pno].get_links()
        return self.links[pno]

    def link_at(self, pno, pt):
        for l in self.page_links(pno):
            if l["from"].contains(fitz.Point(pt.x(), pt.y())):
                return l
        return None

    def link_text(self, l):
        if l.get("kind") == fitz.LINK_URI:
            return l.get("uri", "")
        if l.get("page", -1) is not None and l.get("page", -1) >= 0:
            return "Go to page %d" % (l["page"] + 1)
        if l.get("kind") == fitz.LINK_GOTOR:
            return "Link to file %s" % l.get("file", "")
        return str(l.get("name", "link"))

    def follow(self, l):
        k = l.get("kind")
        page = l.get("page", -1)
        if k == fitz.LINK_URI:
            QDesktopServices.openUrl(QUrl(l.get("uri", "")))
            self.status("Opening %s" % l.get("uri", ""))
        elif page is not None and page >= 0:
            to = l.get("to")
            y = None
            if to is not None and (to.x or to.y):
                y = to.y
                if k == fitz.LINK_NAMED:   # named destinations come in PDF coordinates
                    y = (fitz.Point(to) * ~self.doc[page].transformation_matrix).y
            self.go_to(page, y)
        elif k == fitz.LINK_NAMED:
            name = str(l.get("name", ""))
            cur = self.save_pos()[0]
            target = {"NextPage": cur + 1, "PrevPage": cur - 1, "FirstPage": 0,
                      "LastPage": len(self.pages) - 1}.get(name)
            if target is not None:
                self.go_to(max(0, min(len(self.pages) - 1, target)))
            elif name in ("GoBack", "Back"):
                self.go_back()
            elif name in ("GoForward", "Forward"):
                self.go_forward()
        elif k == fitz.LINK_GOTOR:
            self.status("Links to other files are not supported yet: %s" % l.get("file", ""))

    def present(self):
        if not self.doc:
            return
        self.commit_comment()
        self.presentation = Presentation(self, self.current_page())

    # ---------------------------------------------------- text search
    def find(self, query, direction=1, case=False, word=False):
        """Go to the next (direction 1) or previous (-1) match of query."""
        if not self.doc:
            return 0, 0
        query = query.strip()
        key = (query, case, word)
        if key != self.find_query:
            self.find_query = key
            self.find_hits = []
            if query:
                for pno in range(self.doc.page_count):
                    txt = self.page_text(pno)
                    for i, j in txt.search(query, case, word):
                        rects = txt.line_rects(i, j)
                        if rects:
                            self.find_hits.append((pno, rects))
            self.find_cur = -1
            for w in self.pages:
                w.update()
            if not self.find_hits:
                return 0, 0
            # start from the page in view
            here = self.current_page()
            idx = [i for i, (p_, _) in enumerate(self.find_hits) if p_ >= here]
            self.find_cur = (idx[0] if idx else 0) if direction > 0 else \
                ([i for i, (p_, _) in enumerate(self.find_hits) if p_ <= here] or
                 [len(self.find_hits) - 1])[-1]
        elif self.find_hits:
            self.find_cur = (self.find_cur + direction) % len(self.find_hits)
        if not self.find_hits:
            return 0, 0
        pno, rects = self.find_hits[self.find_cur]
        self.scroll_to_rect(pno, rects[0])
        for w in self.pages:
            w.update()
        return self.find_cur + 1, len(self.find_hits)

    def clear_find(self):
        self.find_hits, self.find_cur, self.find_query = [], -1, None
        for w in self.pages:
            w.update()

    def scroll_to_rect(self, pno, r):
        """Make a page rectangle visible (centered if it was out of view)."""
        w = self.pages[pno]
        pos = w.mapTo(self.container, QPoint(0, 0))
        cy = pos.y() + (r.y0 + r.y1) / 2 * self.zoom
        cx = pos.x() + (r.x0 + r.x1) / 2 * self.zoom
        vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
        H, W = self.viewport().height(), self.viewport().width()
        if not (vb.value() + 40 <= cy <= vb.value() + H - 40):
            vb.setValue(int(cy - H / 3))
        if not (hb.value() + 20 <= cx <= hb.value() + W - 20):
            hb.setValue(int(cx - W / 2))

    def go_to_page_dialog(self):
        if not self.doc:
            return
        cur = self.current_page() + 1
        n, ok = QInputDialog.getInt(self.win, "Go to page", "Page:", cur, 1, len(self.pages))
        if ok:
            self.go_to(n - 1)

    # ---------------------------------------------------- rendering
    def page_image(self, pno):
        if pno in self.cache:
            self.cache.move_to_end(pno)
            return self.cache[pno]
        dpr = self.devicePixelRatioF()
        m = fitz.Matrix(self.zoom * dpr, self.zoom * dpr)
        pix = self.doc[pno].get_pixmap(matrix=m, alpha=False)
        samples = dark_samples(pix) if self.win.dark else pix.samples
        img = QImage(samples, pix.width, pix.height, pix.stride,
                     QImage.Format_RGB888).copy()
        img.setDevicePixelRatio(dpr)
        self.cache[pno] = img
        while len(self.cache) > 12:
            self.cache.popitem(last=False)
        return img

    def set_dark(self, dark):
        """Dark mode (see dark_samples): only the screen changes, never the PDF."""
        pal = self.palette()
        pal.setColor(QPalette.Dark, QColor(0x30, 0x30, 0x30) if dark
                     else QApplication.palette().color(QPalette.Dark))
        self.setPalette(pal)
        self.cache.clear()
        for w in self.pages:
            w.update()

    def refresh(self, pno):
        self.cache.pop(pno, None)
        self.pages[pno].update()

    def paint_overlay(self, p, pno):
        z = self.zoom
        p.setRenderHint(QPainter.Antialiasing)
        d = self.drag
        if d and d.get("pno") == pno:
            if d["kind"] == "rect":
                p.setPen(QPen(QColor(90, 90, 90), 1, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(d["p0"] * z, d["p1"] * z).normalized())
            elif d["kind"] == "hl" and self.mark_style == "clear":
                p.setPen(QPen(QColor(90, 90, 90), 1, Qt.DashLine))
                p.setBrush(QColor(0, 0, 0, 110) if self.win.dark else QColor(255, 255, 255, 110))
                for r in d["rects"]:
                    p.drawRect(QRectF(r.x0 * z, r.y0 * z, r.width * z, r.height * z))
            elif d["kind"] == "hl" and self.mark_style != "highlight":
                c = QColor.fromRgbF(*HIGHLIGHT_COLORS[self.hl_color][1])
                p.setPen(QPen(c, max(1.0, 0.8 * z)))
                p.setBrush(Qt.NoBrush)
                for r in d["rects"]:
                    x0, x1 = r.x0 * z, r.x1 * z
                    if self.mark_style == "strikeout":
                        y = (r.y0 + r.height * 0.55) * z
                        p.drawLine(QPointF(x0, y), QPointF(x1, y))
                    elif self.mark_style == "underline":
                        y = (r.y1 - r.height * 0.12) * z
                        p.drawLine(QPointF(x0, y), QPointF(x1, y))
                    else:                                   # wavy
                        y = (r.y1 - r.height * 0.08) * z
                        amp, step = 1.2 * z, 2.0 * z
                        pts, x, up = [], x0, True
                        while x <= x1:
                            pts.append(QPointF(x, y - amp if up else y + amp))
                            x += step
                            up = not up
                        if len(pts) > 1:
                            p.drawPolyline(QPolygonF(pts))
            elif d["kind"] == "rsel":
                p.setPen(QPen(QColor(60, 120, 255), 1, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(d["p0"] * z, d["p1"] * z).normalized())
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(60, 120, 255, 80))
                for r in d["rects"]:
                    p.drawRect(QRectF(r.x0 * z, r.y0 * z, r.width * z, r.height * z))
            elif d["kind"] == "hl":
                c = QColor.fromRgbF(*lighter(HIGHLIGHT_COLORS[self.hl_color][1]))
                c.setAlpha(160)
                p.setPen(Qt.NoPen)
                p.setBrush(c)
                for r in d["rects"]:
                    p.drawRect(QRectF(r.x0 * z, r.y0 * z, r.width * z, r.height * z))
            elif d["kind"] == "erase":
                p.setPen(QPen(QColor(120, 120, 120, 140), max(1.0, 1.0 * z), Qt.SolidLine,
                              Qt.RoundCap, Qt.RoundJoin))
                p.drawPolyline(QPolygonF([q * z for q in d["pts"]]))
                p.setPen(QPen(QColor(0, 0, 0, 200) if self.win.dark else QColor(255, 255, 255, 200),
                              max(3.0, 3.0 * z), Qt.SolidLine,
                              Qt.RoundCap, Qt.RoundJoin))
                for xref, strokes in d["cands"]:
                    if xref in d["hit"]:          # about to go: shown washed out
                        for st in strokes:
                            p.drawPolyline(QPolygonF([QPointF(x * z, y * z) for x, y in st]))
            elif d["kind"] == "ink":
                c = QColor.fromRgbF(*self.ink_rgb())
                p.setPen(QPen(c, max(1.0, INK_WIDTH * z), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.setBrush(Qt.NoBrush)
                if d["straight"]:
                    p.drawLine(d["pts"][0] * z, d["end"] * z)
                else:
                    p.drawPolyline(QPolygonF([q * z for q in d["pts"]]))
        for sg in self.signatures:                 # visible signature fields
            if sg["page"] == pno and sg["rect"] is not None:
                r = sg["rect"]
                p.setPen(QPen(QColor(30, 140, 70), 1.2, Qt.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(r.x0 * z - 2, r.y0 * z - 2, r.width * z + 4, r.height * z + 4))
        if self.find_hits:
            p.setPen(Qt.NoPen)
            for i, (hp, rects) in enumerate(self.find_hits):
                if hp != pno:
                    continue
                p.setBrush(QColor(255, 120, 0, 150) if i == self.find_cur
                           else QColor(255, 200, 0, 70))
                for r in rects:
                    p.drawRect(QRectF(r.x0 * z - 1, r.y0 * z - 1,
                                      r.width * z + 2, r.height * z + 2))
        sa = self.sel_annot
        if sa and sa[0] == pno:
            r = sa[2]
            if d and d.get("kind") == "move":
                r = fitz.Rect(r) + (d["dx"], d["dy"], d["dx"], d["dy"])
            p.setPen(QPen(QColor(40, 110, 230), 1.2, Qt.DashLine))
            p.setBrush(QColor(40, 110, 230, 18))
            p.drawRect(QRectF((r.x0 - 1.5) * z, (r.y0 - 1.5) * z,
                              (r.width + 3) * z, (r.height + 3) * z))
        # selected text (or being selected), possibly over several pages
        parts = (d["parts"] if d and d.get("kind") == "tsel"
                 else self.text_sel["parts"] if self.text_sel else ())
        for pg, rects in parts:
            if pg == pno:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(60, 120, 255, 80))
                for r in rects:
                    p.drawRect(QRectF(r.x0 * z, r.y0 * z, r.width * z, r.height * z))
        pa = self.pending_anchor
        s = self.session
        anchor_line = None
        if pa and pa[0] == pno:
            end = d["p0"] if (d and d.get("kind") == "rect") else pa[2]
            anchor_line = (pa[1], end)
        elif s and s.pno == pno and s.anchor_pt is not None:
            a = s.anchor_pt
            r = s.rect
            end = QPointF(min(max(a.x(), r.x0), r.x1), min(max(a.y(), r.y0), r.y1))
            anchor_line = (a, end)
        if anchor_line:
            c = QColor.fromRgbF(*(s.color if s and s.pno == pno else self.comment_rgb()))
            p.setPen(QPen(c, 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawLine(anchor_line[0] * z, anchor_line[1] * z)
            p.setBrush(c)
            p.drawEllipse(anchor_line[0] * z, 3.5, 3.5)
        if s and s.pno == pno:
            r, lay = s.rect, s.layout
            p.setPen(QPen(QColor(120, 120, 120), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(QRectF(r.x0 * z, r.y0 * z, r.width * z, r.height * z))
            if lay is None:
                return
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(80, 140, 255, 28))
            lh = lay.fs * LINE_SPACING
            for y, x0, x1 in lay.slots:
                p.drawRect(QRectF(x0 * z, y * z, (x1 - x0) * z, lh * z))
            p.save()
            p.scale(z, z)
            sel = s.sel()
            if sel:                                   # selection background
                p.setBrush(QColor(60, 120, 255, 90))
                for c in range(sel[0], sel[1]):
                    (x1, b1), (x2, b2) = s.carets[c], s.carets[c + 1]
                    if abs(b1 - b2) < 0.1 and x2 > x1:
                        p.drawRect(QRectF(x1, b1 - lay.fs * 0.85, x2 - x1, lay.fs * 1.1))
            f = QFont(preview_family())
            f.setHintingPreference(QFont.PreferNoHinting)
            f.setKerning(False)
            f.setStyleStrategy(QFont.PreferQuality)
            f.setPointSizeF(lay.fs * 72.0 / self.pages[pno].logicalDpiY())
            p.setFont(f)
            c = QColor.fromRgbF(*s.color)
            p.setPen(c)
            # each character exactly where the PDF will put it, so the preview
            # and the cursor agree even if Qt's font differs slightly (macOS,
            # font substitution, ligatures)
            for x, b, t in lay.lines + lay.marks:
                cx = x
                for ch in t:
                    if not ch.isspace():
                        p.drawText(QPointF(cx, b), ch)
                    cx += HELV.text_length(ch, fontsize=lay.fs)
            if s.carets:
                cx, cb = s.carets[min(s.cur, len(s.carets) - 1)]
                p.setPen(QPen(c, 0.6))
                p.drawLine(QPointF(cx, cb - lay.fs * 0.8), QPointF(cx, cb + lay.fs * 0.2))
            p.restore()

    # ---------------------------------------------------- tools
    def set_tool(self, tool):
        self.commit_comment()
        self.clear_text_sel()
        self.clear_annot_sel()
        if self.pending_anchor:
            self.pages[self.pending_anchor[0]].update()
            self.pending_anchor = None
        self.tool = tool
        if tool == "draw":
            self.draw_mode = "pen"
        for w in self.pages:
            w.setCursor(self.CURSORS[tool])
        self.win.show_tool(tool)
        self.win.sync_options()
        self.status(self.HINTS[tool])

    def ink_rgb(self):
        return HIGHLIGHT_COLORS[self.colors["draw"]][1]

    @property
    def hl_color(self):
        return self.colors[self.mark_style]

    def comment_rgb(self):
        return COMMENT_COLORS[self.colors.get("comment", 0)][1]

    def color_context(self):
        if self.tool == "comment":
            return "comment"
        return "draw" if self.tool == "draw" else self.mark_style

    def set_hl_color(self, i):
        if self.tool == "comment":
            self.set_comment_color(i)
            return
        if self.tool not in ("highlight", "draw"):
            self.set_tool("highlight")
        if self.tool == "draw" and self.draw_mode == "erase":
            self.set_draw_mode("pen")
        if self.tool == "highlight" and self.mark_style == "clear":   # a color: back to marking
            self.mark_style = getattr(self, "prev_mark_style", "highlight")
        self.colors[self.color_context()] = i
        self.win.sync_options()
        self.status("Color: %s" % HIGHLIGHT_COLORS[i][0])

    def set_comment_color(self, i):
        """Color for new comments; also recolors the comment being typed, or the
        selected comment."""
        if not 0 <= i < len(COMMENT_COLORS):
            return
        name, rgb = COMMENT_COLORS[i]
        self.colors["comment"] = i
        s, sa = self.session, self.sel_annot
        if s is not None:
            s.color = rgb
            self.pages[s.pno].update()
        elif sa and sa[3] == "comment":
            new = self.rewrite_comment(sa[0], sa[1], color=rgb)
            if new:
                self.select_annot(sa[0], new)
        self.win.sync_options()
        self.status("Comment color: %s" % name)

    def set_draw_mode(self, mode):
        """Draw tool: "pen" draws, "erase" removes the drawings you drag across."""
        if self.tool != "draw":
            self.set_tool("draw")
        self.draw_mode = mode
        cur = _eraser_cursor() if mode == "erase" else self.CURSORS["draw"]
        for w in self.pages:
            w.setCursor(cur)
        self.win.sync_options()
        self.status("Eraser: drag across drawings (or click one) to remove them."
                    if mode == "erase" else self.HINTS["draw"])

    def set_mark_style(self, style):
        if style == "clear" and self.tool == "draw":   # E in the Draw tool: eraser
            self.set_draw_mode("erase")
            return
        if style != "clear":
            self.prev_mark_style = style
        self.mark_style = style
        if self.tool != "highlight":
            self.set_tool("highlight")
        self.win.sync_options()
        self.status("%s: drag over the text." % dict((k, l) for k, l, _ in MARK_STYLES)[style])

    def to_pt(self, e):
        pos = e.position()
        return QPointF(pos.x() / self.zoom, pos.y() / self.zoom)

    def page_text(self, pno):
        if pno not in self.texts:
            self.texts[pno] = PageText(self.doc[pno])
        return self.texts[pno]

    def in_session(self, pno, pt):
        s = self.session
        return s and s.pno == pno and s.rect.contains(fitz.Point(pt.x(), pt.y()))

    def comment_at(self, pno, pt):
        xref = annot_at(self.doc[pno], pt.x(), pt.y())
        if xref and self.doc.xref_get_key(xref, "MargoData")[0] == "string":
            return xref
        return None

    def mouse_press(self, pno, e):
        b = e.button()
        if b == Qt.BackButton:
            self.go_back()
            return
        if b == Qt.ForwardButton:
            self.go_forward()
            return
        if not self.doc:
            return
        pt = self.to_pt(e)
        if b == Qt.RightButton:
            if self.in_session(pno, pt):
                return
            self.commit_comment()
            ts = self.text_sel
            if ts and any(pg == pno and r.contains(fitz.Point(pt.x(), pt.y()))
                          for pg, rects in ts["parts"] for r in rects):
                self.selection_menu(e.globalPosition().toPoint())
            elif annot_at(self.doc[pno], pt.x(), pt.y()):
                self.context_menu(pno, pt, e.globalPosition().toPoint())
            elif self.tool == "comment":            # quick switch comment <-> mark
                self.set_tool("highlight")
            elif self.tool == "highlight":
                self.set_tool("comment")
            elif self.tool == "draw" and self.draw_mode == "erase":
                self.set_draw_mode("pen")
            elif self.tool == "draw":               # cycle the drawing colors
                self.set_hl_color((self.colors["draw"] + 1) % len(HIGHLIGHT_COLORS))
            return
        if b != Qt.LeftButton:
            return
        s = self.session
        if s:
            if self.in_session(pno, pt):              # cursor / selection inside comment
                c = self.nearest_caret(pt.x(), pt.y())
                if not (e.modifiers() & Qt.ShiftModifier):
                    s.anchor = c
                elif s.anchor is None:
                    s.anchor = s.cur
                self.move_cursor(c)
                self.drag = {"kind": "csel", "pno": pno, "start": e.globalPosition()}
                return
            self.commit_comment()
        if e.modifiers() & Qt.ControlModifier:
            l = self.link_at(pno, pt)
            if l:
                self.follow(l)
                return
        self.clear_text_sel()
        self.pages[pno].setFocus()
        t = self.tool
        if (t in ("view", "comment") and not self.pending_anchor
                and not (t == "view" and self.link_at(pno, pt))):
            hit = annot_at(self.doc[pno], pt.x(), pt.y())
            if t == "comment" and hit and not self.comment_at(pno, pt):
                hit = None                     # comment tool: only comments are picked
            if hit:
                self.select_annot(pno, hit)
                if self.sel_annot and self.sel_annot[3] == "comment":
                    self.drag = {"kind": "move", "pno": pno, "xref": hit,
                                 "start": pt, "dx": 0.0, "dy": 0.0}
                return
        self.clear_annot_sel()
        if t == "view":
            self.drag = {"kind": "pan", "pno": pno, "start": e.globalPosition(),
                         "h": self.horizontalScrollBar().value(),
                         "v": self.verticalScrollBar().value(),
                         "link": self.link_at(pno, pt)}
            for w in self.pages:
                w.setCursor(Qt.ClosedHandCursor)
        elif t == "comment":
            self.drag = {"kind": "rect", "pno": pno, "p0": pt, "p1": pt}
        elif t == "select" and (self.sel_rect_mode or e.modifiers() & Qt.ControlModifier):
            self.drag = {"kind": "rsel", "pno": pno, "p0": pt, "p1": pt, "rects": [], "text": ""}
        elif t in ("highlight", "select"):
            txt = self.page_text(pno)
            i = txt.nearest(pt.x(), pt.y())
            if i is None:
                self.status("No text on this page.")
                return
            if not self.on_text(pno, pt, tol=max(2.0, 6.0 / self.zoom)):
                self.status("Start the drag on the text.")   # clicked in empty space
                return
            if t == "highlight":
                self.drag = {"kind": "hl", "pno": pno, "i": i, "j": i,
                             "rects": txt.line_rects(i, i)}
            else:                              # the selection may go on into other pages
                self.drag = {"kind": "tsel", "pno": pno, "i": i, "p1": pno, "j": i,
                             "parts": [(pno, txt.line_rects(i, i))]}
        elif t == "draw" and self.draw_mode == "erase":
            self.drag = {"kind": "erase", "pno": pno, "pts": [pt],
                         "cands": drawings_on(self.doc[pno]), "hit": []}
            self.erase_hits(self.drag, pt, pt)
        elif t == "draw":
            self.drag = {"kind": "ink", "pno": pno, "pts": [pt],
                         "straight": False, "rest": pt, "end": pt}
            self.hold_timer.start(HOLD_MS)
        self.pages[pno].update()

    def hover(self, pno, e):
        pt = self.to_pt(e)
        l = None
        if self.tool == "view" or e.modifiers() & Qt.ControlModifier:
            l = self.link_at(pno, pt)
        w = self.pages[pno]
        if l:
            w.setCursor(Qt.PointingHandCursor)
            self.status(self.link_text(l))
            self.hover_link = True
        elif self.hover_link:
            w.setCursor(self.CURSORS[self.tool])
            self.status(self.HINTS[self.tool])
            self.hover_link = False

    def mouse_move(self, pno, e):
        d = self.drag
        if not d:
            if self.doc:
                self.hover(pno, e)
                pa = self.pending_anchor
                if pa and pa[0] == pno:
                    self.pending_anchor = (pno, pa[1], self.to_pt(e))
                    self.pages[pno].update()
            return
        pt = self.to_pt(e)
        k = d["kind"]
        if k == "pan":
            delta = e.globalPosition() - d["start"]
            self.horizontalScrollBar().setValue(int(d["h"] - delta.x()))
            self.verticalScrollBar().setValue(int(d["v"] - delta.y()))
            return
        if k == "csel":
            self.move_cursor(self.nearest_caret(pt.x(), pt.y()))
            return
        if k == "move":
            d["dx"], d["dy"] = pt.x() - d["start"].x(), pt.y() - d["start"].y()
        if k == "rect":
            d["p1"] = pt
        elif k in ("tsel", "rsel"):
            self.sel_drag_to(e.globalPosition())
            if self.edge_speed() and not self.sel_timer.isActive():
                self.sel_timer.start()
            return
        elif k == "hl":
            txt = self.page_text(pno)
            j = txt.nearest(pt.x(), pt.y())
            if j != d["j"]:
                d["j"] = j
                d["rects"] = txt.line_rects(d["i"], j)
        elif k == "erase":
            self.erase_hits(d, d["pts"][-1], pt)
            d["pts"].append(pt)
        elif k == "ink":
            if d["straight"]:
                d["end"] = pt
            else:
                d["pts"].append(pt)
                if _dist(pt, d["rest"]) * self.zoom > 3:   # still moving
                    d["rest"] = pt
                    self.hold_timer.start(HOLD_MS)
        self.pages[pno].update()

    def on_hold(self):
        d = self.drag
        if (d and d["kind"] == "ink" and not d["straight"]
                and _dist(d["pts"][0], d["pts"][-1]) * self.zoom > 8):
            d["straight"] = True
            d["end"] = d["pts"][-1]
            self.pages[d["pno"]].update()
            self.status("Straight line: release to finish (you can still move the end).")

    def mouse_release(self, pno, e):
        d, self.drag = self.drag, None
        self.hold_timer.stop()
        self.sel_timer.stop()
        if not d:
            return
        k = d["kind"]
        page = self.doc[pno]
        if k == "pan":
            for w in self.pages:
                w.setCursor(self.CURSORS[self.tool])
            moved = (e.globalPosition() - d["start"]).manhattanLength()
            if moved < 4 and d["link"]:
                self.follow(d["link"])
        elif k == "csel":
            s = self.session
            moved = (e.globalPosition() - d["start"]).manhattanLength()
            if s and (s.anchor == s.cur or moved < 4):   # a click, not a drag:
                s.anchor = None                           # no accidental selection
                self.pages[pno].update()
        elif k == "move":
            if abs(d["dx"]) + abs(d["dy"]) > 1.0:
                self.move_comment(pno, d["xref"], d["dx"], d["dy"])
        elif k == "rect":
            d["p1"] = self.to_pt(e)
            r = fitz.Rect(d["p0"].x(), d["p0"].y(), d["p1"].x(), d["p1"].y())
            r.normalize()
            r &= page.rect
            pa = self.pending_anchor
            anchor = pa[1] if pa and pa[0] == pno else None
            # a "click" tolerates a little hand movement: under 8 screen pixels
            click = max(r.width, r.height) * self.zoom < 8
            # between the lines (zoomed in) a rectangle may be as low as one small line
            t_min = self.tight_min_fs()
            min_h = (min(6.0, t_min * LINE_SPACING + 2 * TIGHT_PAD)
                     if t_min <= TIGHT_MAX_FS else 6.0)
            if not click and r.width >= 15 and r.height >= min_h:
                self.pending_anchor = None
                if anchor is not None and r.contains(fitz.Point(anchor.x(), anchor.y())):
                    anchor = None
                self.start_comment(pno, r, anchor=anchor)
            elif click and self.on_text(pno, d["p0"], tol=max(2.0, 6.0 / self.zoom)):
                a = self.snap_to_text(pno, d["p0"])       # (new) point for an arrow
                self.pending_anchor = (pno, a, a)
                self.pages[pno].update()
                self.status("Now drag the rectangle for the comment (Esc cancels the arrow).")
            elif anchor is not None:                      # keep the arrow point waiting
                self.status("Drag a rectangle (a bit larger) for the comment; "
                            "Esc cancels the arrow.")
            elif click:
                self.status("Click on the text to point an arrow at it, or drag "
                            "a rectangle for a simple comment.")
            else:
                self.status("The rectangle is too small for a comment." + ENLARGE_HINT)
        elif k == "hl":
            if d["rects"] and self.mark_style == "clear":
                self.clear_marks(pno, d["rects"])
            elif d["rects"]:
                xref = write_highlight(page, d["rects"], HIGHLIGHT_COLORS[self.hl_color][1],
                                       self.mark_style)
                self.push_undo(pno, remove=[xref])
        elif k == "tsel":
            text = "\n".join(self.page_text(pg).text(a, b)
                             for pg, a, b in self.sel_ranges(d)).strip()
            if d["parts"] and text:
                self.text_sel = {"parts": d["parts"], "text": text}
                QGuiApplication.clipboard().setText(text, QClipboard.Selection)
                n = len(d["parts"])
                self.status("Selected%s. Ctrl+C copies; right-click for more."
                            % (" text on %d pages" % n if n > 1 else ""))
            for pg, _ in d["parts"]:
                self.pages[pg].update()
        elif k == "rsel":
            if d.get("text"):
                self.text_sel = {"parts": [(pno, d["rects"])], "text": d["text"]}
                QGuiApplication.clipboard().setText(d["text"], QClipboard.Selection)
                nrows = d["text"].count("\n") + 1
                self.status("Selected %d row%s. Ctrl+C copies (cells separated by tabs)."
                            % (nrows, "" if nrows == 1 else "s"))
        elif k == "erase":
            if d["hit"]:
                snaps = [sn for sn in (snapshot(self.doc, a) for a in page.annots()
                                       if a.xref in d["hit"]) if sn]
                self.clear_annot_sel()
                for sn in snaps:
                    remove_annot(page, sn["xref"])
                self.push_undo(pno, restore=snaps)
                n = len(snaps)
                self.status("%d drawing%s erased (Ctrl+Z brings %s back)."
                            % (n, "" if n == 1 else "s", "it" if n == 1 else "them"))
        elif k == "ink":
            pts = [(q.x(), q.y()) for q in d["pts"]]
            if d["straight"]:
                self.push_undo(pno, remove=[write_line(page, pts[0], (d["end"].x(), d["end"].y()),
                                                       self.ink_rgb())])
                self.status(self.HINTS[self.tool])
            elif len(pts) >= 2 and max(_dist(d["pts"][0], q) for q in d["pts"]) * self.zoom > 3:
                self.push_undo(pno, remove=[write_ink(page, [pts], self.ink_rgb())])
        self.pages[pno].update()

    def double_click(self, pno, e):
        if not self.doc or e.button() != Qt.LeftButton:
            return
        pt = self.to_pt(e)
        s = self.session
        if s and self.in_session(pno, pt):              # select a word
            c = self.nearest_caret(pt.x(), pt.y())
            a, b = c, c
            while a > 0 and not s.text[a - 1].isspace():
                a -= 1
            while b < len(s.text) and not s.text[b].isspace():
                b += 1
            s.anchor = a
            self.move_cursor(b)
            self.drag = None
            return
        if self.tool in ("view", "comment"):
            xref = self.comment_at(pno, pt)
            if xref:
                self.edit_comment(pno, xref)

    def context_menu(self, pno, pt, gpos):
        page = self.doc[pno]
        xref = annot_at(page, pt.x(), pt.y())
        if not xref:
            return
        m = QMenu(self)
        is_comment = self.doc.xref_get_key(xref, "MargoData")[0] == "string"
        act_edit = m.addAction("Edit comment") if is_comment else None
        act_del = m.addAction("Delete")
        chosen = m.exec(gpos)
        if chosen is None:
            return
        if chosen == act_edit:
            self.edit_comment(pno, xref)
        elif chosen == act_del:
            self.delete_annot(pno, xref)

    # ---------------------------------------------------- selected annotation
    def select_annot(self, pno, xref):
        self.clear_annot_sel()
        if xref is None:
            return
        doc = self.doc
        d = margo_data(doc, xref)
        if d and d.get("lines") is not None and "rect" in d:
            r = comment_box(d)
            kind = "comment"
        else:
            page = doc[pno]
            a = find_annot(page, xref)
            if a is None:
                return
            r = fitz.Rect(a.rect)
            kind = a.type[1].lower()
            del a
        self.sel_annot = (pno, xref, r, kind)
        self.pages[pno].update()
        if kind == "comment":
            self.status("Comment selected: drag to move it, Del deletes it, "
                        "Enter or double-click edits it, Esc deselects.")
        else:
            self.status("Annotation selected: Del deletes it, Esc deselects.")

    def clear_annot_sel(self):
        if self.sel_annot:
            pno = self.sel_annot[0]
            self.sel_annot = None
            self.pages[pno].update()

    def move_comment(self, pno, xref, dx, dy):
        new = self.rewrite_comment(pno, xref, dx, dy)
        if new:
            self.select_annot(pno, new)

    def rewrite_comment(self, pno, xref, dx=0.0, dy=0.0, text=None, color=None):
        """Move a comment, give it new text and/or a new color; returns the new xref."""
        page = self.doc[pno]
        a = find_annot(page, xref)
        snap = snapshot(self.doc, a) if a else None
        del a
        if not snap or snap["kind"] != "comment":
            return None
        d = snap["data"]
        text = d["text"] if text is None else text
        r = fitz.Rect(d["rect"]) + (dx, dy, dx, dy)
        pr = page.rect                       # keep it on the page
        r += (max(0, pr.x0 - r.x0) - max(0, r.x1 - pr.x1),
              max(0, pr.y0 - r.y0) - max(0, r.y1 - pr.y1)) * 2
        remove_annot(page, xref)
        lay = layout_for(page, r, text, d.get("fs", COMMENT_MAX_FS)) if text.strip() else None
        if lay is None:
            nx = recreate(page, snap)
            self.remap(xref, nx)
            self.refresh(pno)
            QApplication.beep()
            self.status("Not enough white space for this comment." if text.strip()
                        else "A comment cannot be empty (use Del to delete it).")
            self.changed()
            return None
        new = write_comment(page, r, text, lay, color or d.get("color", COMMENT_COLOR),
                            anchor=d.get("anchor"))
        self.push_undo(pno, remove=[new], restore=[snap])
        return new

    def snap_to_text(self, pno, pt):
        """pt moved inside the box of the nearest character (for arrow points
        that land just beside a small glyph)."""
        txt = self.page_text(pno)
        i = txt.nearest(pt.x(), pt.y())
        if i is None:
            return pt
        x0, y0, x1, y1 = txt.arr[i].tolist()
        return QPointF(min(max(pt.x(), x0), x1), min(max(pt.y(), y0), y1))

    def on_text(self, pno, pt, tol=2.0):
        """Is pt on (or within tol pt of) a character of the page?"""
        txt = self.page_text(pno)
        i = txt.nearest(pt.x(), pt.y())
        if i is None:
            return False
        r = fitz.Rect(*txt.arr[i].tolist())
        dx = max(r.x0 - pt.x(), 0, pt.x() - r.x1)
        dy = max(r.y0 - pt.y(), 0, pt.y() - r.y1)
        return dx <= tol and dy <= tol

    # ---------------------------------------------------- text selection
    def clear_text_sel(self):
        if self.text_sel:
            parts = self.text_sel["parts"]
            self.text_sel = None
            for pg, _ in parts:
                self.pages[pg].update()

    def selected_text(self):
        return self.text_sel["text"]

    def page_at_global(self, gpos):
        """The page under (or nearest to) the global point gpos, and the point in
        that page's coordinates."""
        c = self.container.mapFromGlobal(gpos)
        row = min(self.rows, key=lambda r: max(r[0].y() - c.y(), 0,
                                               c.y() - (r[0].y() + r[0].height())))
        w = min(row, key=lambda w: max(w.x() - c.x(), 0, c.x() - (w.x() + w.width())))
        return w.pno, QPointF((c.x() - w.x()) / self.zoom, (c.y() - w.y()) / self.zoom)

    def sel_ranges(self, d):
        """Pages of a text-flow selection drag d, each with its first and last character."""
        p0, i0, p1, j = d["pno"], d["i"], d["p1"], d["j"]
        if (p1, j) < (p0, i0):
            p0, i0, p1, j = p1, j, p0, i0
        out = []
        for pg in range(p0, p1 + 1):
            n = len(self.page_text(pg).arr)
            if n:
                out.append((pg, i0 if pg == p0 else 0, j if pg == p1 else n - 1))
        return out

    def sel_drag_to(self, gpos):
        """Move the end of the selection being dragged to the global point gpos."""
        d = self.drag
        if d["kind"] == "rsel":
            pno = d["pno"]
            lp = self.pages[pno].mapFromGlobal(gpos)
            pt = QPointF(lp.x() / self.zoom, lp.y() / self.zoom)
            d["p1"] = pt
            r = fitz.Rect(d["p0"].x(), d["p0"].y(), pt.x(), pt.y())
            r.normalize()
            d["text"], d["rects"] = self.page_text(pno).rect_select(r)
            self.pages[pno].update()
            return
        pg, pt = self.page_at_global(gpos)
        txt = self.page_text(pg)
        if not len(txt.arr):
            return                         # keep the end on the last page with text
        j = txt.nearest(pt.x(), pt.y())
        if (pg, j) == (d["p1"], d["j"]):
            return
        old = [p for p, _ in d["parts"]]
        d["p1"], d["j"] = pg, j
        d["parts"] = [(p, self.page_text(p).line_rects(a, b)) for p, a, b in self.sel_ranges(d)]
        for p in set(old) | {p for p, _ in d["parts"]}:
            self.pages[p].update()

    def edge_speed(self):
        """Scroll speed (pixels per tick) for the mouse near the top or bottom edge of
        the window while selecting: faster the closer it gets (or beyond the edge)."""
        y = self.viewport().mapFromGlobal(QCursor.pos()).y()
        h, edge, vmax = self.viewport().height(), 40, 30
        if y < edge:
            return -vmax * min(1.0, (edge - y) / edge)
        if y > h - edge:
            return vmax * min(1.0, (y - (h - edge)) / edge)
        return 0

    def on_sel_scroll(self):
        v = self.edge_speed() if self.drag and self.drag["kind"] in ("tsel", "rsel") else 0
        if not v:
            self.sel_timer.stop()
            return
        sb = self.verticalScrollBar()
        before = sb.value()
        sb.setValue(before + round(v))
        if sb.value() != before:
            self.sel_drag_to(QPointF(QCursor.pos()))

    def copy_selection(self):
        if self.text_sel:
            QGuiApplication.clipboard().setText(self.selected_text())
            self.status("Copied.")

    def selection_menu(self, gpos):
        m = QMenu(self)
        a_copy = m.addAction("Copy")
        m.addSeparator()
        acts = {m.addAction("%s (%s)" % (label, HIGHLIGHT_COLORS[self.colors[st]][0])): st
                for st, label, _ in MARK_STYLES if st != "clear"}
        a_clear = m.addAction("Clear marks")
        chosen = m.exec(gpos)
        if chosen == a_copy:
            self.copy_selection()
        elif chosen == a_clear:
            parts = [(pg, rects) for pg, rects in self.text_sel["parts"] if rects]
            self.clear_text_sel()
            done = 0
            for pg, rects in parts:          # pages without marks add no undo step
                done += self.clear_marks(pg, rects, with_prev=done > 0, quiet=True)
            self.status("Marks cleared (Ctrl+Z brings them back)." if done
                        else "No marks there to clear.")
        elif chosen in acts:
            st = acts[chosen]
            parts = [(pg, rects) for pg, rects in self.text_sel["parts"] if rects]
            self.clear_text_sel()
            for n, (pg, rects) in enumerate(parts):
                xref = write_highlight(self.doc[pg], rects, HIGHLIGHT_COLORS[self.colors[st]][1], st)
                self.push_undo(pg, remove=[xref], with_prev=n > 0)

    def erase_hits(self, d, a, b):
        """Drawings touched by the eraser segment a-b join d["hit"]."""
        tol = max(3.0, 6.0 / self.zoom)
        pa, pb = (a.x(), a.y()), (b.x(), b.y())
        for xref, strokes in d["cands"]:
            if xref in d["hit"]:
                continue
            for st in strokes:
                if any(_seg_seg_dist(pa, pb, st[i], st[i + 1]) < tol
                       for i in range(len(st) - 1)) or (
                        len(st) == 1 and _seg_dist(st[0], pa, pb) < tol):
                    d["hit"].append(xref)
                    break

    def clear_marks(self, pno, rects, with_prev=False, quiet=False):
        """Remove highlights, underlines, strike-outs and wavy lines from the text
        covered by rects (line pieces). A mark that goes beyond them is cut, so
        only the covered part disappears. One undo step (with_prev: joined to the
        step before). Returns whether anything was cleared."""
        page = self.doc[pno]
        old, new_parts = [], []
        for a in page.annots():
            if a.type[1] not in MARKUP_TYPES:
                continue
            v = a.vertices or []
            quads = [fitz.Quad(*v[i:i + 4]).rect for i in range(0, len(v) - 3, 4)]
            keep, changed = [], False
            for q in quads:
                pieces = [q]
                for r in rects:
                    r = fitz.Rect(r)
                    ov = min(q.y1, r.y1) - max(q.y0, r.y0)
                    if ov < 0.5 * min(q.height, r.height):
                        continue                       # not on the same line
                    nxt = []
                    for pc in pieces:
                        if r.x1 <= pc.x0 or r.x0 >= pc.x1:
                            nxt.append(pc)
                            continue
                        changed = True
                        if r.x0 - pc.x0 > 1.0:
                            nxt.append(fitz.Rect(pc.x0, pc.y0, r.x0, pc.y1))
                        if pc.x1 - r.x1 > 1.0:
                            nxt.append(fitz.Rect(r.x1, pc.y0, pc.x1, pc.y1))
                    pieces = nxt
                keep += pieces
            if changed:
                sn = snapshot(self.doc, a)
                if sn:
                    old.append(sn)
                    new_parts.append((sn["style"], sn["color"], keep))
        if not old:
            if not quiet:
                self.status("No marks there to clear.")
            return False
        self.clear_annot_sel()
        for sn in old:
            remove_annot(page, sn["xref"])
        new = [write_highlight(page, keep, color, style, raw=True)
               for style, color, keep in new_parts if keep]
        self.push_undo(pno, remove=new, restore=old, with_prev=with_prev)
        if not quiet:
            self.status("Marks cleared (Ctrl+Z brings them back).")
        return True

    # ---------------------------------------------------- undo machinery
    def push_undo(self, pno, remove=(), restore=(), with_prev=False):
        """with_prev: undone together with the step before (a change over several pages)."""
        self.undo.append({"pno": pno, "remove": list(remove), "restore": list(restore),
                          "with_prev": with_prev})
        self.refresh(pno)
        self.changed()

    def remap(self, old, new):
        for e in self.undo:
            e["remove"] = [new if x == old else x for x in e["remove"]]

    def undo_last(self):
        if self.session:
            self.cancel_comment()
            self.status("Comment editing cancelled.")
            return
        if not self.undo:
            self.status("Nothing to undo.")
            return
        self.clear_annot_sel()
        while True:
            e = self.undo.pop()
            page = self.doc[e["pno"]]
            for x in e["remove"]:
                remove_annot(page, x)
            for sn in e["restore"]:
                nx = recreate(page, sn)
                if nx:
                    self.remap(sn["xref"], nx)
                    sn["xref"] = nx
            if len(self.undo) < self.saved_len:
                self.saved_len = -1          # below the saved state: file differs now
            self.refresh(e["pno"])
            if not (e.get("with_prev") and self.undo):
                break
        self.changed()

    def delete_annot(self, pno, xref):
        page = self.doc[pno]
        a = find_annot(page, xref)
        if not a:
            return
        snap = snapshot(self.doc, a)
        if snap is None:
            ans = QMessageBox.question(
                self.win, "Delete annotation",
                "This annotation was not made with Margo, so deleting it cannot be "
                "undone. Delete it anyway?")
            if ans != QMessageBox.Yes:
                return
            del a
            remove_annot(page, xref)
            self.saved_len = -1
            self.refresh(pno)
            self.changed()
            return
        del a
        remove_annot(page, xref)
        self.push_undo(pno, restore=[snap])
        self.status("Deleted (Ctrl+Z to undo).")

    # ---------------------------------------------------- comments
    def tight_min_fs(self):
        """Smallest font for writing between the lines at the present zoom: the text
        must stay readable on screen, so the more the page is enlarged, the smaller."""
        return max(TIGHT_MIN_FS, TIGHT_READABLE_PX / self.zoom)

    def start_comment(self, pno, rect, text="", orig=None, anchor=None, color=None,
                      old_fs=COMMENT_MAX_FS):
        page = self.doc[pno]
        space = normal = FreeSpace(page, rect)
        hint = None
        # No room by the usual rules: try between the lines (font below 4 pt, thin
        # clearance). An edited tight comment may keep its size even at a lower zoom.
        if not (normal.fit(text) is not None if text else normal.has_room()):
            t_min = min(self.tight_min_fs(), old_fs)
            tight = FreeSpace(page, rect, tight_min=t_min) if t_min <= TIGHT_MAX_FS else None
            if tight is not None and (tight.fit(text) is not None if text else tight.has_room()):
                space = tight
            elif (not text and t_min > TIGHT_MIN_FS
                  and FreeSpace(page, rect, tight_min=TIGHT_MIN_FS).has_room()):
                hint = "No white space found in that rectangle." + ENLARGE_HINT
        self.session = CommentSession(pno, rect, space, text, orig,
                                      anchor, color or self.comment_rgb())
        self.pages[pno].setFocus()
        self.pages[pno].update()
        if hint:
            self.status(hint)
        elif not space.has_room():
            self.status("No white space found in that rectangle.")
        elif space is not normal:
            self.status("Between the lines (small text). Type the comment; Esc = finish.")
        else:
            self.status("Type the comment. Enter = new paragraph, Esc = finish.")

    def edit_comment(self, pno, xref):
        self.clear_annot_sel()
        page = self.doc[pno]
        a = find_annot(page, xref)
        snap = snapshot(self.doc, a) if a else None
        if not snap or snap["kind"] != "comment":
            self.status("Only comments made with Margo can be edited.")
            return
        del a
        remove_annot(page, xref)                     # removed while editing
        self.refresh(pno)
        d = snap["data"]
        anchor = QPointF(*d["anchor"]) if d.get("anchor") else None
        self.start_comment(pno, fitz.Rect(d["rect"]), d["text"], snap, anchor,
                           tuple(d.get("color", COMMENT_COLOR)), d.get("fs", COMMENT_MAX_FS))

    def set_text(self, new, cur):
        s = self.session
        lay = s.space.fit(new)
        if lay is None:
            QApplication.beep()
            self.status("No more room: the minimum font size has been reached.")
            return False
        s.text, s.layout, s.cur, s.anchor = new, lay, cur, None
        s.carets = lay.carets(new)
        self.status("Font size %.2f pt.  Enter = new paragraph, Esc = finish." % lay.fs)
        self.pages[s.pno].update()
        return True

    def insert(self, t):
        """Insert t at the cursor, replacing the selection if there is one."""
        s = self.session
        a, b = s.sel() or (s.cur, s.cur)
        return self.set_text(s.text[:a] + t + s.text[b:], a + len(t))

    def move_cursor(self, c):
        s = self.session
        s.cur = max(0, min(len(s.text), c))
        self.pages[s.pno].update()

    def nearest_caret(self, x, y, only=None):
        """Index of the caret closest to (x, y); 'only' filters by baseline."""
        s = self.session
        best, bd = s.cur, None
        for c, (cx, cb) in enumerate(s.carets):
            if only is not None and not only(cb):
                continue
            d = (cx - x) ** 2 + 4 * (cb - y) ** 2
            if bd is None or d < bd:
                best, bd = c, d
        return best

    def key_press(self, e):
        s = self.session
        if not s:
            sa = self.sel_annot
            if sa and e.key() in (Qt.Key_Delete, Qt.Key_Backspace):
                self.clear_annot_sel()
                self.delete_annot(sa[0], sa[1])
                return True
            if sa and sa[3] == "comment" and e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.clear_annot_sel()
                self.edit_comment(sa[0], sa[1])
                return True
            if e.key() == Qt.Key_Escape and sa:
                self.clear_annot_sel()
                self.status(self.HINTS[self.tool])
                return True
            if e.key() == Qt.Key_Escape and (self.pending_anchor or self.text_sel):
                if self.pending_anchor:
                    self.pages[self.pending_anchor[0]].update()
                self.pending_anchor = None
                self.clear_text_sel()
                self.status(self.HINTS[self.tool])
                return True
            if e.key() == Qt.Key_Escape and self.tool != "view":
                self.set_tool("view")                # back to plain viewing
                return True
            if e.matches(QKeySequence.Copy) and self.text_sel:
                self.copy_selection()
                return True
            return False
        k, mods = e.key(), e.modifiers()
        ctrl = bool(mods & Qt.ControlModifier)
        shift = bool(mods & Qt.ShiftModifier)
        cx, cb = s.carets[s.cur]
        n = len(s.text)

        def move(c):
            if shift:
                if s.anchor is None:
                    s.anchor = s.cur
            else:
                s.anchor = None
            self.move_cursor(c)

        if k == Qt.Key_Escape or (k in (Qt.Key_Return, Qt.Key_Enter) and ctrl):
            self.commit_comment()
        elif k in (Qt.Key_Return, Qt.Key_Enter):
            self.insert("\n")
        elif k == Qt.Key_Backspace:
            if s.sel():
                self.insert("")
            elif s.cur > 0:
                self.set_text(s.text[:s.cur - 1] + s.text[s.cur:], s.cur - 1)
        elif k == Qt.Key_Delete:
            if s.sel():
                self.insert("")
            elif s.cur < n:
                self.set_text(s.text[:s.cur] + s.text[s.cur + 1:], s.cur)
        elif e.matches(QKeySequence.SelectAll):
            s.anchor = 0
            self.move_cursor(n)
        elif e.matches(QKeySequence.Copy) or e.matches(QKeySequence.Cut):
            sel = s.sel()
            if sel:
                QGuiApplication.clipboard().setText(s.text[sel[0]:sel[1]])
                if e.matches(QKeySequence.Cut):
                    self.insert("")
        elif e.matches(QKeySequence.Paste):
            t = QGuiApplication.clipboard().text().replace("\r\n", "\n").replace("\t", " ")
            self.insert("".join(c if (c == "\n" or encodable(c)) else "?" for c in t))
        elif k == Qt.Key_Left:
            c = s.cur
            if ctrl:                                  # previous word
                while c > 0 and s.text[c - 1].isspace():
                    c -= 1
                while c > 0 and not s.text[c - 1].isspace():
                    c -= 1
            else:
                c -= 1
            move(c)
        elif k == Qt.Key_Right:
            c = s.cur
            if ctrl:                                  # next word
                while c < n and not s.text[c].isspace():
                    c += 1
                while c < n and s.text[c].isspace():
                    c += 1
            else:
                c += 1
            move(c)
        elif k in (Qt.Key_Up, Qt.Key_Down):
            if k == Qt.Key_Up:
                cand = [b for _, b in s.carets if b < cb - 0.1]
                t = max(cand) if cand else None
            else:
                cand = [b for _, b in s.carets if b > cb + 0.1]
                t = min(cand) if cand else None
            if t is not None:
                move(self.nearest_caret(cx, t, lambda b: abs(b - t) < 0.1))
        elif k == Qt.Key_Home:
            c = s.cur
            if ctrl:
                c = 0
            else:
                while c > 0 and abs(s.carets[c - 1][1] - cb) < 0.1:
                    c -= 1
            move(c)
        elif k == Qt.Key_End:
            c = s.cur
            if ctrl:
                c = n
            else:
                while c < n and abs(s.carets[c + 1][1] - cb) < 0.1:
                    c += 1
            move(c)
        elif e.text() and e.text().isprintable() and not ctrl:
            if all(encodable(c) for c in e.text()):
                self.insert(e.text())
            else:
                QApplication.beep()
                self.status("That character is not supported yet.")
        else:
            return False
        return True

    def commit_comment(self):
        s, self.session = self.session, None
        if not s:
            return
        new = None
        if s.text.strip() and s.layout is not None:
            a = s.anchor_pt
            new = write_comment(self.doc[s.pno], s.rect, s.text, s.layout, s.color,
                                anchor=(a.x(), a.y()) if a is not None else None)
        if s.orig is None:
            if new:
                self.push_undo(s.pno, remove=[new])
        else:                                      # edited (or emptied = deleted)
            self.push_undo(s.pno, remove=[new] if new else [], restore=[s.orig])
        self.refresh(s.pno)
        self.status(self.HINTS[self.tool])

    def cancel_comment(self):
        s, self.session = self.session, None
        if not s:
            return
        if s.orig is not None:                     # put the original back
            nx = recreate(self.doc[s.pno], s.orig)
            if nx:
                self.remap(s.orig["xref"], nx)
        self.refresh(s.pno)

    # ---------------------------------------------------- saving
    def start_verification(self):
        """Verify the signatures in a background thread; the strip updates when done."""
        import concurrent.futures
        if not hasattr(Viewer, "_pool"):
            Viewer._pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.verify = "running"
        fut = Viewer._pool.submit(verify_signatures, self.path)
        timer = QTimer(self)

        def poll():
            if not fut.done():
                return
            timer.stop()
            try:
                res = fut.result()
            except Exception as ex:
                res = [{"field": "", "error": str(ex)}]
            # match the results to the signatures (by field name, else in order)
            for i, sg in enumerate(self.signatures):
                m = [r for r in (res or []) if r.get("field") and r["field"] == sg["field"]]
                sg["check"] = m[0] if m else ((res[i] if res and i < len(res) else None)
                                              if res is not None else None)
                if sg["check"] and not sg["name"] and sg["check"].get("signer"):
                    sg["name"] = sg["check"]["signer"]
            self.verify = res
            if self.win.viewer is self:
                self.win.update_sig_bar()
        timer.timeout.connect(poll)
        timer.start(150)

    def signature_warning(self, rewrite):
        """Ask before an operation that would affect the digital signatures.
        rewrite: the file will be written anew (signatures become invalid)."""
        if not self.signatures:
            return True
        cert = [sg for sg in self.signatures if sg["certified"] == 1]
        if rewrite:
            msg = ("This PDF is digitally signed. Writing it anew will make the "
                   "signature(s) invalid.\n\nContinue?")
        elif cert:
            msg = ("This PDF is certified by its author with \"no changes allowed\". "
                   "Adding annotations will make PDF readers report it as modified "
                   "after signing.\n\nSave anyway?")
        elif not self.sig_warned:
            msg = ("This PDF is digitally signed. Your annotations will be added after "
                   "the signature, which stays valid; some PDF readers will however "
                   "note that the document was modified after signing.\n\nSave?")
        else:
            return True
        ans = QMessageBox.question(self.win, "Signed document", msg)
        if ans == QMessageBox.Yes:
            self.sig_warned = True
            return True
        return False

    def save(self):
        self.commit_comment()
        if not self.doc:
            return
        if not self.signature_warning(rewrite=not self.doc.can_save_incrementally()):
            return
        try:
            if self.doc.can_save_incrementally():
                self.doc.save(self.path, incremental=True,
                              encryption=fitz.PDF_ENCRYPT_KEEP)
            else:
                tmp = self.path + ".margo-tmp"
                self.doc.save(tmp, garbage=0, deflate=True)
                os.replace(tmp, self.path)
        except Exception as ex:
            QMessageBox.critical(self.win, "Save failed", str(ex))
            return
        # Work on the saved file from now on. MuPDF 1.28 writes a second incremental
        # save of the same open document over the first one (whose changes are lost),
        # and after a full rewrite the open document no longer matches the file.
        # Object numbers do not change, so selection and undo stay valid.
        try:
            doc = fitz.open(self.path)
            self.doc.close()
            self.doc = doc
            if self.presentation is not None:
                self.presentation.doc = doc
            self.texts.clear()
            self.links.clear()
        except Exception as ex:
            QMessageBox.critical(self.win, "Save", "Saved, but the file could not be reopened: %s" % ex)
        self.stamp, self.pending = self.file_stamp(), None
        self.saved_len = len(self.undo)
        if self.signatures:
            try:
                self.signatures = read_signatures(self.doc, self.path)
            except Exception:
                pass
            self.start_verification()
            if self.win.viewer is self:
                self.win.update_sig_bar()
        self.changed()
        self.status("Saved.")

    def save_as(self):
        self.commit_comment()
        if not self.doc:
            return
        base, ext = os.path.splitext(self.path)
        new, _ = QFileDialog.getSaveFileName(self.win, "Save as", base + "-annotated" + ext,
                                             "PDF files (*.pdf)")
        if not new:
            return
        if not new.lower().endswith(".pdf"):
            new += ".pdf"
        if os.path.abspath(new) == self.path:
            self.save()
            return
        if self.signatures:
            ans = QMessageBox.question(
                self.win, "Signed document",
                "This PDF is digitally signed: in the new copy the signature(s) will no "
                "longer be valid. The original file is not affected.\n\nContinue?")
            if ans != QMessageBox.Yes:
                return
        try:
            self.doc.save(new, garbage=1, deflate=True)
        except Exception as ex:
            QMessageBox.critical(self.win, "Save failed", str(ex))
            return
        pos = self.cur_pos()
        self.load(new)                     # continue working on the new file
        self.restore_pos(pos)
        self.status("Saved as %s" % new)


ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#FFD95A"/>
      <stop offset="1" stop-color="#F4B728"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="40" fill="url(#bg)"/>
  <rect x="8" y="8" width="240" height="240" rx="40" fill="none" stroke="#D9981A" stroke-width="4"/>
  <g transform="translate(128 128) scale(0.88) translate(-128 -124)">
  <!-- serif M: thin left stem, thick left diagonal, thin right diagonal, thick right stem -->
  <path fill="#1E1A16" d="
    M26 52 L84 52 L134 174 L180 52 L232 52 L232 60 L214 60 L214 204 L232 204 L232 212
    L160 212 L160 204 L180 204 L180 80 L136 212 L128 212 L56 84 L56 204 L74 204 L74 212
    L26 212 L26 204 L46 204 L46 60 L26 60 Z"/>
  <!-- comment box sitting in the V of the M -->
  <rect x="104" y="30" width="58" height="50" rx="6" fill="#FFFDF6" stroke="#C62828" stroke-width="4"/>
  <g stroke="#C62828" stroke-width="5" stroke-linecap="round">
    <line x1="114" y1="45" x2="152" y2="45"/>
    <line x1="114" y1="56" x2="146" y2="56"/>
    <line x1="114" y1="67" x2="150" y2="67"/>
  </g>
  <!-- leader: down, then left, arrowhead touching the thick stroke -->
  <polyline points="134,80 134,112 116,112" fill="none" stroke="#C62828" stroke-width="4"
            stroke-linejoin="round"/>
  <polyline points="125,104 114,112 125,120" fill="none" stroke="#C62828" stroke-width="4"
            stroke-linecap="round" stroke-linejoin="round"/>

  </g>
</svg>"""


def app_icon():
    from PySide6.QtSvg import QSvgRenderer
    r = QSvgRenderer(QByteArray(ICON_SVG.encode()))
    icon = QIcon()
    for n in (16, 24, 32, 48, 64, 128, 256):
        img = QImage(n, n, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        r.render(p)
        p.end()
        icon.addPixmap(QPixmap.fromImage(img))
    return icon


class Presentation(QWidget):
    """Full-screen, one page at a time. Next: Right, Down, PgDn, Space, click.
    Previous: Left, Up, PgUp, Backspace. Home/End: first/last. Esc: leave."""

    def __init__(self, viewer, pno):
        super().__init__()
        self.viewer, self.doc, self.pno = viewer, viewer.doc, pno
        self.setWindowTitle("Margo presentation")
        self.setStyleSheet("background:black")
        self.setMouseTracking(True)
        self.img = None
        self.geom = None
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.timeout.connect(lambda: self.setCursor(Qt.BlankCursor))
        self.showFullScreen()
        self.hide_timer.start(1500)

    def render(self):
        page = self.doc[self.pno]
        r = page.rect
        W, H = self.width(), self.height()
        z = min(W / r.width, H / r.height)
        dpr = self.devicePixelRatioF()
        pix = page.get_pixmap(matrix=fitz.Matrix(z * dpr, z * dpr), alpha=False)
        img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                     QImage.Format_RGB888).copy()
        img.setDevicePixelRatio(dpr)
        w, h = r.width * z, r.height * z
        self.img, self.geom = img, ((W - w) / 2, (H - h) / 2, z)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), Qt.black)
        if self.img is None or self.img_key != (self.pno, self.width(), self.height()):
            self.render()
            self.img_key = (self.pno, self.width(), self.height())
        p.drawImage(QPointF(self.geom[0], self.geom[1]), self.img)
        p.end()

    img_key = None

    def go(self, n):
        n = max(0, min(self.doc.page_count - 1, n))
        if n != self.pno:
            self.pno = n
            self.update()

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key_Right, Qt.Key_Down, Qt.Key_PageDown, Qt.Key_Space, Qt.Key_N):
            self.go(self.pno + 1)
        elif k in (Qt.Key_Left, Qt.Key_Up, Qt.Key_PageUp, Qt.Key_Backspace, Qt.Key_P):
            self.go(self.pno - 1)
        elif k == Qt.Key_Home:
            self.go(0)
        elif k == Qt.Key_End:
            self.go(self.doc.page_count - 1)
        elif k in (Qt.Key_Escape, Qt.Key_Q, Qt.Key_F5):
            self.close()

    def link_at(self, pos):
        if not self.geom:
            return None
        x0, y0, z = self.geom
        pt = fitz.Point((pos.x() - x0) / z, (pos.y() - y0) / z)
        for l in self.doc[self.pno].get_links():
            if l["from"].contains(pt):
                return l
        return None

    def mouseMoveEvent(self, e):
        l = self.link_at(e.position())
        self.setCursor(Qt.PointingHandCursor if l else Qt.ArrowCursor)
        self.hide_timer.start(1500)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            l = self.link_at(e.position())
            if l and l.get("kind") == fitz.LINK_URI:
                QDesktopServices.openUrl(QUrl(l.get("uri", "")))
            elif l and l.get("page", -1) is not None and l.get("page", -1) >= 0:
                self.go(l["page"])
            else:
                self.go(self.pno + 1)
        elif e.button() == Qt.RightButton:
            self.go(self.pno - 1)

    def wheelEvent(self, e):
        self.go(self.pno + (1 if e.angleDelta().y() < 0 else -1))

    def closeEvent(self, e):
        self.viewer.go_to(self.pno)          # continue where the talk ended
        self.viewer.presentation = None
        self.viewer.win.activateWindow()
        super().closeEvent(e)


TOOL_HELP = {
    "view": "Drag to move the page. Click a link to follow it (◀ / Alt+Left goes back).<br>"
            "Click an annotation to select it: Del deletes it; a selected comment can be "
            "dragged elsewhere. Double-click a comment to edit it.",
    "select": "Drag over the text to select it, then Ctrl+C to copy.<br>"
              "Right-click the selection to copy or highlight it.",
    "comment": "<b>Simple comment:</b> drag a rectangle over white space and type.<br>"
               "<b>Comment with arrow:</b> first click on a word (a red dot appears), then "
               "drag the rectangle: the comment gets a box and an arrow to that word.<br>"
               "The text fills only the white parts of the rectangle and shrinks when needed.<br>"
               "Enter = new paragraph, Esc = finish.<br>"
               "<b>Existing comments:</b> click to select, drag to move, Del to delete, "
               "double-click or Enter to edit.",
    "highlight": "Drag over the text, letter by letter, to mark it.<br>"
                 "Styles (second toolbar row): highlight (H), underline (U), "
                 "strike out (X), wavy underline (W); Clear (E) removes the marks "
                 "from the text you drag over.<br>Keys 1-6 choose the color.",
    "draw": "Draw freely. Hold the mouse still for half a second to make the line straight.<br>"
            "<b>Erase</b> (E, second toolbar row): drag across drawings, or click one, to "
            "remove them; D or Pen goes back to drawing.",
}


HIGHLIGHT_COLORS = [("yellow", (1.0, 0.85, 0.1)), ("green", (0.45, 0.9, 0.35)),
                    ("blue", (0.45, 0.75, 1.0)), ("pink", (1.0, 0.55, 0.8)),
                    ("orange", (1.0, 0.6, 0.2)), ("red", (0.85, 0.1, 0.1))]
MARK_STYLES = [("highlight", "Highlight", "H"), ("underline", "Underline", "U"),
               ("strikeout", "Strike out", "X"), ("squiggly", "Wavy", "W"),
               ("clear", "Clear", "E")]
OPTION_HINTS = {
    "view": "Drag to move · click links · click an annotation to select it (Del deletes)",
    "select": "Drag over text, then Ctrl+C · Rectangle: only the text inside it (table "
              "columns; also Ctrl+drag) · right-click the selection for more",
    "comment": "Drag a rectangle and type · click a word first for an arrow · "
               "click a comment to select / move / delete it · right-click: Mark tool",
    "highlight": "Right-click: back to Comment",
    "draw": "Hold still for half a second to straighten the line · right-click: next color",
    "erase": "Drag across drawings, or click one, to remove it · right-click: back to Pen",
}


def _style_icon(style):
    pm = QPixmap(22, 16)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    f = QFont()
    f.setPixelSize(12)
    f.setBold(True)
    p.setFont(f)
    if style == "highlight":
        p.fillRect(QRectF(1, 2, 20, 12), QColor(255, 215, 30))
    p.setPen(QColor(150, 150, 150) if style == "clear" else QColor(30, 30, 30))
    p.drawText(QRectF(0, 0, 16 if style == "clear" else 22, 15), Qt.AlignCenter, "ab")
    pen = QPen(QColor(200, 20, 20), 1.4)
    p.setPen(pen)
    if style == "underline":
        p.drawLine(QPointF(3, 14), QPointF(19, 14))
    elif style == "strikeout":
        p.drawLine(QPointF(3, 8.5), QPointF(19, 8.5))
    elif style == "squiggly":
        p.drawPolyline(QPolygonF([QPointF(3 + 2 * k, 14 + (1.3 if k % 2 else -1.3))
                                  for k in range(9)]))
    elif style == "clear":                       # an eraser-like diagonal stroke
        p.setPen(QPen(QColor(200, 20, 20), 1.5))
        p.drawLine(QPointF(16.5, 6), QPointF(21, 10.5))
        p.drawLine(QPointF(21, 6), QPointF(16.5, 10.5))
    p.end()
    return QIcon(pm)


_ERASER = None


def _eraser_cursor():
    """A small ring: the eraser."""
    global _ERASER
    if _ERASER is None:
        pm = QPixmap(20, 20)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255), 3))
        p.drawEllipse(QRectF(4, 4, 12, 12))
        p.setPen(QPen(QColor(40, 40, 40), 1.3))
        p.drawEllipse(QRectF(4, 4, 12, 12))
        p.end()
        _ERASER = QCursor(pm, 10, 10)
    return _ERASER


def _swatch(rgb):
    """A flat rectangular color sample, so the option row stays thin."""
    pm = QPixmap(28, 12)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor(0, 0, 0, 70), 1))
    p.setBrush(QColor.fromRgbF(*rgb))
    p.drawRoundedRect(QRectF(0.5, 0.5, 27, 11), 2, 2)
    p.end()
    return QIcon(pm)


class MainWindow(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.dark = QSettings("Margo", "Margo").value("dark", False, type=bool)
        # one Viewer per open document, stacked; self.viewer is the visible one
        self.stack = QStackedWidget()
        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.sig_bar = QFrame()
        self.sig_bar.setStyleSheet("QFrame { background: #e8f3ea; border-bottom: 1px solid #b9d8c0; }"
                                   "QLabel { color: #1f4d2b; border: none; }")
        sl = QHBoxLayout(self.sig_bar)
        sl.setContentsMargins(10, 4, 6, 4)
        self.sig_label = QLabel()
        self.sig_label.setTextFormat(Qt.RichText)
        sl.addWidget(self.sig_label, 1)
        b = QPushButton("Details…")
        b.clicked.connect(self.show_signatures)
        sl.addWidget(b)
        b = QToolButton()
        b.setText("✕")
        b.setAutoRaise(True)
        b.setToolTip("Hide this message")
        b.clicked.connect(self.hide_sig_bar)
        sl.addWidget(b)
        self.sig_bar.hide()
        cl.addWidget(self.sig_bar)
        cl.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self.viewers = []
        self._viewer = None
        self.switch_to(self.new_viewer(), sync=False)
        V = lambda: self.viewer                     # the current viewer, at call time

        def action(label, keys, slot, bar=None, tip=None, menu=None, checkable=False):
            a = QAction(label, self)
            a.setCheckable(checkable)
            if keys:
                a.setShortcuts([QKeySequence(k) for k in keys])
                a.setToolTip("%s (%s)" % (tip or label, ", ".join(keys)))
            elif tip:
                a.setToolTip(tip)
            a.triggered.connect(slot)
            if bar is not None:
                bar.addAction(a)
            if menu is not None:
                menu.addAction(a)
            if bar is None and menu is None:
                self.addAction(a)                    # shortcut only
            return a

        # ------------------------------------------------ menus
        mb = self.menuBar()
        fm = mb.addMenu("&File")
        action("&Open…", ["Ctrl+O"], self.open_dialog, menu=fm)
        self.recent_menu = fm.addMenu("Open &Recent")
        self.recent_menu.aboutToShow.connect(self.fill_recent_menu)
        action("&Close", ["Ctrl+W"], self.close_document, menu=fm)
        fm.addSeparator()
        action("&Save", ["Ctrl+S"], lambda: V().save(), menu=fm)
        action("Save &As…", ["Ctrl+Shift+S"], lambda: V().save_as(), menu=fm)
        action("Save C&lean Copy…", [], self.save_clean_copy, menu=fm,
               tip="Save a copy without comments, marks and/or drawings")
        fm.addSeparator()
        action("&Print…", ["Ctrl+P"], self.print_document, menu=fm)
        action("Digital Si&gnatures…", [], self.show_signatures, menu=fm)
        fm.addSeparator()
        action("&Quit", ["Ctrl+Q"], self.close, menu=fm)

        vm = mb.addMenu("&View")
        self.act_facing = action("&Facing pages", ["F"],
                                 lambda: V().set_facing(self.act_facing.isChecked()),
                                 menu=vm, checkable=True)
        action("&Presentation", ["F5"], lambda: V().present(), menu=vm,
               tip="Full screen, one page at a time; Esc leaves")
        self.act_dark = action("&Dark mode", [], lambda: self.set_dark(self.act_dark.isChecked()),
                               menu=vm, checkable=True,
                               tip="Pages with light and dark swapped (the PDF does not change)")
        self.act_dark.setChecked(self.dark)
        self.act_comments = action("&Comments panel", ["F9"], lambda: self.toggle_comments(),
                                   menu=vm, checkable=True)
        vm.addSeparator()
        action("&Find…", ["Ctrl+F"], lambda: self.open_find(), menu=vm)
        action("&Go to page…", ["Ctrl+G"], lambda: V().go_to_page_dialog(), menu=vm)
        # zoom: toolbar buttons and keys only
        action("Zoom in", ["Ctrl++", "Ctrl+="], lambda: V().zoom_step(1))
        action("Zoom out", ["Ctrl+-"], lambda: V().zoom_step(-1))
        action("Fit width", ["Ctrl+0"], lambda: V().fit("width"))
        action("Fit width without white margins", ["Ctrl+9"], lambda: V().fit("content"))
        action("Fit page", ["Ctrl+8"], lambda: V().fit("page"))

        self.win_menu = mb.addMenu("&Window")
        self.win_menu.menuAction().setVisible(False)
        action("Next document", ["Ctrl+Tab", "Ctrl+PgDown"], lambda: self.cycle_document(1))
        action("Previous document", ["Ctrl+Shift+Tab", "Ctrl+PgUp"],
               lambda: self.cycle_document(-1))

        hm = mb.addMenu("&Help")
        action("&Quick reference", ["F1"], self.show_help, menu=hm)
        action("&Error log…", [], self.show_log, menu=hm,
               tip="Errors and freezes Margo has recorded (useful when reporting a problem)")
        about = action("&About Margo", [], self.show_about, menu=hm)
        about.setMenuRole(QAction.MenuRole.NoRole)

        # ------------------------------------------------ toolbar
        tb = self.addToolBar("Tools")
        tb.setMovable(False)
        self.act_back = action("◀", ["Alt+Left"], lambda: V().go_back(), bar=tb, tip="Back")
        self.act_fwd = action("▶", ["Alt+Right"], lambda: V().go_forward(), bar=tb,
                              tip="Forward")
        tb.addSeparator()
        group = QActionGroup(self)
        self.tool_actions = {}
        group.setExclusionPolicy(QActionGroup.ExclusionPolicy.ExclusiveOptional)
        for tool, key, label in (("select", "S", "Select"), ("comment", "C", "Comment"),
                                 ("highlight", None, "Mark"), ("draw", "D", "Draw")):
            a = QAction(label, self, checkable=True)
            if key:
                a.setShortcut(QKeySequence(key))
                a.setToolTip("<b>%s (%s)</b><br>%s" % (label, key, TOOL_HELP[tool]))
            else:
                a.setToolTip("<b>%s</b><br>%s" % (label, TOOL_HELP[tool]))
            a.triggered.connect(lambda on=False, t=tool: self.tool_triggered(t, on))
            group.addAction(a)
            tb.addAction(a)
            self.tool_actions[tool] = a
        action("View mode", ["V"], lambda: V().set_tool("view"))
        tb.addSeparator()
        action("Undo", ["Ctrl+Z"], lambda: V().undo_last(), bar=tb)
        tb.addSeparator()
        self.act_zout = QAction("−", self)
        self.act_zout.triggered.connect(lambda: V().zoom_step(-1))
        tb.addAction(self.act_zout)
        self.zoom_btn = QToolButton()
        self.zoom_btn.setAutoRaise(True)
        self.zoom_btn.setPopupMode(QToolButton.InstantPopup)
        zm = QMenu(self.zoom_btn)
        for pc in (50, 75, 100, 125, 150, 200, 300, 400):
            zm.addAction("%d%%" % pc, lambda pc=pc: V().set_percent(pc))
        zm.addSeparator()
        zm.addAction("Fit width", lambda: V().fit("width"))
        zm.addAction("Fit width without white margins", lambda: V().fit("content"))
        zm.addAction("Fit page", lambda: V().fit("page"))
        self.zoom_btn.setMenu(zm)
        tb.addWidget(self.zoom_btn)
        self.act_zin = QAction("+", self)
        self.act_zin.triggered.connect(lambda: V().zoom_step(1))
        tb.addAction(self.act_zin)
        a = QAction("Fit", self)
        a.setToolTip("<b>Fit</b>, three steps: width (Ctrl+0) → width without the white "
                     "margins → whole page")
        a.triggered.connect(lambda: V().fit_cycle())
        tb.addAction(a)
        self.counter = QToolButton()
        self.counter.setAutoRaise(True)
        self.counter.setToolTip("Go to page (Ctrl+G)")
        self.counter.clicked.connect(lambda: V().go_to_page_dialog())
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        tb.addWidget(self.counter)

        # second row: options of the current tool
        self.addToolBarBreak()
        ob = self.addToolBar("Options")
        ob.setMovable(False)
        ob.setIconSize(QSize(28, 12))
        self.selmode_actions = {}
        mgroup = QActionGroup(self)
        for mode, label, tip in (
                ("flow", "Text", "Select running text, line by line"),
                ("rect", "Rectangle", "Select only the text inside a rectangle "
                                      "(table columns); also Ctrl+drag")):
            a = QAction(label, self, checkable=True)
            a.setToolTip(tip)
            a.triggered.connect(lambda _=False, m=mode: self.set_sel_mode(m))
            mgroup.addAction(a)
            ob.addAction(a)
            self.selmode_actions[mode] = a
        self.selmode_sep = ob.addSeparator()
        self.style_actions = {}
        sgroup = QActionGroup(self)
        for st, label, key in MARK_STYLES:
            a = QAction(_style_icon(st), label, self, checkable=True)
            a.setToolTip("%s (%s)" % (label, key))
            # hidden toolbar actions lose their shortcuts, so keys live on the window
            action(label, [key], lambda _=False, st=st: V().set_mark_style(st))
            a.triggered.connect(lambda _=False, st=st: V().set_mark_style(st))
            sgroup.addAction(a)
            ob.addAction(a)
            self.style_actions[st] = a
        self.style_sep = ob.addSeparator()
        self.drawmode_actions = {}
        dgroup = QActionGroup(self)
        for mode, label, tip in (("pen", "Pen", "Draw (D)"),
                                 ("erase", "Erase", "Erase drawings: drag across them or "
                                                    "click one (E)")):
            a = QAction(label, self, checkable=True)
            a.setToolTip(tip)
            a.triggered.connect(lambda _=False, m=mode: V().set_draw_mode(m))
            dgroup.addAction(a)
            ob.addAction(a)
            self.drawmode_actions[mode] = a
        self.drawmode_sep = ob.addSeparator()
        self.color_actions = []
        cgroup = QActionGroup(self)
        for i, (name, rgb) in enumerate(HIGHLIGHT_COLORS):
            a = QAction(_swatch(rgb), "%s (%d)" % (name, i + 1), self, checkable=True)
            action(name, [str(i + 1)], lambda _=False, i=i: V().set_hl_color(i))
            a.triggered.connect(lambda _=False, i=i: V().set_hl_color(i))
            cgroup.addAction(a)
            ob.addAction(a)
            self.color_actions.append(a)
        self.color_sep = ob.addSeparator()
        self.comment_color_actions = []
        ccgroup = QActionGroup(self)
        for i, (name, rgb) in enumerate(COMMENT_COLORS):
            a = QAction(_swatch(rgb), "%s comments (%d)" % (name, i + 1), self, checkable=True)
            a.setToolTip("%s comments (%d)%s" % (name.capitalize(), i + 1,
                                                 " — the default" if i == 0 else ""))
            a.triggered.connect(lambda _=False, i=i: V().set_comment_color(i))
            ccgroup.addAction(a)
            ob.addAction(a)
            self.comment_color_actions.append(a)
        self.option_hint = QLabel()
        self.option_hint.setStyleSheet("color: palette(mid); padding-left: 6px")
        ob.addWidget(self.option_hint)
        self.sync_options()

        self.build_comments_panel()
        self.build_find_bar()
        action("Find next", ["F3"], lambda: self.find_step(1))
        action("Find previous", ["Shift+F3"], lambda: self.find_step(-1))
        self.save_label = QLabel()
        self.statusBar().addPermanentWidget(self.save_label)
        self.resize(1000, 1150)
        self.update_title()
        self.update_nav()
        if path:
            QTimer.singleShot(0, lambda: self.open_path(path))

    def update_title(self):
        v = self.viewer
        name = os.path.basename(v.path) if v.path else "Margo"
        dirty = bool(v.path and v.dirty)
        n = len(self.open_viewers()) if hasattr(self, "viewers") else 0
        if not v.path:
            self.setWindowTitle("Margo")
        else:
            self.setWindowTitle("%s%s%s — Margo" % (name, " *" if dirty else "",
                                                     "  (%d documents)" % n if n > 1 else ""))
        if hasattr(self, "win_menu"):
            self.rebuild_window_menu()
        if not v.path:
            self.save_label.setText("")
        elif dirty:
            self.save_label.setText("<span style='color:#b04040'>● unsaved</span>")
        else:
            self.save_label.setText("<span style='color:#808080'>saved</span>")

    # ---------------------------------------------------- help
    def show_about(self, *_):
        try:
            self._show_about()
        except Exception as ex:                   # never fail silently
            import traceback
            traceback.print_exc()
            QMessageBox.information(self, "About Margo",
                                    "Margo %s\n\n(details unavailable: %s)" % (VERSION, ex))

    def _show_about(self):
        try:
            from PySide6.QtCore import qVersion
            qt = qVersion()
        except Exception:
            qt = "?"
        repo = ('<p><a href="%s">%s</a></p>' % (REPO_URL, REPO_URL)) if REPO_URL else ""
        box = QMessageBox(self)
        box.setWindowTitle("About Margo")
        box.setIconPixmap(app_icon().pixmap(96, 96))
        box.setTextFormat(Qt.RichText)
        box.setText(
            "<h3>Margo %s</h3>"
            "<p>A PDF reader and annotator made for people who read, annotate and "
            "comment scientific papers: comments that flow into the white space of "
            "the page, with arrows to the text they refer to; highlights, underlining "
            "and strike-outs letter by letter; drawing; a searchable list of comments; "
            "automatic reload of PDFs produced by LaTeX.</p>"
            "<p>Annotations are saved as standard PDF annotations, so they can be read "
            "by Okular, Evince, Acrobat and other readers.</p>"
            "<p><b>Built on</b>: Python %s · Qt %s via PySide6 %s (LGPL) · "
            "MuPDF via PyMuPDF %s (AGPL, Artifex) · NumPy %s (BSD) · pyHanko %s (MIT).</p>"
            "<p>Margo is <b>free software</b>, released under the GNU Affero General "
            "Public License, version 3 or later, and comes with no warranty.</p>"
            "<p>Vibe-coded by <b>Roberto Zamparelli</b> with <b>Claude Opus 5.5</b> "
            "(Anthropic), 2026.</p>%s"
            % (VERSION, sys.version.split()[0], qt, _pkg_version("PySide6"),
               _pkg_version("pymupdf", fitz), _pkg_version("numpy", np),
               _pkg_version("pyhanko"), repo))
        box.exec()

    def show_log(self, *_):
        p = log_path()
        if not os.path.exists(p) or os.path.getsize(p) == 0:
            QMessageBox.information(self, "Error log", "No errors recorded.\n\n(%s)" % p)
            return
        with open(p, encoding="utf-8", errors="replace") as f:
            text = f.read()[-20000:]
        box = QMessageBox(self)
        box.setWindowTitle("Margo — error log")
        box.setText("Recorded errors and freezes. The file is:<br><tt>%s</tt>" % p)
        box.setDetailedText(text)
        b_copy = box.addButton("Copy to clipboard", QMessageBox.ActionRole)
        b_open = box.addButton("Open folder", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is b_copy:
            QGuiApplication.clipboard().setText(text)
        elif box.clickedButton() is b_open:
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(p)))

    def show_help(self, *_):
        box = QMessageBox(self)
        box.setWindowTitle("Margo — quick reference")
        box.setText("Margo %s — quick reference" % VERSION)
        box.setInformativeText("<pre style='font-size:9pt'>%s</pre>"
                               % (__doc__.strip().split("\n", 2)[-1]
                                  .replace("&", "&amp;").replace("<", "&lt;")))
        box.exec()

    # ---------------------------------------------------- find bar
    def build_find_bar(self):
        fb = QToolBar("Find", self)
        fb.setMovable(False)
        self.addToolBar(Qt.BottomToolBarArea, fb)
        fb.addWidget(QLabel(" Find: "))
        self.f_edit = QLineEdit()
        self.f_edit.setPlaceholderText("text to search (Enter = next, Shift+Enter = previous)")
        self.f_edit.setClearButtonEnabled(True)
        self.f_edit.setMaximumWidth(360)
        self.f_edit.returnPressed.connect(lambda: self.find_step(1))
        self.f_edit.installEventFilter(self)
        fb.addWidget(self.f_edit)
        self.f_case = QAction("Aa", self, checkable=True)
        self.f_case.setToolTip("Match case")
        self.f_word = QAction("“w”", self, checkable=True)
        self.f_word.setToolTip("Whole words only")
        for opt in (self.f_case, self.f_word):
            opt.toggled.connect(lambda _=False: self.find_refresh())
            fb.addAction(opt)
        a = fb.addAction("▲", lambda: self.find_step(-1))
        a.setToolTip("Previous match (Shift+Enter, Shift+F3)")
        a = fb.addAction("▼", lambda: self.find_step(1))
        a.setToolTip("Next match (Enter, F3)")
        self.f_count = QLabel("")
        self.f_count.setStyleSheet("color: palette(mid); padding: 0 8px")
        self.f_count.setMinimumWidth(110)
        fb.addWidget(self.f_count)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        fb.addWidget(spacer)
        a = fb.addAction("✕", self.close_find)
        a.setToolTip("Close (Esc)")
        fb.hide()
        self.find_bar = fb

    def eventFilter(self, obj, e):
        if obj is getattr(self, "f_edit", None) and e.type() == QEvent.KeyPress:
            if e.key() in (Qt.Key_Return, Qt.Key_Enter) and e.modifiers() & Qt.ShiftModifier:
                self.find_step(-1)
                return True
            if e.key() == Qt.Key_Escape:
                self.close_find()
                return True
        return super().eventFilter(obj, e)

    def open_find(self):
        v = self.viewer
        if v.text_sel:                        # search for the selected text
            self.f_edit.setText(v.selected_text().split("\n")[0][:80])
        self.find_bar.show()
        self.f_edit.setFocus()
        self.f_edit.selectAll()

    def find_step(self, direction):
        if not self.find_bar.isVisible():
            self.open_find()
            if not self.f_edit.text().strip():
                return
        q = self.f_edit.text()
        if not q.strip():
            self.viewer.clear_find()
            self.f_count.setText("")
            return
        n, total = self.viewer.find(q, direction, self.f_case.isChecked(),
                                    self.f_word.isChecked())
        self.f_count.setText("%d of %d" % (n, total) if total else "not found")
        if not total:
            QApplication.beep()

    def find_refresh(self):
        """Options changed: search again from here."""
        if self.f_edit.text().strip():
            self.find_step(1)

    def close_find(self):
        self.find_bar.hide()
        self.viewer.clear_find()
        self.f_count.setText("")
        if self.viewer.pages:
            self.viewer.pages[self.viewer.current_page()].setFocus()

    # ---------------------------------------------------- comments panel
    def build_comments_panel(self):
        dock = QDockWidget("Comments", self)
        dock.setObjectName("comments")
        dock.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(4, 4, 4, 4)
        self.c_search = QLineEdit()
        self.c_search.setPlaceholderText("Search in comments…")
        self.c_search.setClearButtonEnabled(True)
        self.c_search.textChanged.connect(self.filter_comments)
        self.c_list = QListWidget()
        self.c_list.setWordWrap(True)
        self.c_list.setToolTip("Click: edit the text below · Double-click: go to the comment")
        self.c_list.currentItemChanged.connect(self.comment_picked)
        self.c_list.itemDoubleClicked.connect(self.comment_goto)
        self.c_info = QLabel("Click a comment to edit it; double-click to see it in the text.")
        self.c_info.setWordWrap(True)
        self.c_edit = QPlainTextEdit()
        self.c_edit.setMaximumHeight(140)
        self.c_edit.setEnabled(False)
        self.c_apply = QPushButton("Apply (Ctrl+Enter)")
        self.c_apply.setEnabled(False)
        self.c_apply.clicked.connect(self.comment_apply)
        sc = QShortcut(QKeySequence("Ctrl+Return"), self.c_edit)
        sc.activated.connect(self.comment_apply)
        for wdg in (self.c_search, self.c_list, self.c_info, self.c_edit, self.c_apply):
            lay.addWidget(wdg)
        lay.setStretch(1, 1)
        dock.setWidget(box)
        dock.visibilityChanged.connect(self._dock_visible)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        dock.hide()
        self.c_dock = dock

    def toggle_comments(self):
        self.c_dock.setVisible(not self.c_dock.isVisible())
        if self.c_dock.isVisible():
            self.c_search.setFocus()

    def _dock_visible(self, vis):
        self.act_comments.setChecked(vis)
        if vis:
            self.refresh_comments()

    def refresh_comments(self, keep=None):
        if not hasattr(self, "c_list") or not self.c_dock.isVisible():
            return
        cur = self.c_list.currentItem()
        keep = keep or (cur.data(Qt.UserRole)[1] if cur else None)
        self.c_list.blockSignals(True)
        self.c_list.clear()
        select = None
        for pno, xref, text, rect, editable in self.viewer.all_comments():
            one = " ".join(text.split())
            it = QListWidgetItem("p. %d   %s" % (pno + 1, one if len(one) < 160 else one[:157] + "…"))
            it.setData(Qt.UserRole, (pno, xref, tuple(rect), editable, text))
            if not editable:
                it.setForeground(QColor(120, 120, 120))
                it.setToolTip("Annotation made by another program (read only)")
            self.c_list.addItem(it)
            if xref == keep:
                select = it
        self.c_list.blockSignals(False)
        self.filter_comments()
        if select is not None:
            self.c_list.setCurrentItem(select)
        else:
            self.comment_picked(None)

    def filter_comments(self):
        q = self.c_search.text().strip().lower()
        for i in range(self.c_list.count()):
            it = self.c_list.item(i)
            it.setHidden(bool(q) and q not in it.data(Qt.UserRole)[4].lower())

    def comment_picked(self, item, _prev=None):
        if item is None:
            self.c_edit.setPlainText("")
            self.c_edit.setEnabled(False)
            self.c_apply.setEnabled(False)
            self.c_info.setText("Click a comment to edit it; double-click to see it in the text.")
            return
        pno, xref, rect, editable, text = item.data(Qt.UserRole)
        self.c_edit.setPlainText(text)
        self.c_edit.setEnabled(editable)
        self.c_apply.setEnabled(editable)
        self.c_info.setText("Comment on page %d%s" % (
            pno + 1, "" if editable else " (made by another program: read only)"))

    def comment_goto(self, item):
        pno, xref, rect, _, _ = item.data(Qt.UserRole)
        self.viewer.show_comment(pno, xref, fitz.Rect(rect))

    def comment_apply(self):
        it = self.c_list.currentItem()
        if not it or not self.c_apply.isEnabled():
            return
        pno, xref, rect, editable, text = it.data(Qt.UserRole)
        new_text = self.c_edit.toPlainText()
        if new_text == text:
            return
        bad = [c for c in new_text if c != "\n" and not encodable(c)]
        if bad:
            QMessageBox.information(self, "Comment", "These characters are not supported yet: "
                                    + " ".join(sorted(set(bad))))
            return
        self.viewer.commit_comment()
        new = self.viewer.rewrite_comment(pno, xref, text=new_text)
        if new:
            self.viewer.status("Comment updated.")
            self.refresh_comments(keep=new)

    def tool_triggered(self, tool, on):
        v = self.viewer
        if not on and tool == "draw" and v.draw_mode == "erase":   # D with the eraser: pen
            self.tool_actions["draw"].setChecked(True)
            v.set_draw_mode("pen")
            return
        v.set_tool(tool if on else "view")

    def set_sel_mode(self, mode):
        self.viewer.sel_rect_mode = (mode == "rect")
        self.sync_options()

    def show_tool(self, tool):
        """Check the toolbar button of the tool (none in view mode)."""
        for t, a in self.tool_actions.items():
            a.setChecked(t == tool)

    def sync_options(self):
        """Show the second toolbar row's options for the current tool."""
        v = self.viewer
        t = v.tool
        for mode, a in self.selmode_actions.items():
            a.setVisible(t == "select")
            a.setChecked((mode == "rect") == v.sel_rect_mode)
        self.selmode_sep.setVisible(t == "select")
        for st, a in self.style_actions.items():
            a.setVisible(t == "highlight")
            a.setChecked(st == v.mark_style)
        self.style_sep.setVisible(t == "highlight")
        for m, a in self.drawmode_actions.items():
            a.setVisible(t == "draw")
            a.setChecked(m == v.draw_mode)
        self.drawmode_sep.setVisible(t == "draw")
        ctx = v.color_context()
        colors = ((t == "draw" and v.draw_mode == "pen")
                  or (t == "highlight" and v.mark_style != "clear"))
        for i, a in enumerate(self.color_actions):
            a.setVisible(colors)
            a.setChecked(i == v.colors[ctx])
        self.color_sep.setVisible(colors)
        for i, a in enumerate(self.comment_color_actions):
            a.setVisible(t == "comment")
            a.setChecked(i == v.colors.get("comment", 0))
        self.option_hint.setText(OPTION_HINTS["erase"] if t == "draw" and v.draw_mode == "erase"
                                 else OPTION_HINTS.get(t, ""))

    def update_zoom(self):
        if not hasattr(self, "zoom_btn"):
            return
        pc = self.viewer.percent()
        self.zoom_btn.setText("%d%%" % round(pc))
        self.zoom_btn.setToolTip("Zoom: %d%% of the printed size — click for presets" % round(pc))
        self.act_zin.setToolTip("Zoom in (Ctrl++, Ctrl+wheel) — now %d%%" % round(pc))
        self.act_zout.setToolTip("Zoom out (Ctrl+-, Ctrl+wheel) — now %d%%" % round(pc))
        self.statusBar().showMessage("Zoom %d%%" % round(pc), 1500)

    def update_counter(self):
        v = self.viewer
        if not hasattr(self, "counter"):
            return
        if v.doc:
            self.counter.setText("%d / %d" % (v.current_page() + 1, len(v.pages)))
        else:
            self.counter.setText("")

    def update_nav(self):
        self.act_back.setEnabled(bool(self.viewer.back))
        self.act_fwd.setEnabled(bool(self.viewer.fwd))

    # ---------------------------------------------------- several documents
    @property
    def viewer(self):
        return self._viewer

    def set_dark(self, dark):
        self.dark = dark
        QSettings("Margo", "Margo").setValue("dark", dark)
        for v in self.viewers:
            v.set_dark(dark)

    def new_viewer(self):
        v = Viewer(self)
        cur = self._viewer
        if cur is not None:                   # same tool and colors as the current one
            v.tool, v.mark_style, v.colors = cur.tool, cur.mark_style, dict(cur.colors)
        self.stack.addWidget(v)
        self.viewers.append(v)
        return v

    def switch_to(self, v, sync=True):
        old = self._viewer
        if old is not None and old is not v:
            old.commit_comment()
            old.clear_text_sel()
            # the tools are the same for all documents
            v.tool, v.mark_style, v.colors = old.tool, old.mark_style, dict(old.colors)
            v.sel_rect_mode = old.sel_rect_mode
        self._viewer = v
        self.stack.setCurrentWidget(v)
        if not sync:
            return
        self.show_tool(v.tool)
        for w in v.pages:
            w.setCursor(v.CURSORS[v.tool])
        self.act_facing.setChecked(v.facing)
        self.sync_options()
        self.update_title()
        self.update_zoom()
        self.update_counter()
        self.update_nav()
        self.refresh_comments()
        if hasattr(self, "f_count"):
            self.f_count.setText("")
        self.rebuild_window_menu()
        self.update_sig_bar()
        if v.pages:
            v.pages[v.current_page()].setFocus()

    # ---------------------------------------------------- signatures
    def update_sig_bar(self):
        v = self.viewer
        sigs = v.signatures if v is not None else []
        if not sigs or getattr(v, "sig_bar_hidden", False):
            self.sig_bar.hide()
            return
        last = sigs[-1]
        who = last["name"] or "an unnamed signer"
        if len(sigs) == 1:
            text = "Digitally signed by <b>%s</b>" % who
        else:
            text = "Digitally signed (%d signatures; the last by <b>%s</b>)" % (len(sigs), who)
        if last["date"]:
            text += " on %s" % last["date"]
        if last["reason"]:
            text += " — %s" % last["reason"]
        if any(sg["certified"] == 1 for sg in sigs):
            text += " · certified: no changes allowed"
        good = "#1f4d2b", "#e8f3ea", "#b9d8c0"
        bad = "#7a1f1f", "#fbeaea", "#e3b5b5"
        colors = good
        if v.verify == "running":
            text += " <span style='color:#5f7f66'>· checking the signature…</span>"
        elif v.verify is None:
            if last["changed_after"]:
                text += " · the file has been changed since"
            text += (" <span style='color:#5f7f66'>(not verified: the pyHanko library "
                     "is not installed)</span>")
        else:
            checks = [verdict(sg.get("check"), sg["certified"]) for sg in sigs]
            levels = [lv for lv, _ in checks]
            if "bad" in levels:
                colors = bad
                n_bad = levels.count("bad")
                first = [t for lv, t in checks if lv == "bad"][0]
                text += " · <b>✗ %s</b>" % (first if len(sigs) == 1 else
                                            "%d of %d signatures not valid" % (n_bad, len(sigs)))
            elif "warn" in levels:
                colors = ("#6b4e00", "#fdf4dc", "#e6d39a")
                text += " · <b>⚠ %s</b>" % [t for lv, t in checks if lv == "warn"][-1]
            else:
                text += " · <b>✓ %s</b>" % checks[-1][1]
            text += " <span style='color:#777'>(signer's identity not checked)</span>"
        self.sig_bar.setStyleSheet(
            "QFrame { background: %s; border-bottom: 1px solid %s; }"
            "QLabel { color: %s; border: none; }" % (colors[1], colors[2], colors[0]))
        self.sig_label.setText(text)
        self.sig_bar.show()

    def hide_sig_bar(self):
        self.viewer.sig_bar_hidden = True
        self.sig_bar.hide()

    def show_signatures(self):
        v = self.viewer
        if not v.signatures:
            QMessageBox.information(self, "Signatures", "This document is not digitally signed.")
            return
        esc = lambda t: (t or "").replace("&", "&amp;").replace("<", "&lt;")
        parts = []
        for i, sg in enumerate(v.signatures, 1):
            rows = [("Signed by", sg["name"] or "(not stated; it is in the certificate)"),
                    ("Date", sg["date"]), ("Reason", sg["reason"]),
                    ("Location", sg["location"]), ("Contact", sg["contact"]),
                    ("Type", sg["kind"]),
                    ("Where", ("page %d" % (sg["page"] + 1)) if sg["page"] is not None
                     and sg["rect"] is not None else "not visible on the pages")]
            if sg["certified"] is not None:
                rows.append(("Certification", {1: "no changes allowed",
                                               2: "form filling and signing allowed",
                                               3: "form filling, signing and annotations allowed"}
                             .get(sg["certified"], "yes")))
            lv, txt = verdict(sg.get("check"), sg["certified"]) \
                if v.verify not in (None, "running") \
                else (None, "checking…" if v.verify == "running"
                      else "not verified (pyHanko not installed)")
            rows.append(("Verification", {"ok": "✓ ", "warn": "⚠ ", "bad": "✗ "}.get(lv, "") + txt))
            if sg["covers_all"]:
                rows.append(("Coverage", "the whole file as it is now"))
            elif sg["changed_after"]:
                rows.append(("Coverage", "the file has been changed after this signature "
                                         "(e.g. annotations or later signatures added)"))
            parts.append("<p><b>Signature %d</b>%s</p><table>%s</table>" % (
                i, (" — field “%s”" % esc(sg["field"])) if sg["field"] else "",
                "".join("<tr><td style='padding-right:12px;color:#666'>%s</td><td>%s</td></tr>"
                        % (k, esc(val)) for k, val in rows if val)))
        box = QMessageBox(self)
        box.setWindowTitle("Digital signatures — %s" % os.path.basename(v.path))
        box.setTextFormat(Qt.RichText)
        box.setText("".join(parts) +
                    "<p style='color:#666'>Verification checks that the signed content is "
                    "intact and that each signature matches its certificate, and what "
                    "changed afterwards. It does not check whether the signer's certificate "
                    "comes from a trusted authority (who the signer really is).</p>")
        box.exec()

    def open_viewers(self):
        return [v for v in self.viewers if v.doc is not None]

    def rebuild_window_menu(self):
        m = self.win_menu
        m.clear()
        docs = self.open_viewers()
        for i, v in enumerate(docs):
            a = m.addAction("%s%s" % (os.path.basename(v.path), " *" if v.dirty else ""))
            a.setCheckable(True)
            a.setChecked(v is self.viewer)
            a.setToolTip(v.path)
            a.triggered.connect(lambda _=False, v=v: self.switch_to(v))
        m.addSeparator()
        m.addAction("Next document\tCtrl+Tab", lambda: self.cycle_document(1))
        m.addAction("Previous document\tCtrl+Shift+Tab", lambda: self.cycle_document(-1))
        m.menuAction().setVisible(len(docs) >= 2)

    def cycle_document(self, step):
        docs = self.open_viewers()
        if len(docs) < 2 or self.viewer not in docs:
            return
        self.switch_to(docs[(docs.index(self.viewer) + step) % len(docs)])

    def open_path(self, path):
        """Open a PDF in its own view (or switch to it if it is already open)."""
        ap = os.path.abspath(path)
        for v in self.viewers:
            if v.path == ap and v.doc is not None:
                self.switch_to(v)
                return
        prev = self.viewer
        v = prev if prev.doc is None else self.new_viewer()
        self.switch_to(v, sync=False)
        try:
            v.load(path)
        except Exception as ex:
            if v is not prev:
                self.discard_viewer(v)
            self.switch_to(prev)
            QMessageBox.critical(self, "Cannot open", "%s\n\n%s" % (path, ex))
            return
        self.switch_to(v)
        self.update_sig_bar()
        self.add_recent(ap)
        opts, self.startup = getattr(self, "startup", None), None
        if opts is not None and v.doc:
            QTimer.singleShot(150, lambda: self.apply_startup(opts))   # after fit width

    def discard_viewer(self, v):
        if v.presentation:
            v.presentation.close()
        if v.doc is not None:
            v.doc.close()
            v.doc = None
        v.poll.stop()
        self.stack.removeWidget(v)
        self.viewers.remove(v)
        v.deleteLater()

    def close_document(self):
        v = self.viewer
        if v.doc is None:
            return
        if not self.maybe_save(v):
            return
        docs = self.open_viewers()
        i = docs.index(v)
        others = [d for d in docs if d is not v]
        if others:
            nxt = others[min(i, len(others) - 1)]
        else:
            nxt = self.new_viewer()              # keep an empty view
        self.switch_to(nxt)
        self.discard_viewer(v)
        self.rebuild_window_menu()
        self.update_title()

    # ---------------------------------------------------- recent files
    def add_recent(self, path):
        st = QSettings("Margo", "Margo")
        rec = [p for p in (st.value("recent", []) or []) if p != path]
        st.setValue("recent", ([path] + rec)[:12])

    def fill_recent_menu(self):
        m = self.recent_menu
        m.clear()
        rec = [p for p in (QSettings("Margo", "Margo").value("recent", []) or [])
               if os.path.exists(p)]
        if not rec:
            a = m.addAction("(none)")
            a.setEnabled(False)
            return
        for p in rec:
            a = m.addAction(os.path.basename(p), lambda p=p: self.open_path(p))
            a.setToolTip(p)
        m.addSeparator()
        m.addAction("Clear list", lambda: QSettings("Margo", "Margo").setValue("recent", []))

    # ---------------------------------------------------- clean copy
    CLEAN_GROUPS = [
        ("comments", "Comments and notes (with their arrows)",
         {"FreeText", "Text", "Caret", "FileAttachment", "Sound"}),
        ("marks", "Highlights, underlines, strike-outs, wavy lines",
         {"Highlight", "Underline", "StrikeOut", "Squiggly"}),
        ("drawings", "Drawings, lines, shapes and stamps",
         {"Ink", "Line", "PolyLine", "Polygon", "Square", "Circle", "Stamp", "Redact"}),
    ]

    def save_clean_copy(self):
        """Save a copy of the document without (some of) its annotations;
        links and form fields are kept, the open document is not changed."""
        v = self.viewer
        if v.doc is None:
            return
        v.commit_comment()
        dlg = QDialog(self)
        dlg.setWindowTitle("Save clean copy")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("Save a copy of <b>%s</b> without:" % os.path.basename(v.path)))
        boxes = {}
        for key, label, _ in self.CLEAN_GROUPS:
            cb = QCheckBox(label)
            cb.setChecked(True)
            lay.addWidget(cb)
            boxes[key] = cb
        note = QLabel("Links and form fields are kept. The open document is not changed."
                      + ("\nThis PDF is digitally signed: the signatures will not be valid "
                         "in the copy." if v.signatures else ""))
        note.setStyleSheet("color: palette(mid)")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() != QDialog.Accepted:
            return
        kinds = set()
        for key, _, types in self.CLEAN_GROUPS:
            if boxes[key].isChecked():
                kinds |= types
        if not kinds:
            return
        base, ext = os.path.splitext(v.path)
        new, _ = QFileDialog.getSaveFileName(self, "Save clean copy", base + "-clean" + ext,
                                             "PDF files (*.pdf)")
        if not new:
            return
        if not new.lower().endswith(".pdf"):
            new += ".pdf"
        if os.path.abspath(new) == v.path:
            QMessageBox.warning(self, "Save clean copy",
                                "Choose a different name: the clean copy cannot replace "
                                "the document that is open.")
            return
        try:
            n = clean_copy(v.doc, new, kinds)
        except Exception as ex:
            QMessageBox.critical(self, "Save clean copy", str(ex))
            return
        self.statusBar().showMessage("Clean copy saved as %s (%d annotation%s removed)."
                                     % (os.path.basename(new), n, "" if n == 1 else "s"), 6000)

    # ---------------------------------------------------- printing
    def print_document(self):
        v = self.viewer
        if v.doc is None:
            return
        v.commit_comment()
        doc = v.doc
        n = doc.page_count
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setDocName(os.path.basename(v.path))
        r0 = doc[0].rect
        printer.setPageOrientation(QPageLayout.Landscape if r0.width > r0.height
                                   else QPageLayout.Portrait)
        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle("Print %s" % os.path.basename(v.path))
        dlg.setMinMax(1, n)
        dlg.setOption(QAbstractPrintDialog.PrintDialogOption.PrintCurrentPage, True)
        dlg.setOption(QAbstractPrintDialog.PrintDialogOption.PrintPageRange, True)
        if dlg.exec() != QPrintDialog.DialogCode.Accepted:
            return
        rng = printer.printRange()
        if rng == QPrinter.PrintRange.PageRange:
            pages = list(range(max(1, printer.fromPage()) - 1, min(n, printer.toPage())))
        elif rng == QPrinter.PrintRange.CurrentPage:
            pages = [v.current_page()]
        else:
            pages = list(range(n))
        dpi = min(printer.resolution(), 300)
        painter = QPainter()
        if not painter.begin(printer):
            QMessageBox.critical(self, "Print", "Could not start printing.")
            return
        prog = QProgressDialog("Printing…", "Cancel", 0, len(pages), self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(500)
        try:
            for k, pno in enumerate(pages):
                if prog.wasCanceled():
                    printer.abort()
                    break
                prog.setValue(k)
                QApplication.processEvents()
                if k:
                    printer.newPage()
                pix = doc[pno].get_pixmap(dpi=dpi, alpha=False)     # with annotations
                img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                             QImage.Format_RGB888).copy()
                area = painter.viewport()
                sc = min(area.width() / img.width(), area.height() / img.height())
                w, h = img.width() * sc, img.height() * sc
                painter.drawImage(QRectF((area.width() - w) / 2, (area.height() - h) / 2, w, h),
                                  img)
        finally:
            painter.end()
            prog.setValue(len(pages))
        self.statusBar().showMessage("Sent %d page(s) to the printer." % len(pages), 4000)

    def apply_startup(self, opts):
        """Command line options: facing pages, zoom, page, search, presentation."""
        v = self.viewer
        if opts.facing:
            self.act_facing.setChecked(True)
            v.set_facing(True)
        if opts.zoom:
            v.set_percent(max(10, min(800, opts.zoom)))
        if opts.page:
            n = max(1, min(len(v.pages), opts.page))
            v.go_to(n - 1)
            v.back.clear()                    # nothing to go back to yet
            self.update_nav()
        if opts.find:
            self.find_bar.show()
            self.f_edit.setText(opts.find)
            self.find_step(1)
        if opts.present:
            QTimer.singleShot(100, v.present)

    def open_dialog(self):
        start = os.path.dirname(self.viewer.path) if self.viewer.path else os.getcwd()
        paths, _ = QFileDialog.getOpenFileNames(self, "Open PDF", start, "PDF files (*.pdf)")
        for p in paths:
            self.open_path(p)

    def maybe_save(self, v=None):
        v = v or self.viewer
        if v.session and v.session.text:
            v.commit_comment()
        if not v.doc or not v.dirty or v.same_as_file():
            return True
        if v is not self.viewer:
            self.switch_to(v)
        ans = QMessageBox.question(
            self, "Unsaved annotations",
            "Save your annotations into %s?" % os.path.basename(v.path),
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if ans == QMessageBox.Save:
            v.save()
            return not v.dirty
        return ans == QMessageBox.Discard

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy) and self.viewer.text_sel:
            self.viewer.copy_selection()
        elif e.key() in (Qt.Key_Escape, Qt.Key_Delete, Qt.Key_Backspace,
                         Qt.Key_Return, Qt.Key_Enter):
            self.viewer.key_press(e)
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        for v in list(self.viewers):
            if not self.maybe_save(v):
                e.ignore()
                return
        e.accept()


class MargoApp(QApplication):
    """Also receives the files that macOS sends when a PDF is opened from Finder."""

    def __init__(self, argv):
        super().__init__(argv)
        self.win = None
        self.pending = None

    def event(self, e):
        if e.type() == QEvent.FileOpen:
            path = e.file()
            if self.win is not None:
                self.win.open_path(path)
            else:
                self.pending = path
            return True
        return super().event(e)


def selftest():
    """Quick check that a packaged Margo has everything it needs (used by the
    build). Prints 'Margo selftest OK' and exits."""
    app = QApplication(sys.argv[:1])
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), "Margo self-test: Lorem ipsum dolor sit amet.", fontsize=11)
    doc = fitz.open("pdf", doc.tobytes())
    page = doc[0]
    r = fitz.Rect(300, 100, 500, 300)
    lay = FreeSpace(page, r).fit("A test comment with an arrow.")
    assert lay is not None and lay.lines
    write_comment(page, r, "A test comment with an arrow.", lay, anchor=(80, 70))
    txt = PageText(page)
    assert txt.search("ipsum"), "text search failed"
    write_highlight(page, txt.line_rects(*txt.search("ipsum")[0]), HIGHLIGHT_COLORS[0][1])
    page.get_pixmap()
    import tempfile
    tmp = os.path.join(tempfile.mkdtemp(), "selftest.pdf")
    doc.save(tmp)
    assert verify_signatures(tmp) == [], "signature verification (pyHanko) unavailable"
    assert not app_icon().isNull()
    preview_family()
    win = MainWindow()
    win.close()
    del app
    print("Margo selftest OK", VERSION)


def use_desktop_dialogs():
    """On Linux, show the desktop's own Open/Save dialogs (KDE's with Places
    and recent files under Plasma, GNOME's under GNOME, ...). The Qt that
    comes with PySide6 cannot load KDE's own integration plugin, but it can
    ask the desktop through the XDG desktop portal; where no portal is
    running, Qt falls back to its own dialog."""
    if not sys.platform.startswith("linux"):
        return
    if os.environ.get("QT_QPA_PLATFORMTHEME", "") in ("xdgdesktopportal", "gtk3"):
        return                                   # an explicit choice we can honour
    os.environ["QT_QPA_PLATFORMTHEME"] = "xdgdesktopportal"


def parse_args(argv):
    """Command line options. Unknown options (e.g. Qt's own) are left for Qt."""
    import argparse
    p = argparse.ArgumentParser(
        prog="margo", add_help=False,
        description="Margo %s - a PDF reader and annotator for scientific papers." % VERSION,
        epilog="Examples:\n"
               "  margo paper.pdf\n"
               "  margo -p 12 paper.pdf          open at page 12\n"
               "  margo -z 150 -f paper.pdf      150% zoom, facing pages\n"
               "  margo --find \"copula\" paper.pdf\n"
               "  margo --present slides.pdf     presentation mode\n\n"
               "Inside the program, F1 shows all the keys.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", nargs="?", help="the PDF file to open")
    p.add_argument("-h", "--help", action="store_true", help="show this help and exit")
    p.add_argument("-v", "--version", action="store_true", help="show the version and exit")
    p.add_argument("-p", "--page", type=int, metavar="N", help="open at page N")
    p.add_argument("-z", "--zoom", type=int, metavar="PERCENT",
                   help="zoom in percent of the printed size (default: fit width)")
    p.add_argument("-f", "--facing", action="store_true", help="show facing pages")
    p.add_argument("--find", metavar="TEXT", help="search for TEXT and go to the first match")
    p.add_argument("--present", action="store_true",
                   help="start in presentation mode (Esc leaves it)")
    args, unknown = p.parse_known_args([a for a in argv if not a.startswith("-psn_")])
    return p, args, unknown


# ======================================================== diagnostics
def log_path():
    """Where Margo writes errors and freezes: %APPDATA%\\Margo\\margo-log.txt on
    Windows, ~/Library/Logs/Margo/margo-log.txt on macOS, ~/.cache/margo/margo-log.txt
    elsewhere."""
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        d = os.path.join(os.environ.get("APPDATA") or home, "Margo")
    elif sys.platform == "darwin":
        d = os.path.join(home, "Library", "Logs", "Margo")
    else:
        d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(home, ".cache"),
                         "margo")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "margo-log.txt")


def _log(text):
    import datetime
    try:
        p = log_path()
        if os.path.exists(p) and os.path.getsize(p) > 500_000:      # keep it small
            os.replace(p, p + ".old")
        with open(p, "a", encoding="utf-8") as f:
            f.write("\n=== %s · Margo %s · %s · Python %s\n%s\n" % (
                datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), VERSION,
                sys.platform, sys.version.split()[0], text.rstrip()))
    except Exception:
        pass


def setup_diagnostics(app):
    """Errors no longer vanish where there is no console (Windows, macOS apps): they
    go to the log file, and the status bar says so. A watchdog thread writes where
    the program was stuck if the window stops responding for 15 seconds."""
    import traceback
    import threading
    import faulthandler
    import time

    def hook(etype, value, tb):
        _log("".join(traceback.format_exception(etype, value, tb)))
        try:
            app.win.statusBar().showMessage(
                "Internal error (%s) — details in Help > Error log." % etype.__name__, 15000)
        except Exception:
            pass
        if sys.__stderr__ is not None:
            sys.__excepthook__(etype, value, tb)
    sys.excepthook = hook

    beat = [time.monotonic()]
    timer = QTimer(app)
    timer.timeout.connect(lambda: beat.__setitem__(0, time.monotonic()))
    timer.start(1000)
    app._beat_timer = timer

    def watchdog():
        reported = False
        while True:
            time.sleep(3)
            stuck = time.monotonic() - beat[0]
            if stuck > 15 and not reported:
                reported = True
                try:
                    with open(log_path(), "a", encoding="utf-8") as f:
                        f.write("\n=== Margo %s: the window has not responded for %d s; "
                                "where each thread was:\n" % (VERSION, stuck))
                        f.flush()
                        faulthandler.dump_traceback(file=f, all_threads=True)
                except Exception:
                    pass
            elif stuck < 5:
                reported = False
    threading.Thread(target=watchdog, daemon=True, name="margo-watchdog").start()


def _tell(text, error=False):
    """Print, or show a window when there is no console (Windows/macOS app)."""
    stream = sys.stderr if error else sys.stdout
    if stream is not None and getattr(stream, "isatty", lambda: True)() is not None:
        try:
            print(text, file=stream)
            return
        except Exception:
            pass
    app = QApplication.instance() or QApplication(sys.argv[:1])
    box = QMessageBox(QMessageBox.Warning if error else QMessageBox.Information,
                      "Margo", "")
    box.setText("<pre>%s</pre>" % text.replace("&", "&amp;").replace("<", "&lt;"))
    box.exec()
    del app


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--write-icon":    # used by install.sh
        with open(sys.argv[2], "w") as f:
            f.write(ICON_SVG)
        return
    if len(sys.argv) == 2 and sys.argv[1] == "--selftest":
        selftest()
        return
    parser, opts, unknown = parse_args(sys.argv[1:])
    if opts.help:
        _tell(parser.format_help())
        return
    if opts.version:
        _tell("Margo %s" % VERSION)
        return
    bad = [u for u in unknown if not u.startswith("-")]
    if bad:
        _tell("margo: only one file can be opened at a time (got also: %s)"
              % " ".join(bad), error=True)
        return
    if opts.file and not os.path.exists(opts.file):
        _tell("margo: file not found: %s" % opts.file, error=True)
        return
    use_desktop_dialogs()
    # harmless notice from the desktop portal when the app is started from the menu
    QLoggingCategory.setFilterRules("qt.qpa.services.warning=false")
    app = MargoApp(sys.argv[:1] + unknown)
    app.setApplicationName("Margo")
    app.setDesktopFileName("margo")
    app.setWindowIcon(app_icon())
    path = opts.file or app.pending
    win = MainWindow(path)
    win.startup = opts
    app.win = win
    setup_diagnostics(app)
    win.show()

    def ask_for_file():
        if app.pending and not win.viewer.doc:
            win.open_path(app.pending)
        elif not win.viewer.doc:
            win.open_dialog()
    if not path:
        QTimer.singleShot(400, ask_for_file)   # give macOS time to deliver a file
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
