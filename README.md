# MP3 Playlist Manager

A small Python tool that downloads audio from YouTube as MP3 files (using yt-dlp and a bundled FFmpeg) and helps you organise them into .m3u playlists. It comes with a simple desktop app, and you can also use it from the command line. You can send your songs to an iPhone or iPod through Apple Music or iTunes.

## Start the app

- **Windows:** double-click `start_app_windows.bat`.
- **Mac:** double-click `start_app_mac.command`. The first time you may need to right-click it and choose Open, or run `chmod +x start_app_mac.command` in Terminal.

The first launch creates a `venv` folder and installs the requirements, which takes a minute. You need Python 3 installed ([python.org](https://www.python.org/downloads/); on Windows tick "Add python.exe to PATH").

## Using the app

The sidebar has four pages:

- **Download:** paste a YouTube video or playlist link to save it as MP3, optionally adding it to a playlist.
- **Library:** browse the MP3 files you have downloaded.
- **Playlists:** create, view, edit and delete playlists, and export a playlist (MP3s and an .m3u file) to any folder.
- **Send to iPhone / iPod:** copy MP3s into the "Automatically Add to Music" (or "Automatically Add to iTunes") folder. The app finds the folder for you, or you can choose it yourself.

If something goes wrong when the app is started without a console, check `data/app.log`.

## Getting songs onto your iPhone or iPod

1. Open the **Send to iPhone / iPod** page and send the songs you want. They are copied into Apple Music or iTunes.
2. Connect your iPhone or iPod to your computer.
3. Sync the device: use the Apple Devices app or iTunes on Windows, or Finder on a Mac.

Note: Apple Music and iTunes import songs, not .m3u playlists. To keep a playlist, use **Export** in the app and then File > Library > Import Playlist in Apple Music or iTunes, or rebuild the playlist in Apple Music yourself.

## Command line

You can do everything from `main.py`. See the `commands` file for a full cheat sheet. A few examples:

```
python main.py download "<youtube_url>" MyPlaylist
python main.py list
python main.py view MyPlaylist
```

## Notes

- The `data/` folder (MP3s, playlists, log) is local to your computer and is not stored in git.
- Downloading from YouTube may conflict with YouTube's Terms of Service. Only download content you have the right to.
- An internet connection is required for downloading.
