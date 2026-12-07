"""djacked: download Spotify playlists as DJ-ready, tagged audio (no Premium), analyse them, export to rekordbox/DJUCED.

Modules (see docs/architecture.md):
  config      constants          spotify    SpotAPI login + playlists   login_page  local login web page
  features    ReccoBeats         download   YouTube/SoundCloud search   tags        file tags
  tracks      file naming        analysis   beat grid + sections        library     djacked-library.json
  rekordbox   XML export         cli        command line                tui/        Textual interface
"""
__version__ = "0.1.0"
