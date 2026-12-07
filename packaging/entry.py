"""PyInstaller entry point: the `djacked` command with the bundled ffmpeg on PATH."""
import multiprocessing
import os
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()  # analysis workers re-run this executable
    os.environ["PATH"] = getattr(sys, "_MEIPASS", "") + os.pathsep + os.environ.get("PATH", "")  # bundled ffmpeg first
    from djacked.cli import main
    main()
