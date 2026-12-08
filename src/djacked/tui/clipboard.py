"""System clipboard for the TUI (Windows, Wayland, X11, macOS); OSC 52 is handled by Textual itself."""
import subprocess
import sys

# PowerShell reads/writes UTF-8 only when told to (its console default is the OEM code page)
PS = ["powershell", "-NoProfile", "-NonInteractive", "-Command"]
SET = ([PS + ["[Console]::InputEncoding=[Text.Encoding]::UTF8; Set-Clipboard -Value ([Console]::In.ReadToEnd())"]]
       if sys.platform == "win32" else
       [["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "-ib"], ["pbcopy"]])
GET = ([PS + ["[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-Clipboard -Raw"]]
       if sys.platform == "win32" else
       [["wl-paste", "-n"], ["xclip", "-o", "-selection", "clipboard"], ["xsel", "-ob"], ["pbpaste"]])
# no console window flashing up for powershell (0 elsewhere)
FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def clip_set(text):
    """Put text on the system clipboard with the first tool that works. False if none did."""
    for cmd in SET:
        try:
            # no captured output: wl-copy/xclip fork a background owner that keeps those pipes open (3 s hang)
            subprocess.run(cmd, input=text, encoding="utf-8", timeout=5, check=True, creationflags=FLAGS,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except (OSError, subprocess.SubprocessError):
            continue
    return False


def clip_get():
    """Text from the system clipboard, or None if no tool works."""
    for cmd in GET:
        try:
            return subprocess.run(cmd, encoding="utf-8", errors="replace", timeout=5, check=True, capture_output=True,
                                  creationflags=FLAGS).stdout
        except (OSError, subprocess.SubprocessError):
            continue
    return None
