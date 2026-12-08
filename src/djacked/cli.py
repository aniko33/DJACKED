"""Command line: argument parsing (main) and the Rich-styled CLI (download, analyze, search, login, list)."""
import argparse
import json
import sys
import threading
import webbrowser
from pathlib import Path

from rich.markup import escape

from .config import CACHE, FORMATS, LIBRARY
from .download import download
from .features import add_features
from .library import analyse_files, installed, library
from .library import folder as folder_of
from .login_page import start_login_server
from .logs import log, setup_log
from .export import export_all
from .spotify import load, login_valid, logout, my_playlists, search, session
from .tracks import best_key, track_base, track_file, track_label
from .util import cues_text, mmss, safe, save_settings, settings, xml_path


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
    raise RuntimeError("Not logged in: run djacked login.")


def run_cli(source, out, fmt, login, console, jobs=3):
    """Download one playlist with a Rich progress bar."""
    if source.strip().lower() in ("liked", "spotify:liked"):
        login = need_login(console, login)
    with console.status("Reading playlist from Spotify..."):
        name, tracks = load(source, login)
    if not tracks:
        raise RuntimeError("No downloadable tracks in that playlist.")
    with console.status("Fetching DJ audio features..."):
        add_features(tracks)
    cli_download(name, tracks, out, fmt, console, jobs)


def cli_download(name, tracks, out, fmt, console, jobs=3, exit_on_fail=True):
    """Download tracks into <out>/<name>/ with a progress bar; exits 1 if any failed (exit_on_fail), 130 on Ctrl+C.
    Returns the failed [(label, reason)]."""
    from rich.panel import Panel
    from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn, TimeRemainingColumn
    from rich.table import Table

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
    if failed:
        table = Table("Track", "Reason", title="Failed", title_style="bold red", header_style="red")
        for lbl, reason in failed:
            table.add_row(escape(lbl), escape(reason))
        console.print(table)
        if exit_on_fail:
            sys.exit(1)
    return failed


def gone_files(out, name, tracks):
    """Files in <out>/<playlist>/ that djacked downloaded (they're in djacked-library.json) for tracks no longer in
    the playlist: [path]. Only reported by sync, never deleted."""
    lib, folder = library(out), safe(name)
    keep = {track_base(Path(out), t).name for t in tracks}
    return sorted(Path(out) / k for k, e in lib.items()
                  if k.rpartition("/")[0] == folder and Path(k).stem not in keep and (Path(out) / k).exists())


def cli_sync(sources, out, fmt, login, console, data, jobs=3, liked=False, save=False):
    """Bring every playlist (sources, else the saved sync list, else your whole library) up to date: only new tracks
    are downloaded, finished playlists are skipped, files of tracks removed from a playlist are listed, not deleted."""
    from rich.table import Table
    cfg = settings()
    if save:
        if not sources:
            raise RuntimeError("--save needs the playlists to remember: djacked sync --save URL [URL…]")
        save_settings({**cfg, "sync": list(sources)})
        console.print(f"[green]✔[/] saved {len(sources)} playlists as the sync list (djacked sync with no playlist uses them)")
    if not sources:
        sources = cfg.get("sync") or []
    if not sources:
        login = need_login(console, login)
        with console.status("Reading your library..."):
            sources = [uri for name, uri in my_playlists(login) if uri != "liked"]
        console.print(f"Syncing [b]{len(sources)}[/] playlists of your library" + (" + Liked Songs" if liked else "")
                      + " [dim](djacked sync --save URL… to sync only some)[/]")
    if liked and "liked" not in sources:
        sources = [*sources, "liked"]
    summary = Table("Playlist", "Tracks", "New", "Failed", "Not in playlist", title="Sync", header_style="bold")
    failed_any = False
    for src in sources:
        try:
            if src.strip().lower() in ("liked", "spotify:liked"):
                login = need_login(console, login)
            with console.status(f"Reading {src} from Spotify..."):
                name, tracks = load(src, login)
        except Exception as e:
            log.exception("sync: can't load %s", src)
            summary.add_row(escape(src), "-", "-", f"[red]{escape(str(e))}[/]", "-")
            failed_any = True
            continue
        new = [t for t in tracks if not track_file(out, t)]
        gone = gone_files(out, name, tracks)
        if new:
            with console.status("Fetching DJ audio features..."):
                add_features(new)
            failed = cli_download(name, new, out, fmt, console, jobs, exit_on_fail=False)
        else:
            console.print(f"[green]✔[/] {escape(name)}: up to date ({len(tracks)} tracks)")
            failed = []
        failed_any |= bool(failed)
        summary.add_row(escape(name), str(len(tracks)), str(len(new) - len(failed)), str(len(failed)) if failed else "",
                        str(len(gone)) if gone else "")
        for g in gone:
            log.info("sync: %s is no longer in %s (kept)", g, name)
    data.print(summary)
    if failed_any:
        sys.exit(1)


def cli_analyze(folder, console, data, tags=True, replaygain=False, serato=False):
    """Analyse every song in a download folder (or one playlist folder in it): beat grid, key, hot cues
    (also written into the files as Serato markers unless tags=False; ReplayGain tags with replaygain=True), then write
    rekordbox.xml + collection.nml to the export folder and an M3U8 into every playlist folder.
    Messages go to console (stderr), the result table to data (stdout)."""
    from rich.progress import (BarColumn, MofNCompleteColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn,
                               TimeElapsedColumn, TimeRemainingColumn)
    from rich.table import Table
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        raise RuntimeError(f"Not a folder: {folder}")
    if not (root / LIBRARY).exists() and (root.parent / LIBRARY).exists():
        # one playlist folder of a download folder: keep using the download folder's library (and its analyses)
        root, playlist = root.parent, root.name
        entries = [e for e in installed(root) if (folder_of(e[0]) + "/").startswith(playlist + "/")]
    else:
        entries = installed(root)
    if not entries:
        raise RuntimeError(f"No songs in {folder}.")
    path = xml_path(root)
    console.print(f"{len(entries)} songs in [cyan]{escape(str(root))}[/] · rekordbox.xml → [cyan]{escape(str(path))}[/]\n"
                  + ("[dim]Hot cues (Serato markers) and, for songs Spotify's data doesn't cover, estimated DJ features "
                     "(ENERGY…, marked DJACKED_FEATURES=estimated) are written into the files' tags; --no-tags leaves the "
                     "files alone.[/]"
                     if tags else "[dim]--no-tags: the audio files are not modified.[/]"))
    with Progress(SpinnerColumn(), TextColumn("[bold blue]{task.description:<44.44}"), BarColumn(), MofNCompleteColumn(),
                  TaskProgressColumn(), TextColumn("•"), TimeElapsedColumn(), TextColumn("•"), TimeRemainingColumn(),
                  console=console) as bar:
        task = bar.add_task("analysing beats & cues", total=None)

        def progress(done, total, label, err):
            if label is not None and err:  # counted before the bar shows "n failed" (it lagged one behind)
                failed_.append(label)
            bar.update(task, completed=done, total=total,
                       description="nothing new to analyse" if not total else f"analysing {done}/{total} · {len(failed_)} failed"
                       if failed_ else f"analysing {done}/{total}")
            if label is None:
                return
            width = len(str(total))
            console.print(f"[dim]{done:>{width}}[/] " + (f"[red]✘ fail[/] {escape(label)} [dim]{escape(err)}[/]" if err
                                                          else f"[green]✔ ok  [/] {escape(label)}"))
        failed_ = []
        lib, failed = analyse_files([(k, t) for k, t, _ in entries], root, progress, tags=tags, replaygain=replaygain)
    table = Table("Track", "BPM", "Key", "Hot cues", header_style="bold", title="Analysis")
    for k, t, _ in entries:
        a = (lib.get(k) or {}).get("analysis")
        table.add_row(escape(track_label(t)), f"{a['bpm']:.1f}" if a and a["bpm"] else "-", best_key(t, a) or "-",
                      cues_text(a))
    data.print(table)
    written = export_all(lib, root, path, serato=serato)
    crates = [w for w in written if w.suffix == ".crate"]
    m3us = [w for w in written if w.suffix == ".m3u8"]
    if crates:
        crate_msg = f" · {len(crates)} Serato crates in {escape(str(crates[0].parent))}"
    elif serato and not m3us:  # crates and M3U are only for the playlist folders djacked downloaded into
        crate_msg = " · no Serato crates: no playlist folder downloaded by djacked here"
    elif serato:
        crate_msg = " · no Serato crates: no Serato library (_Serato_ folder) for these files"
    else:
        crate_msg = ""
    console.print(f"[bold green]Exported[/] → [cyan]{escape(str(path))}[/] · [cyan]{escape(str(written[1]))}[/] · "
                  f"{len(m3us)} M3U8 playlists" + crate_msg
                  + "\n[dim]rekordbox: Preferences › Advanced › Database › "
                  "rekordbox xml, then the 'rekordbox xml' tree in the browser. DJUCED 6.3.2+: open the rekordbox.xml "
                  "and import the playlists. Traktor: File › Import Another Collection › collection.nml."
                  + (" Serato / Engine DJ / VirtualDJ: import the .m3u8 in each playlist folder." if m3us else "") + "[/]")
    if failed:
        sys.exit(1)


def emit(data, title, headers, rows, records, as_json):
    """Data on stdout: JSON records with --json, a Rich table on a terminal, else tab-separated lines for scripts."""
    if as_json:
        data.print_json(json.dumps(records, ensure_ascii=False))
    elif data.is_terminal:
        from rich.table import Table
        table = Table(*headers, title=title, header_style="bold green")
        table.columns[-1].overflow = "fold"  # last column = link / id: a cut one is useless
        for r in rows:
            table.add_row(*map(escape, r))
        data.print(table)
    else:
        for r in rows:
            print("\t".join(r))


def cli_search(query, limit, pick, out, fmt, login, console, data, jobs=3, as_json=False):
    """Search Spotify and print the songs; pick = "1,3" / "all" result numbers to download, None = just list."""
    with console.status("Searching Spotify..."):
        tracks = search(query, limit, login)
        add_features(tracks)
    if not tracks:
        raise RuntimeError(f"Nothing found for “{query}”.")
    for i, t in enumerate(tracks, 1):
        t["n"], t["url"] = i, f"https://open.spotify.com/track/{t['id']}"
    emit(data, f"Search: {query}", ("#", "Title", "Artists", "Album", "Time", "BPM", "Key", "Link"),
         [(str(t["n"]), t["name"], ", ".join(t["artists"]), t["album"], mmss(t["duration"]),
           f"{t['bpm']:.0f}" if t["bpm"] else "-", best_key(t) or "-", t["url"]) for t in tracks], tracks, as_json)
    if pick is None:
        if not as_json:
            console.print("[dim]Download with: djacked search … -d 1,3 (result numbers) or -d all.[/]")
        return
    try:
        nums = [] if pick == "all" else [int(n) for n in pick.split(",")]
    except ValueError:
        raise RuntimeError("-d takes result numbers like 1,3 or all.")
    if bad := [n for n in nums if not 1 <= n <= len(tracks)]:
        raise RuntimeError(f"No result number {', '.join(map(str, bad))} (1-{len(tracks)}).")
    cli_download("Search", [tracks[n - 1] for n in nums] if nums else tracks, out, fmt, console, jobs)


def cli_list(login, console, data, as_json=False):
    """Print the user's playlists with the id to pass on the command line."""
    login = need_login(console, login)
    with console.status("Reading your library..."):
        rows = my_playlists(login)
    emit(data, "Your playlists", ("#", "Playlist", "Use as argument"), [(str(i), n, u) for i, (n, u) in enumerate(rows, 1)],
         [{"name": n, "uri": u} for n, u in rows], as_json)


COMMANDS = ("download", "sync", "login", "logout", "list", "tui", "analyze", "search")


def parser():
    """The argument parser: one subcommand per action; defaults for -o/-f come from the TUI settings (=)."""
    from importlib.metadata import PackageNotFoundError, version
    try:
        ver = version("djacked")
    except PackageNotFoundError:  # frozen build without package metadata
        ver = "unknown"
    cfg = settings()
    out = cfg.get("out") or "downloads"
    fmt = cfg.get("format") if cfg.get("format") in FORMATS else "mp3"
    raw = argparse.RawDescriptionHelpFormatter
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--log", nargs="?", const=str(CACHE / "djacked.log"), metavar="FILE",
                        help=f"write a debug log (status messages, errors with tracebacks, yt-dlp output); "
                             f"default file: {CACHE / 'djacked.log'}")
    dl = argparse.ArgumentParser(add_help=False)  # download options
    dl.add_argument("-o", "--out", default=out, help=f"output folder (default: {out})")
    dl.add_argument("-f", "--format", default=fmt, choices=FORMATS, help=f"audio format (default: {fmt}, see below)")
    dl.add_argument("-j", "--jobs", type=int, default=3, choices=range(1, 9), metavar="1-8",
                    help="parallel downloads (default: 3; more can get you rate-limited by YouTube)")
    formats = "formats:\n" + "\n".join(f"  {k:<5} {label}: {tip}" for k, (label, tip) in FORMATS.items())
    jsonopt = argparse.ArgumentParser(add_help=False)
    jsonopt.add_argument("--json", action="store_true", help="print the results as JSON (for scripts)")

    ap = argparse.ArgumentParser(prog="djacked", formatter_class=raw, description="""examples:
  djacked https://open.spotify.com/playlist/xxxx -f aiff   download a playlist
  djacked search daft punk one more time -d 1              find a song, download result 1
  djacked analyze                                          grid, cues, loops + rekordbox / Traktor / M3U export
  djacked sync                                             only the new tracks of every playlist
  djacked tui                                              the interactive interface

Download Spotify playlists with DJ metadata (no Premium needed).""",
                                 epilog="`djacked <playlist> [options]` is short for `djacked download <playlist>`.\n"
                                        "Help for one command: djacked <command> -h")
    ap.add_argument("--version", action="version", version=f"djacked {ver}")
    sub = ap.add_subparsers(dest="cmd", metavar="command")
    p = sub.add_parser("download", parents=[dl, common], formatter_class=raw, epilog=formats,
                       help="download a playlist (default command)", description="""examples:
  djacked download https://open.spotify.com/playlist/xxxx
  djacked liked -f m4a -j 5          (your Liked Songs; `download` can be left out)

Download a playlist as DJ-tagged audio into <out>/<playlist>/. Run it again to resume.""")
    p.add_argument("playlist", nargs="?", help="playlist URL/URI/ID, or 'liked' for your Liked Songs")
    for flag in ("tui", "login", "logout", "list"):  # old flag style, still accepted
        p.add_argument(f"--{flag}", dest="alias", action="store_const", const=flag, help=argparse.SUPPRESS)
    p = sub.add_parser("sync", parents=[dl, common], formatter_class=raw, epilog=formats,
                       help="bring playlists up to date: only new tracks", description="""examples:
  djacked sync                        every playlist of your library (or the saved sync list)
  djacked sync URL URL --save         these two, and remember them as the sync list
  djacked sync --liked -f aiff        also your Liked Songs

Downloads only the tracks that aren't on disk yet, playlist after playlist, then prints a summary. Files of tracks
that were removed from a playlist are counted (see --log for the list), never deleted.""")
    p.add_argument("playlists", nargs="*", help="playlist URLs/URIs/IDs, or 'liked' (default: the saved list, else your library)")
    p.add_argument("--liked", action="store_true", help="also sync your Liked Songs")
    p.add_argument("--save", action="store_true", help="remember the given playlists as the default sync list")
    p = sub.add_parser("tui", parents=[dl, common], formatter_class=raw, help="open the interactive interface",
                       description="examples:\n  djacked tui\n  djacked tui https://open.spotify.com/playlist/xxxx\n\n"
                                   "The interactive interface: Downloader, Analyzer and USB Manager tabs (h = keys).")
    p.add_argument("playlist", nargs="?", help="playlist to load at start")
    sub.add_parser("login", parents=[common], help="log in to your Spotify account (free is fine)",
                   description="Opens a local login page that imports your Spotify login from your browser.")
    sub.add_parser("logout", parents=[common], help="forget the saved account")
    sub.add_parser("list", parents=[jsonopt, common], formatter_class=raw, help="list your playlists",
                   description="examples:\n  djacked list\n  djacked list --json\n\nYour playlists, with the id to download them.")
    p = sub.add_parser("analyze", parents=[common], formatter_class=raw, help="analyse songs + export (rekordbox, Traktor, M3U)",
                       description=f"""examples:
  djacked analyze
  djacked analyze "{out}/My Playlist" --no-tags

Beat grid, key and hot cues (Intro/Vocal/Chorus/Bridge/Outro) for every song in a folder, then rekordbox.xml
(rekordbox and DJUCED 6.3.2+ import it) and collection.nml (Traktor) into the export folder: {xml_path('<folder>')},
and an .m3u8 playlist into every playlist folder.""")
    p.add_argument("folder", nargs="?", default=out, help=f"download folder, or one playlist folder in it (default: {out})")
    p.add_argument("--no-tags", action="store_true", help="don't write the hot cues into the audio files (Serato markers)")
    p.add_argument("--serato-crates", action=argparse.BooleanOptionalAction, default=bool(cfg.get("serato")),
                   help="also write a Serato crate per playlist (djacked%%%%<playlist>) where Serato keeps a library; "
                        "close Serato first (default from the settings; --no-serato-crates to skip once)")
    p.add_argument("--replaygain", action=argparse.BooleanOptionalAction, default=bool(cfg.get("replaygain")),
                   help="also write ReplayGain loudness tags (the audio is not changed; default from the settings; "
                        "--no-replaygain to skip once)")
    p = sub.add_parser("search", parents=[dl, jsonopt, common], formatter_class=raw, epilog=formats,
                       help="search songs on Spotify, -d to download", description="""examples:
  djacked search daft punk one more time
  djacked search -d 1,3 -f aiff fred again
  djacked search --json -n 5 burial archangel

Search songs on Spotify (no login needed); -d downloads them into <out>/Search/.""")
    p.add_argument("query", nargs="+", help="what to look for")
    p.add_argument("-n", "--limit", type=int, default=10, help="number of results (default: 10)")
    p.add_argument("-d", "--download", metavar="N,N|all",  # one value: a list would swallow the query after it
                   help="download these result numbers, e.g. 1,3, or all")
    return ap


def parse(argv):
    """Parsed arguments; anything that isn't a command (a playlist, old --tui style flags) means `download`."""
    if argv and argv[0] not in COMMANDS and argv[0] not in ("-h", "--help", "--version"):
        argv = ["download", *argv]
    ap = parser()
    args = ap.parse_args(argv)
    if args.cmd == "download":
        args.cmd = args.alias or args.cmd
        if args.cmd == "download" and not args.playlist:
            ap.error("give a playlist, or a command: " + " / ".join(COMMANDS))
    return ap, args


def main(argv=None):
    """Entry point of the `djacked` command. Messages, progress and errors go to stderr; results (tables, JSON) to stdout."""
    from rich.console import Console
    ap, args = parse(sys.argv[1:] if argv is None else argv)
    if not args.cmd:
        ap.print_help()
        return
    console, data = Console(stderr=True), Console()
    if args.log:
        console.print(f"logging to {escape(str(setup_log(args.log)))}")
    login = None
    try:
        if args.cmd == "analyze":
            cli_analyze(args.folder, console, data, tags=not args.no_tags, replaygain=args.replaygain,
                            serato=args.serato_crates)
        elif args.cmd == "logout":
            logout()
            console.print("Logged out.")
        elif args.cmd == "login":
            cli_login(console)
        else:
            login = session()
            if args.cmd == "search":
                cli_search(" ".join(args.query), args.limit, args.download, args.out, args.format, login, console, data,
                           args.jobs, args.json)
            elif args.cmd == "tui":
                from .tui.app import run_tui  # Textual + terminal image probe only when the TUI is wanted
                run_tui(args.playlist, args.out, args.format, login, args.jobs)
            elif args.cmd == "list":
                cli_list(login, console, data, args.json)
            elif args.cmd == "sync":
                cli_sync(args.playlists, args.out, args.format, login, console, data, args.jobs, args.liked, args.save)
            else:
                run_cli(args.playlist, args.out, args.format, login, console, args.jobs)
    except KeyboardInterrupt:
        console.print("\n[yellow]Cancelled.[/]")
        sys.exit(130)
    except Exception as e:  # show a clean message instead of a traceback (the full one goes to --log)
        log.exception("fatal error")
        console.print(f"[bold red]Error:[/] {escape(str(e))}")
        if type(e).__name__ == "RequestError":  # spotapi's network failure: say what it means
            console.print("[dim]Spotify couldn't be reached: check the internet connection, or try again in a minute "
                          "(Spotify sometimes refuses requests for a while).[/]")
        if login and not isinstance(e, OSError) and not login_valid(login):
            console.print("[dim]Spotify no longer accepts your saved login: run djacked login.[/]")
        sys.exit(1)
