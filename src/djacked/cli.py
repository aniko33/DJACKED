"""Command line: argument parsing (main) and the Rich-styled CLI (download, analyse, export, login, list)."""
import argparse
import sys
import threading
import webbrowser
from pathlib import Path

from rich.markup import escape

from .config import CACHE, FORMATS
from .download import download
from .features import add_features
from .library import analyse_tracks
from .login_page import start_login_server
from .logs import log, setup_log
from .rekordbox import write_rekordbox
from .spotify import load, logout, my_playlists, session
from .tracks import best_key, track_file, track_label
from .util import cues_text, safe, settings, xml_path


def cli_login(console):
    """Open the local login page and wait until the user logs in there. Returns the login."""
    got = {}
    done = threading.Event()
    url, server = start_login_server(lambda login: (got.setdefault("login", login), done.set()))
    console.print(f"[bold]Log in to Spotify[/]\nOpening the login page in your browser: [cyan]{url}[/]\n"
                  "[dim]Click “import my Spotify login” there (or paste the sp_dc cookie). Ctrl+C to cancel.[/]")
    webbrowser.open(url)
    try:
        with console.status("Waiting for the login page..."):
            while not done.wait(0.3):
                pass
    finally:
        server.shutdown()
    console.print("[green]✔ Logged in.[/]")
    return got["login"]


def need_login(console, login):
    """Return a login, asking interactively if there's none (only on a real terminal)."""
    if login:
        return login
    from rich.prompt import Confirm
    if sys.stdin.isatty() and Confirm.ask("This needs your Spotify account. Log in now?", default=True, console=console):
        return cli_login(console)
    raise RuntimeError("Not logged in: run djacked --login.")


def run_cli(source, out, fmt, login, console, jobs=3, analyse=False, xml=False):
    """Download one playlist with a Rich progress bar; optionally analyse it and export rekordbox.xml."""
    from rich.panel import Panel
    from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn, TimeRemainingColumn
    from rich.table import Table

    if source.strip().lower() in ("liked", "spotify:liked"):
        login = need_login(console, login)
    with console.status("Reading playlist from Spotify..."):
        name, tracks = load(source, login)
    if not tracks:
        raise RuntimeError("No downloadable tracks in that playlist.")
    with console.status("Fetching DJ audio features..."):
        add_features(tracks)
    out_dir = Path(out) / safe(name)
    out_dir.mkdir(parents=True, exist_ok=True)
    label, tip = FORMATS[fmt]
    console.print(Panel(f"[bold]{escape(name)}[/]\n{len(tracks)} tracks → [cyan]{escape(str(out_dir))}[/]\n"
                        f"[bold]{label}[/] [dim]— {tip}[/]", title="[bold green]DJACKED[/]", expand=False))

    style = {"ok": "[green]✔ ok  [/]", "skip": "[dim]↷ skip[/]"}
    failed, done, active = [], 0, {}  # active: position -> per-track progress task
    columns = (SpinnerColumn(), TextColumn("{task.description:<44.44}"), BarColumn(),
               TaskProgressColumn(), TextColumn("•"), TimeRemainingColumn())
    try:
        with Progress(*columns, console=console) as bar:
            total = bar.add_task(f"[bold blue]total 0/{len(tracks)} · {jobs} parallel", total=len(tracks))
            for pos, lbl, status in download(tracks, Path(out), fmt, jobs=jobs):
                if status == "start":
                    active[pos] = bar.add_task(f"  {escape(lbl)}", total=100)
                    continue
                if status.endswith("%"):
                    bar.update(active[pos], completed=int(status[:-1]))
                    continue
                if pos in active:
                    bar.remove_task(active.pop(pos))
                console.print(f"[dim]{pos:>{len(str(len(tracks)))}}[/] {style.get(status, '[red]✘ fail[/]')} {escape(lbl)}")
                if status.startswith("FAILED"):
                    failed.append((lbl, status.removeprefix("FAILED: ")))
                done += 1
                bar.update(total, advance=1, description=f"[bold blue]total {done}/{len(tracks)} · {jobs} parallel")
    except KeyboardInterrupt:
        console.print(f"\n[yellow]⏹ Interrupted[/] after {done}/{len(tracks)} tracks. "
                      "Unfinished tracks are kept as .part files; run the same command again to resume.")
        sys.exit(130)

    console.print(f"\n[bold {'yellow' if failed else 'green'}]Done: {len(tracks) - len(failed)}/{len(tracks)} ok.[/]")
    if analyse or xml:
        cli_analyse(tracks, out, console, xml)
    if failed:
        table = Table("Track", "Reason", title="Failed", title_style="bold red", header_style="red")
        for lbl, reason in failed:
            table.add_row(escape(lbl), escape(reason))
        console.print(table)
        sys.exit(1)


def cli_analyse(tracks, out, console, xml=False):
    """Analyse (beat grid + hot cues per section) with a progress bar, print the cues; xml=True also writes rekordbox.xml."""
    from rich.progress import BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TextColumn, TimeRemainingColumn
    from rich.table import Table
    with Progress(SpinnerColumn(), TextColumn("[bold blue]analysing beats & cues"), BarColumn(), MofNCompleteColumn(),
                  TimeRemainingColumn(), console=console) as bar:
        task = bar.add_task("", total=None)

        def progress(done, total, label, err):
            bar.update(task, completed=done, total=total)
            if err:
                console.print(f"[red]✘ analysis failed[/] {escape(label)} [dim]{escape(err)}[/]")
        lib, failed, missing = analyse_tracks(tracks, out, progress)
    table = Table("Track", "BPM", "Key", "Hot cues", header_style="bold", title="Analysis")
    for t in tracks:
        if (f := track_file(out, t)) and (e := lib.get(f.relative_to(Path(out)).as_posix())):
            a = e["analysis"]
            table.add_row(escape(track_label(t)), f"{a['bpm']:.1f}" if a and a["bpm"] else "-", best_key(t, a) or "-",
                          cues_text(a))
    console.print(table)
    if missing:
        console.print(f"[yellow]{len(missing)} not downloaded, skipped.[/]")
    if xml:
        path = xml_path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_rekordbox(lib, Path(out), path)
        console.print(f"[bold green]Exported[/] → [cyan]{escape(str(path))}[/]\n[dim]rekordbox: Preferences › Advanced › Database › "
                      "rekordbox xml, then the 'rekordbox xml' tree in the browser. DJUCED 6.3.2+: open the rekordbox.xml "
                      "and import the playlists.[/]")


def cli_list(login, console):
    """Print the user's playlists with the id to pass on the command line."""
    from rich.table import Table
    login = need_login(console, login)
    with console.status("Reading your library..."):
        rows = my_playlists(login)
    table = Table("#", "Playlist", "Use as argument", title="Your playlists", header_style="bold green")
    for i, (name, uri) in enumerate(rows, 1):
        table.add_row(str(i), escape(name), uri)
    console.print(table)


def main():
    """Entry point of the `djacked` command: parse the arguments and run the CLI or the TUI."""
    tips = "\n".join(f"  {k:<5} {label}: {tip}" for k, (label, tip) in FORMATS.items())
    ap = argparse.ArgumentParser(description="Download Spotify playlists with DJ metadata (no Premium needed).",
                                 epilog=f"formats:\n{tips}", formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("playlist", nargs="?", help="playlist URL/URI/ID, or 'liked' for your Liked Songs")
    cfg = settings()  # defaults set in the TUI settings (=)
    out = cfg.get("out") or "downloads"
    fmt = cfg.get("format") if cfg.get("format") in FORMATS else "mp3"
    ap.add_argument("-o", "--out", default=out, help=f"output folder (default: {out})")
    ap.add_argument("-f", "--format", default=fmt, choices=FORMATS, help=f"audio format (default: {fmt}, see below)")
    ap.add_argument("-j", "--jobs", type=int, default=3, choices=range(1, 9), metavar="1-8",
                    help="parallel downloads (default: 3; more can get you rate-limited by YouTube)")
    ap.add_argument("--analyse", "--analyze", action="store_true",
                    help="after downloading: detect beat grid + sections and set hot cues on Intro/Vocal/Chorus/Bridge/Outro "
                         "(saved in <out>/djacked-library.json)")
    ap.add_argument("--export", action="store_true",
                    help="--analyse, then write rekordbox.xml (in <out>, or the export folder from the settings) with grid + hot cues + playlists "
                         "(rekordbox and DJUCED 6.3.2+ import it)")
    ap.add_argument("--tui", action="store_true", help="open the interactive Textual interface")
    ap.add_argument("--login", action="store_true", help="log in to your Spotify account (interactive)")
    ap.add_argument("--logout", action="store_true", help="forget the saved account")
    ap.add_argument("--list", action="store_true", help="list your playlists")
    ap.add_argument("--log", nargs="?", const=str(CACHE / "djacked.log"), metavar="FILE",
                    help=f"write a debug log (status messages, errors with tracebacks, yt-dlp output); "
                         f"default file: {CACHE / 'djacked.log'}")
    args = ap.parse_args()
    if args.log:
        print(f"logging to {setup_log(args.log)}")

    from rich.console import Console
    console = Console()
    try:
        if args.logout:
            logout()
            console.print("Logged out.")
        elif args.login:
            cli_login(console)
        elif args.tui:
            from .tui.app import run_tui  # Textual + terminal image probe only when the TUI is wanted
            run_tui(args.playlist, args.out, args.format, session(), args.jobs)
        elif args.list:
            cli_list(session(), console)
        elif args.playlist:
            run_cli(args.playlist, args.out, args.format, session(), console, args.jobs, args.analyse, args.export)
        else:
            ap.error("give a playlist, or use --tui / --list / --login")
    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelled.[/]")
        sys.exit(130)
    except Exception as e:  # show a clean message instead of a traceback (the full one goes to --log)
        log.exception("fatal error")
        hint = "\n[dim]Your Spotify login may have expired: run djacked --login.[/]" if "json" in str(e).lower() else ""
        console.print(f"[bold red]Error:[/] {escape(str(e))}{hint}")
        sys.exit(1)
