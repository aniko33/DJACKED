"""SelTable: a DataTable with file-manager style multi-selection (used for every list in the TUI)."""
from textual.binding import Binding
from textual.message import Message
from textual.widgets import DataTable

from .theme import SELECTED


class SelTable(DataTable):
    """DataTable with file-manager multi-selection shown as a row background:
    space / ctrl+click toggle, shift+arrows / shift+click select a range, a = all/none."""
    BINDINGS = [
        Binding("space", "toggle", "select"),
        Binding("a", "select_all", "all"),
        Binding("escape", "clear", "clear selection"),
        Binding("shift+down", "extend(1)", "range", show=False),
        Binding("shift+up", "extend(-1)", "range", show=False),
        Binding("shift+pagedown", "extend(20)", "range", show=False),
        Binding("shift+pageup", "extend(-20)", "range", show=False),
        Binding("shift+end", "extend(1000000)", "range", show=False),
        Binding("shift+home", "extend(-1000000)", "range", show=False),
    ]

    class Changed(Message):
        def __init__(self, table):
            super().__init__()
            self.table = table

    def __init__(self, **kw):
        super().__init__(cursor_type="row", **kw)
        # anchor row, selection before the range started, rows we moved the cursor to ourselves
        self.selected, self.anchor, self.base, self.expect = set(), 0, set(), set()

    def reset(self):
        """Clear the selection (not the rows)."""
        self.selected, self.anchor, self.base, self.expect = set(), 0, set(), set()
        self.border_subtitle = ""
        self.refresh_bindings()

    def check_action(self, action, parameters):
        return bool(self.selected) if action == "clear" else True  # esc only shows up when something is selected

    def _get_row_style(self, row_index, base_style):
        style = super()._get_row_style(row_index, base_style)
        return style + SELECTED if row_index in self.selected else style

    def changed(self):
        self._clear_caches()  # row renders are cached; the selection isn't part of the cache key
        self.refresh()
        # selected rows may be scrolled out of sight: keep the count (and the way out) on the border
        self.border_subtitle = f"{len(self.selected)} selected · esc clears" if self.selected else ""
        self.refresh_bindings()
        self.post_message(self.Changed(self))

    def on_data_table_row_highlighted(self, event):
        if event.cursor_row in self.expect:  # moved by a shift-range: keep the anchor
            self.expect.discard(event.cursor_row)
        else:
            self.anchor, self.base = event.cursor_row, set(self.selected)

    def toggle(self, row):
        """Select/unselect one row."""
        self.selected ^= {row}
        self.base = set(self.selected)
        self.changed()

    def select_range(self, row):
        """Select from the anchor row to row, on top of the earlier selection."""
        lo, hi = sorted((self.anchor, row))
        self.selected = self.base | set(range(lo, hi + 1))
        self.changed()

    def action_toggle(self):
        if self.row_count:
            self.toggle(self.cursor_row)
            self.action_cursor_down()

    def action_select_all(self):
        self.selected = set() if len(self.selected) == self.row_count else set(range(self.row_count))
        self.base = set(self.selected)
        self.changed()

    def action_clear(self):
        self.selected, self.base = set(), set()
        self.changed()

    def action_extend(self, step):
        row = max(0, min(self.row_count - 1, self.cursor_row + step))
        if self.row_count and row != self.cursor_row:
            self.expect.add(row)
            self.move_cursor(row=row)
            self.select_range(row)

    def on_click(self, event):
        row = event.style.meta.get("row") if event.style else None
        if row is None or row < 0:
            return
        if event.shift:
            self.expect.add(row)
            self.select_range(row)
        elif event.ctrl:
            self.toggle(row)
