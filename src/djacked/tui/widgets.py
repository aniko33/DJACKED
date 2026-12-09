"""SelTable: a DataTable with file-manager style multi-selection (used for every list in the TUI); cover image support."""
from rich.segment import Segment
from rich.style import Style
from textual.binding import Binding
from textual.message import Message
from textual.widgets import DataTable
from .. import logs  # noqa: F401  (silences textual_image's probe warnings before it is imported)
from .theme import CURSOR_SELECTED, SELECTED

# Cover art only where the terminal has a real image protocol (Kitty/Sixel); no block-art fallback. Importing
# textual_image probes the terminal; a terminal that reports a 0x0 size made that probe divide by zero and the
# whole TUI fail to start: no cover art then, rather than no app.
try:
    from textual_image.renderable import Image as AutoRenderable
    from textual_image.renderable.sixel import Image as SixelRenderable
    from textual_image.renderable.tgp import Image as TGPRenderable
    from textual_image.widget import Image as CoverImage  # must be imported before the app starts (terminal probe)
    GRAPHICS = AutoRenderable in (TGPRenderable, SixelRenderable)
except Exception as e:
    logs.log.warning("no cover art: the terminal graphics probe failed (%s: %s)", type(e).__name__, e)
    CoverImage, GRAPHICS = None, False


class SelTable(DataTable):
    """DataTable with file-manager multi-selection shown as a row background:
    space / ctrl+click toggle, shift+arrows / shift+click / mouse drag select a range, a = all/none, i = invert,
    esc = none. With the app's vim keys on: j/k, counts, gg/G, ctrl+d/u, V visual range, / filter.
    A range starting on a selected row deselects instead (like mc / Total Commander)."""
    BINDINGS = [
        Binding("space", "toggle", "select"),
        Binding("a", "select_all", "all"),
        Binding("i", "invert", "invert", show=False),
        Binding("escape", "clear", "clear"),
        Binding("shift+down", "extend(1)", "range", show=False),
        Binding("shift+up", "extend(-1)", "range", show=False),
        Binding("shift+pagedown", "extend(20)", "range", show=False),
        Binding("shift+pageup", "extend(-20)", "range", show=False),
        Binding("shift+end", "extend(1000000)", "range", show=False),
        Binding("shift+home", "extend(-1000000)", "range", show=False),
        # DataTable's own home/end scroll sideways; in a list they should go to the first/last row
        Binding("home,g", "scroll_top", "top", show=False),
        Binding("end,G", "scroll_bottom", "bottom", show=False),
    ]

    class Changed(Message):
        def __init__(self, table):
            super().__init__()
            self.table = table

    def __init__(self, **kw):
        super().__init__(cursor_type="row", **kw)
        self.count, self.pending_g = 0, False  # vim keys: count prefix, first g of gg (survive a refill of the rows)
        self.clear_state()

    def clear_state(self):
        # anchor row, selection before the range started, rows we moved the cursor to ourselves,
        # a range is being extended, row where a mouse drag started
        self.selected, self.anchor, self.base, self.expect = set(), 0, set(), set()
        self.ranging, self.drag, self.had_selection = False, None, False
        self.visual = False  # vim V mode (its range starts over when the rows are rebuilt)
        self.painted = set()  # selection as last drawn

    def reset(self):
        """Clear the selection (not the rows)."""
        self.clear_state()
        self.border_subtitle = ""
        self.refresh_bindings()

    def check_action(self, action, parameters):
        return bool(self.selected) if action == "clear" else True  # esc only shows up when something is selected

    def _get_row_style(self, row_index, base_style):
        style = super()._get_row_style(row_index, base_style)
        return style + SELECTED if row_index in self.selected else style

    def _render_cell(self, row_index, column_index, base_style, width, cursor=False, hover=False):
        lines = super()._render_cell(row_index, column_index, base_style, width, cursor, hover)
        if cursor and row_index in self.selected:  # the cursor colour would hide that this row is selected
            return [[Segment(seg.text, (seg.style or Style()) + CURSOR_SELECTED, seg.control) for seg in line] for line in lines]
        return lines

    def selection_info(self):
        """'6 selected · range from #1' for the app's top line ('' when nothing is selected)."""
        parts = [f"{len(self.selected)} selected"] if self.selected or self.ranging else []
        if self.ranging and 0 <= self.anchor < self.row_count:
            first = str(self.get_row_at(self.anchor)[0])
            parts.append(f"{'deselecting' if self.erasing() else 'range'} from {'#' if first.isdigit() else ''}{first}")
        return " · ".join(parts)

    def erasing(self):
        """The range started on a selected row: it deselects."""
        return self.anchor in self.base

    def changed(self):
        # row/line renders are cached without the selection in the key: drop those. Not _clear_caches(): cell renders
        # already key on the row style (= selection), and re-rendering every visible cell made shift+arrows lag.
        self._row_render_cache.clear()
        self._line_cache.clear()
        # repaint only the rows whose selection changed: a full refresh() sent the whole table to the terminal on every
        # shift+arrow (~5x the bytes of a plain arrow, which lags through tmux)
        diff = self.selected ^ self.painted
        if len(diff) > 100:
            self.refresh()
        for row in diff if len(diff) <= 100 else ():
            self.refresh_row(row)
        self.painted = set(self.selected)
        # only touch the border when the selection goes empty <-> not empty: any border change repaints the whole
        # table (5x the bytes of a plain arrow key, laggy through tmux). The count lives in the app's top line.
        if bool(self.selected) != self.had_selection:
            self.had_selection = bool(self.selected)
            self.border_subtitle = "esc clears selection" if self.selected else ""
            self.refresh_bindings()  # esc comes and goes in the footer
        self.post_message(self.Changed(self))

    def on_data_table_row_highlighted(self, event):
        if event.cursor_row in self.expect:  # moved by a shift-range / drag: keep the anchor
            self.expect.discard(event.cursor_row)
        else:
            self.anchor, self.base = event.cursor_row, set(self.selected)
            if self.ranging:
                self.ranging = False
                self.changed()

    def toggle(self, row):
        """Select/unselect one row."""
        self.selected ^= {row}
        self.base = set(self.selected)
        self.changed()

    def select_range(self, row):
        """Rows from the anchor to row: selected on top of the earlier selection, or removed from it if the anchor
        row was selected when the range started."""
        lo, hi = sorted((self.anchor, row))
        rows = set(range(lo, hi + 1))
        self.selected = self.base - rows if self.erasing() else self.base | rows
        self.ranging = True
        self.changed()

    def action_toggle(self):
        if self.row_count:
            self.toggle(self.cursor_row)
            self.action_cursor_down()

    def action_select_all(self):
        self.selected = set() if len(self.selected) == self.row_count else set(range(self.row_count))
        self.base = set(self.selected)
        self.changed()

    def action_invert(self):
        self.selected = set(range(self.row_count)) - self.selected
        self.base = set(self.selected)
        self.changed()

    # --- vim keys (settings › keys = vim): handled here, before the app's own bindings for j / h / l ---
    VIM_PAGE = {"ctrl+d": 1, "ctrl+u": -1}

    def on_key(self, event):
        if not getattr(self.app, "vim", False) or not self.row_count and event.key not in ("slash", "h", "l", "j", "k", "g", "t", "T"):
            return
        key, n = event.key, max(1, self.count)
        if key.isdigit() and (key != "0" or self.count):  # counts: 5j, 12G
            self.count = self.count * 10 + int(key)
        elif key == "g":
            if self.pending_g:
                self.vim_go(n - 1 if self.count else 0)
            self.pending_g = not self.pending_g
            event.stop()
            event.prevent_default()
            return
        elif self.pending_g and key in ("t", "T"):  # gt / gT: next / previous tab (digits are counts here)
            tabs = ["downloader", "analyzer", "usb"]
            cur = self.app.query_one("#tabs").active
            self.app.action_tab(tabs[(tabs.index(cur) + (1 if key == "t" else -1)) % 3])
        elif key in ("j", "k"):
            self.vim_go(self.cursor_row + (n if key == "j" else -n))
        elif key == "G":
            self.vim_go(n - 1 if self.count else self.row_count - 1)
        elif key in self.VIM_PAGE:
            self.vim_go(self.cursor_row + self.VIM_PAGE[key] * n * max(1, self.size.height // 2))
        elif key == "V":
            self.visual = not self.visual
            if self.visual:  # the range starts here, like shift+arrows
                self.anchor, self.base = self.cursor_row, set(self.selected)
                self.select_range(self.cursor_row)
        elif key == "escape" and self.visual:
            self.visual = False
        elif key == "slash":
            self.app.action_filter()
        elif key in ("h", "l"):  # in vim mode they move (sideways), not help / login: ? and L do those
            self.scroll_relative(x=-4 if key == "h" else 4, animate=False)
        else:
            self.count, self.pending_g = 0, False
            return
        if not key.isdigit():
            self.count = 0
        self.pending_g = False
        event.stop()
        event.prevent_default()

    def vim_go(self, row):
        """Move the cursor (clamped); in visual mode the range follows it."""
        if not self.row_count:
            return
        row = max(0, min(self.row_count - 1, row))
        if self.visual:
            self.move_to(row)
            self.select_range(row)
        else:
            self.move_cursor(row=row)

    def action_clear(self):
        self.selected, self.base = set(), set()
        self.changed()

    def move_to(self, row):
        """Move the cursor as part of a range (keeps the anchor)."""
        if row != self.cursor_row:
            self.expect.add(row)
            self.move_cursor(row=row)

    def action_extend(self, step):
        row = max(0, min(self.row_count - 1, self.cursor_row + step))
        if self.row_count and row != self.cursor_row:
            self.move_to(row)
            self.select_range(row)

    def row_at(self, event):
        row = event.style.meta.get("row") if event.style else None
        return row if row is not None and 0 <= row < self.row_count else None

    # mouse drag = range; needs no modifier, so it also works where tmux/Alacritty eat shift+click
    def on_mouse_down(self, event):
        row = self.row_at(event)
        if row is not None and event.button == 1 and not (event.shift or event.ctrl):
            was, self.drag, self.ranging = self.ranging, row, False  # a new drag starts a new range
            self.capture_mouse()
            if was:
                self.changed()  # drop the old "range from" on the border

    def on_mouse_move(self, event):
        row = self.row_at(event)
        if self.drag is None or row is None or not event.button:
            return
        if not self.ranging:  # first move off the pressed row: the range starts there
            self.anchor, self.base = self.drag, set(self.selected)
        if row != self.drag or self.ranging:
            self.move_to(row)
            self.select_range(row)

    def on_mouse_up(self, event):
        if self.drag is not None:
            self.drag = None
            self.release_mouse()

    def on_click(self, event):
        row = self.row_at(event)
        if row is None:
            return
        if event.shift:
            self.expect.add(row)
            self.select_range(row)
        elif event.ctrl:
            self.toggle(row)

