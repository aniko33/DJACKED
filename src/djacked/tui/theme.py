"""TUI colours and small cell renderers shared by the app and its screens."""
from rich.style import Style
from rich.text import Text

from pathlib import Path

from ..config import CAMELOT, SECTION_COLORS, SECTION_TAGS
from ..util import settings

# Themes (= setting "theme", applied at start): the default palette's colours -> this theme's. The same map is
# applied to the CSS files and to the colours below, so a theme is just a list of swaps.
DEFAULT = {"accent": "#5fd7af", "dim": "#4e4e4e", "cursor": "#1d3b53", "selected": "#2d4a3e", "cursor_selected": "#2f7563",
           "bg": "#0c0c0c", "panel": "#141414", "border": "#303030", "label": "#808080"}
THEMES = {
    "djacked": {},
    "amber": {"accent": "#ffaf5f", "cursor": "#3a2d1a", "selected": "#3d3a1e", "cursor_selected": "#6b5a20"},
    "ocean": {"accent": "#5fafff", "cursor": "#1f2f5f", "selected": "#1d3d4d", "cursor_selected": "#2f5f87",
              "panel": "#101620", "border": "#2a3550"},
    "contrast": {"accent": "#00ffaf", "dim": "#8a8a8a", "cursor": "#0000af", "selected": "#005f00",
                 "cursor_selected": "#008700", "bg": "#000000", "panel": "#000000", "border": "#6c6c6c",
                 "label": "#bcbcbc"},
}
THEME = settings().get("theme") if settings().get("theme") in THEMES else "djacked"
PALETTE = {**DEFAULT, **THEMES[THEME]}


def themed_css():
    """app.tcss + screens.tcss with the theme's colours swapped in."""
    css = "\n".join((Path(__file__).parent / "css" / name).read_text() for name in ("app.tcss", "screens.tcss"))
    for name, old in DEFAULT.items():
        css = css.replace(old, PALETTE[name])
    return css


ACCENT, DIM = PALETTE["accent"], PALETTE["dim"]
SELECTED = Style(bgcolor=PALETTE["selected"], color="#ffffff")
# cursor on a selected row: between the cursor blue and selection green
CURSOR_SELECTED = Style(bgcolor=PALETTE["cursor_selected"], color="#ffffff", bold=True)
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
