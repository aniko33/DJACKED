"""System clipboard for the TUI (Wayland, X11, macOS); OSC 52 is handled by Textual itself."""
import subprocess


def clip_set(text):
    """Put text on the system clipboard with the first tool that works. False if none did."""
    for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-ib"], ["pbcopy"]):
        try:
            # no captured output: wl-copy/xclip fork a background owner that keeps those pipes open (3 s hang)
            subprocess.run(cmd, input=text, text=True, timeout=3, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def clip_get():
    """Text from the system clipboard, or None if no tool works."""
    for cmd in (["wl-paste", "-n"], ["xclip", "-o", "-selection", "clipboard"], ["xsel", "-ob"], ["pbpaste"]):
        try:
            return subprocess.run(cmd, text=True, timeout=3, check=True, capture_output=True).stdout
        except (OSError, subprocess.SubprocessError):
            continue
    return None
