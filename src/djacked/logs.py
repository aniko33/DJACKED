"""Logging: silent by default, a debug file with --log. Also the yt-dlp logger that routes its output here."""
import logging
import sys
from pathlib import Path


log = logging.getLogger("djacked")
log.addHandler(logging.NullHandler())  # silent unless --log: logging's fallback would print into the TUI
# textual_image warns with a traceback when a terminal doesn't answer its graphics probe; logging's fallback printed
# that over the screen before the TUI started. Same rule: silent, into the file with --log.
probe_log = logging.getLogger("textual_image")
probe_log.addHandler(logging.NullHandler())


def setup_log(path):
    """--log: everything the TUI says, warnings, worker errors with tracebacks, and yt-dlp's messages, into a file."""
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(threadName)-12.12s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.DEBUG)
    probe_log.addHandler(handler)
    log.info("djacked started: %s", " ".join(sys.argv[1:]))
    return path


class YtdlpLogger:
    """yt-dlp prints errors even with quiet=True; that would tear the progress bar / TUI. Its messages go to the log."""
    def debug(self, msg):
        log.debug("yt-dlp: %s", msg)

    def warning(self, msg):
        log.warning("yt-dlp: %s", msg)

    def error(self, msg):
        log.error("yt-dlp: %s", msg)
    info = debug
