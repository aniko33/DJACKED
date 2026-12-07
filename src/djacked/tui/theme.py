"""TUI colours and small cell renderers shared by the app and its screens."""
from rich.style import Style
from rich.text import Text

from ..config import CAMELOT, SECTION_COLORS, SECTION_TAGS


ACCENT, DIM = "#5fd7af", "#4e4e4e"
SELECTED = Style(bgcolor="#2d4a3e", color="#ffffff")
CURSOR_SELECTED = Style(bgcolor="#2f7563", color="#ffffff", bold=True)  # cursor on a selected row: between the cursor blue and selection green
STATUS = {"ok": Text("✔", "green"), "skip": Text("↷", "bright_black"), "start": Text("▸", "yellow"),
          "stop": Text("■", "bright_black")}


def pct(v):
    """0..1 -> "0".."100", or "-" when unknown."""
    return "-" if v is None else str(round(v * 100))


def meter(label, v, width=18):
    """Rich markup bar for a 0..1 DJ feature value."""
    if v is None:
        return f"[{DIM}]{label:<13}{'·' * width}   -[/]"
    n = round(v * width)
    return f"{label:<13}[{ACCENT}]{'█' * n}[/][#262626]{'█' * (width - n)}[/] {round(v * 100):>3}"


def cam_cell(t, a=None):
    """Camelot cell, from the same source as best_key(): Spotify (its colour), else the analysis, else ReccoBeats (grey italic)."""
    if t["camelot"] and not t.get("key_estimated"):
        return Text(t["camelot"], style=t["camelot_color"] or "")
    if (a or {}).get("key"):
        pitch, mode = a["key"]
        return Text(CAMELOT[mode][pitch])
    return Text(t["camelot"], style="italic #808080") if t["camelot"] else "-"


def feat_cell(t, a, name):
    """DJ feature cell: ReccoBeats' value, else the analysis' local estimate (grey italic), else "-"."""
    v = (t.get("features") or {}).get(name)
    if v is not None:
        return pct(v)
    v = ((a or {}).get("features") or {}).get(name)
    return "-" if v is None else Text(pct(v), style="italic #808080")


def cue_tags(a):
    """Hot cues as coloured section letters (I V C B O) for a table cell."""
    if not a or not a["cues"]:
        return Text("-", DIM)
    return Text.assemble(*((SECTION_TAGS.get(lab, "?"), f"bold {SECTION_COLORS.get(lab, '#ffffff')}") for _, lab in a["cues"]))
