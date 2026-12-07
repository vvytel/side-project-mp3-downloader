# gui.py: the desktop app. A window with four pages (Download, Library,
# Playlists, Send to iPhone / iPod) built with Tkinter, which comes with Python.
# It uses the same modules as the command-line tool (main.py), so both share
# one music library in data/.
#
# Start it with:  python gui.py   (or double-click start_app_windows.bat / start_app_mac.command)

import json
import os
import platform
import queue
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

APP_NAME = "MP3 Playlist Manager"
APP_VERSION = "1.0.1"
FROZEN = getattr(sys, "frozen", False)  # True when running as the packaged app (.exe / .app)


def app_home():
    """Folder that holds data/ (the songs and playlists).

    Packaged app: Music/MP3 Playlist Manager in the user's home folder, so songs
    are easy to find and survive app updates. From source: the project folder,
    so it shares the library with main.py.
    """
    if FROZEN:
        return os.path.join(os.path.expanduser("~"), "Music", APP_NAME)
    return os.path.dirname(os.path.abspath(__file__))


# From source, work in the project folder however the app was started
# (double-click, terminal or VS Code). The packaged app does this in main().
if not FROZEN:
    os.chdir(app_home())

import playlist_manager  # noqa: E402  (imported after chdir on purpose)
import utils  # noqa: E402
import youtube_to_mp3  # noqa: E402
MP3_DIR = youtube_to_mp3.MP3_DIR
SETTINGS_FILE = os.path.join("data", "settings.json")
LOG_FILE = os.path.join("data", "app.log")

# Playlist names: letters, numbers, spaces, - and _. Keeps file names safe.
NAME_RE = re.compile(r"^[A-Za-z0-9 _-]{1,60}$")
NAME_HELP = "Playlist names can use letters, numbers, spaces, - and _ (up to 60 characters)."

# ---------- look and feel ----------

BG = "#f6f7fb"
SURFACE = "#ffffff"
BORDER = "#dfe1ea"
TEXT = "#1f2233"
MUTED = "#6b7085"
SIDEBAR = "#1f2233"
SIDEBAR_HOVER = "#2b2f45"
SIDEBAR_ACTIVE = "#3a3f5c"
SIDEBAR_TEXT = "#c3c6dc"
ACCENT = "#5b5bd6"
ACCENT_DARK = "#4848c0"
ACCENT_DISABLED = "#aeb0ea"
BUTTON_BG = "#e8e9f2"
BUTTON_HOVER = "#dcdeeb"
TROUGH = "#e4e5ef"

if sys.platform == "win32":
    FAMILY, SIZE = "Segoe UI", 10
elif sys.platform == "darwin":
    FAMILY, SIZE = "Helvetica Neue", 13
else:
    FAMILY, SIZE = "DejaVu Sans", 10

SCALE = 1.0  # set in main() from the screen's DPI, so sizes look right on high-res screens


def font(offset=0, *styles):
    """A font tuple in the app's family, `offset` points bigger than normal."""
    return (FAMILY, SIZE + offset) + tuple(styles)


def px(n):
    """Scale a pixel size for high-DPI screens."""
    return int(round(n * SCALE))


# ---------- small helpers (no window code) ----------

def load_settings():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(settings):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=2)


def valid_name(name):
    return bool(NAME_RE.match(name or "")) and name.strip() == name


def library_files():
    """Every MP3 in data/mp3, sorted A to Z."""
    if not os.path.isdir(MP3_DIR):
        return []
    return sorted((f for f in os.listdir(MP3_DIR) if f.lower().endswith(".mp3")), key=str.lower)


def mp3_path(file):
    return os.path.join(MP3_DIR, file)


def title_of(file):
    """Turn "Stereo_Love_Remastered.mp3" into "Stereo Love Remastered"."""
    return os.path.splitext(file)[0].replace("_", " ")


def size_of(file):
    try:
        return f"{os.path.getsize(mp3_path(file)) / 1_000_000:.1f} MB"
    except OSError:
        return ""


def playlist_files(name):
    """The MP3 file names in a playlist (the "../mp3/" part removed)."""
    return [os.path.basename(t) for t in playlist_manager.get_playlist_tracks(name)]


def open_path(path):
    """Open a file or folder with the computer's default app."""
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def reveal(path):
    """Show a file selected in Explorer / Finder."""
    path = os.path.abspath(path)
    if sys.platform == "win32":
        subprocess.Popen(f'explorer /select,"{path}"')
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        open_path(os.path.dirname(path))


def find_auto_add_folders():
    """Look in the Music folder for Apple Music's / iTunes' "Automatically Add to …" folder.

    Songs copied into that folder are imported into the library by Apple Music or
    iTunes, which is how they then sync to an iPhone or iPod.
    """
    home = os.path.expanduser("~")
    found = []
    for root in (os.path.join(home, "Music"), os.path.join(home, "OneDrive", "Music")):
        if not os.path.isdir(root):
            continue
        base_depth = root.rstrip(os.sep).count(os.sep)
        for dirpath, dirnames, _ in os.walk(root):
            if dirpath.count(os.sep) - base_depth >= 4:
                dirnames[:] = []  # don't search deeper than 4 levels
                continue
            for d in dirnames:
                if d.lower().startswith("automatically add to"):
                    found.append(os.path.join(dirpath, d))
    # Prefer the newer Apple Music folder over the older iTunes one.
    found.sort(key=lambda p: "itunes" in os.path.basename(p).lower())
    return found


def copy_files(files, dest):
    """Copy MP3s from the library into `dest`. Returns how many were copied."""
    copied = 0
    for f in files:
        src = mp3_path(f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dest, f))
            copied += 1
    return copied


def plural(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


# ---------- the app window ----------

class App:
    PAGES = [
        ("download", "⬇   Download"),
        ("library", "♫   Library"),
        ("playlists", "☰   Playlists"),
        ("send", "⇪   Send to iPhone / iPod"),
    ]

    def __init__(self, root):
        self.root = root
        self.settings = load_settings()
        self.events = queue.Queue()  # messages from the download thread to the window
        self.downloading = False
        self.current_page = None
        self.current_playlist = None
        self.playlist_names = []

        root.title(APP_NAME)
        root.geometry(f"{px(1080)}x{px(700)}")
        root.minsize(px(940), px(620))
        root.configure(bg=BG)
        root.option_add("*TCombobox*Listbox.font", font())
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        self._setup_style()
        self._build_sidebar()
        self._build_main()
        self.show("download")
        root.after(100, self._process_events)

    # ----- styling -----

    def _setup_style(self):
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, font=font())
        s.configure("TFrame", background=BG)
        s.configure("TLabel", background=BG, foreground=TEXT)
        s.configure("H1.TLabel", font=font(9, "bold"))
        s.configure("H2.TLabel", font=font(2, "bold"))
        s.configure("Muted.TLabel", foreground=MUTED)
        s.configure("Status.TLabel", foreground=MUTED, font=font(-1))
        s.configure("TButton", background=BUTTON_BG, bordercolor=BORDER, lightcolor=BUTTON_BG,
                    darkcolor=BUTTON_BG, focuscolor=BUTTON_BG, padding=(12, 6))
        s.map("TButton", background=[("disabled", BG), ("active", BUTTON_HOVER)],
              foreground=[("disabled", MUTED)])
        s.configure("Accent.TButton", background=ACCENT, foreground="white", bordercolor=ACCENT,
                    lightcolor=ACCENT, darkcolor=ACCENT, focuscolor=ACCENT, padding=(20, 8),
                    font=font(0, "bold"))
        s.map("Accent.TButton", background=[("disabled", ACCENT_DISABLED), ("active", ACCENT_DARK)],
              foreground=[("disabled", "white")])
        s.configure("TEntry", fieldbackground=SURFACE, bordercolor=BORDER, lightcolor=BORDER,
                    darkcolor=BORDER, padding=6)
        s.configure("TCombobox", fieldbackground=SURFACE, bordercolor=BORDER, lightcolor=BORDER,
                    darkcolor=BORDER, padding=5, arrowsize=px(13))
        s.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
        s.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, bordercolor=BORDER,
                    lightcolor=BORDER, darkcolor=BORDER, rowheight=px(SIZE * 2.9), font=font())
        s.configure("Treeview.Heading", background=BG, foreground=MUTED, font=font(0, "bold"),
                    relief="flat", padding=(8, 6))
        s.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", "white")])
        s.map("Treeview.Heading", background=[("active", BG)])
        s.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=TROUGH,
                    bordercolor=TROUGH, lightcolor=ACCENT, darkcolor=ACCENT, thickness=px(10))
        s.configure("TSeparator", background=BORDER)

    # ----- layout: sidebar on the left, pages on the right -----

    def _build_sidebar(self):
        side = tk.Frame(self.root, bg=SIDEBAR, width=px(240))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Label(side, text="♪  " + APP_NAME, bg=SIDEBAR, fg="white", font=font(4, "bold"),
                 anchor="w", justify="left", wraplength=px(200), padx=20).pack(fill="x", pady=(26, 0))
        tk.Label(side, text=f"Version {APP_VERSION}", bg=SIDEBAR, fg=SIDEBAR_TEXT, font=font(-2),
                 anchor="w", padx=20).pack(fill="x", pady=(2, 18))
        self.nav = {}
        for key, text in self.PAGES:
            item = tk.Label(side, text=text, bg=SIDEBAR, fg=SIDEBAR_TEXT, font=font(1),
                            anchor="w", padx=16, pady=10, cursor="hand2")
            item.pack(fill="x", padx=10, pady=1)
            item.bind("<Button-1>", lambda e, k=key: self.show(k))
            item.bind("<Enter>", lambda e, k=key: self._nav_hover(k, True))
            item.bind("<Leave>", lambda e, k=key: self._nav_hover(k, False))
            self.nav[key] = item
        folder = tk.Label(side, text="Open music folder", bg=SIDEBAR, fg=SIDEBAR_TEXT,
                          font=font(-1, "underline"), anchor="w", padx=26, pady=20, cursor="hand2")
        folder.pack(side="bottom", fill="x")
        folder.bind("<Button-1>", lambda e: open_path(os.path.abspath(MP3_DIR)))

    def _nav_hover(self, key, inside):
        if key != self.current_page:
            self.nav[key].configure(bg=SIDEBAR_HOVER if inside else SIDEBAR)

    def _build_main(self):
        main = ttk.Frame(self.root, padding=(34, 26, 34, 12))
        main.pack(side="left", fill="both", expand=True)
        self.status = ttk.Label(main, text="", style="Status.TLabel")
        self.status.pack(side="bottom", fill="x", pady=(10, 0))
        body = ttk.Frame(main)
        body.pack(fill="both", expand=True)
        self.pages = {key: ttk.Frame(body) for key, _ in self.PAGES}
        self._build_download(self.pages["download"])
        self._build_library(self.pages["library"])
        self._build_playlists(self.pages["playlists"])
        self._build_send(self.pages["send"])

    def show(self, key):
        """Switch to a page and refresh what it shows."""
        self.current_page = key
        for page in self.pages.values():
            page.pack_forget()
        self.pages[key].pack(fill="both", expand=True)
        for k, item in self.nav.items():
            active = k == key
            item.configure(bg=SIDEBAR_ACTIVE if active else SIDEBAR, fg="white" if active else SIDEBAR_TEXT)
        self.refresh_all()

    def set_status(self, text):
        self.status.configure(text=text)

    # ----- reusable pieces -----

    def _header(self, parent, title, subtitle):
        ttk.Label(parent, text=title, style="H1.TLabel").pack(anchor="w")
        ttk.Label(parent, text=subtitle, style="Muted.TLabel", wraplength=px(700),
                  justify="left").pack(anchor="w", pady=(4, 18))

    def _section(self, parent, title, text=None):
        ttk.Separator(parent).pack(fill="x", pady=(18, 14))
        ttk.Label(parent, text=title, style="H2.TLabel").pack(anchor="w")
        if text:
            ttk.Label(parent, text=text, style="Muted.TLabel", wraplength=px(700),
                      justify="left").pack(anchor="w", pady=(2, 0))

    def _tree(self, parent, columns):
        """A scrollable table. columns = [(key, heading, width, anchor), ...]."""
        frame = ttk.Frame(parent)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=[c[0] for c in columns], show="headings", selectmode="extended")
        for i, (key, heading, width, anchor) in enumerate(columns):
            tree.heading(key, text=heading, anchor=anchor)
            tree.column(key, width=px(width), anchor=anchor, stretch=(i == 0))
        bar = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        return tree

    def _center(self, win):
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    # ================= Download page =================

    def _build_download(self, p):
        self._header(p, "Download from YouTube",
                     "Paste a link to a video or a playlist. Each song is saved as an MP3 with its "
                     "title and cover art, ready for Apple Music / iTunes and your iPhone or iPod.")
        ttk.Label(p, text="YouTube link").pack(anchor="w")
        row = ttk.Frame(p)
        row.pack(fill="x", pady=(4, 14))
        self.url_var = tk.StringVar()
        url_entry = ttk.Entry(row, textvariable=self.url_var, font=font(1))
        url_entry.pack(side="left", fill="x", expand=True)
        url_entry.bind("<Return>", lambda e: self.start_download())
        ttk.Button(row, text="Paste", command=self._paste_url).pack(side="left", padx=(8, 0))

        ttk.Label(p, text="Add to a playlist (optional): pick one, or type a new name").pack(anchor="w")
        self.dl_playlist = ttk.Combobox(p, width=36, font=font())
        self.dl_playlist.pack(anchor="w", pady=(4, 18))

        self.dl_button = ttk.Button(p, text="Download", style="Accent.TButton",
                                    command=self.start_download)
        self.dl_button.pack(anchor="w")
        self.progress = ttk.Progressbar(p, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(22, 6))
        self.dl_status = ttk.Label(p, text="Ready.", style="Muted.TLabel")
        self.dl_status.pack(anchor="w")

        ttk.Label(p, text="Downloaded this session", style="H2.TLabel").pack(anchor="w", pady=(24, 6))
        self.recent = tk.Listbox(p, height=6, bg=SURFACE, fg=TEXT, font=font(), relief="flat",
                                 highlightthickness=1, highlightbackground=BORDER,
                                 highlightcolor=BORDER, selectbackground=ACCENT,
                                 selectforeground="white", activestyle="none")
        self.recent.pack(fill="both", expand=True)

    def _paste_url(self):
        try:
            self.url_var.set(self.root.clipboard_get().strip())
        except tk.TclError:
            self.set_status("The clipboard is empty.")

    def start_download(self):
        if self.downloading:
            return
        url = self.url_var.get().strip()
        if not url:
            messagebox.showinfo(APP_NAME, "Paste a YouTube link first.")
            return
        if "youtube.com" not in url and "youtu.be" not in url:
            messagebox.showwarning(APP_NAME, "That doesn't look like a YouTube link.")
            return
        playlist = self.dl_playlist.get().strip()
        if playlist and not valid_name(playlist):
            messagebox.showwarning(APP_NAME, NAME_HELP)
            return
        self.downloading = True
        self.dl_button.state(["disabled"])
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.dl_status.configure(text="Starting…")
        threading.Thread(target=self._download_worker, args=(url, playlist or None), daemon=True).start()

    def _download_worker(self, url, playlist):
        """Runs in a background thread so the window keeps responding.
        It never touches the window directly: it posts messages to self.events."""

        def hook(d):  # yt-dlp calls this while each song downloads
            info = d.get("info_dict") or {}
            title = info.get("title") or ""
            index = info.get("playlist_index")
            count = info.get("n_entries") or info.get("playlist_count")
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                pct = d.get("downloaded_bytes", 0) / total * 100 if total else None
                self.events.put(("progress", pct, title, index, count))
            elif d.get("status") == "finished":
                self.events.put(("converting", title))

        try:
            files = youtube_to_mp3.download_audio(url, progress_hook=hook)
            if files and playlist:
                if playlist not in playlist_manager.list_playlists():
                    playlist_manager.create_playlist(playlist)
                for f in files:
                    playlist_manager.add_to_playlist(playlist, f)
            self.events.put(("done", files, playlist))
        except Exception as e:  # show any failure in the window instead of crashing
            self.events.put(("error", str(e)))

    def _process_events(self):
        """Every 100 ms, apply messages from the download thread to the window."""
        try:
            while True:
                self._handle_event(self.events.get_nowait())
        except queue.Empty:
            pass
        self.root.after(100, self._process_events)

    def _handle_event(self, event):
        kind = event[0]
        if kind == "progress":
            _, pct, title, index, count = event
            where = f" {index} of {count}" if index and count else ""
            if pct is None:
                self.dl_status.configure(text=f"Downloading{where}: {title}")
                return
            if str(self.progress.cget("mode")) != "determinate":
                self.progress.stop()
                self.progress.configure(mode="determinate")
            self.progress["value"] = pct
            self.dl_status.configure(text=f"Downloading{where}: {title}  ({pct:.0f}%)")
        elif kind == "converting":
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
            self.dl_status.configure(text=f"Converting to MP3: {event[1]}")
        elif kind == "done":
            _, files, playlist = event
            self._download_finished()
            if files:
                self.progress["value"] = 100
                where = f" and added to “{playlist}”" if playlist else ""
                self.dl_status.configure(text=f"Done: {plural(len(files), 'song')} saved{where}.")
                for f in files:
                    self.recent.insert(0, title_of(f))
                self.url_var.set("")
                self.set_status(f"Downloaded {plural(len(files), 'song')}.")
            else:
                self.dl_status.configure(text="Nothing was downloaded. The video may be private or unavailable.")
            self.refresh_all()
        elif kind == "error":
            self._download_finished()
            self.dl_status.configure(text="Download failed.")
            messagebox.showerror(APP_NAME, f"The download failed:\n\n{event[1]}")

    def _download_finished(self):
        self.downloading = False
        self.progress.stop()
        self.progress.configure(mode="determinate")
        self.progress["value"] = 0
        self.dl_button.state(["!disabled"])

    # ================= Library page =================

    def _build_library(self, p):
        self._header(p, "Library",
                     "Every song you've downloaded. Select songs (Ctrl/Cmd-click for several) to play "
                     "them, add them to a playlist, or send them to your iPhone or iPod.")
        bar = ttk.Frame(p)
        bar.pack(fill="x", pady=(0, 10))
        ttk.Label(bar, text="Search").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self.refresh_library())
        ttk.Entry(bar, textvariable=self.search_var, width=34, font=font()).pack(side="left", padx=(8, 0))
        self.lib_count = ttk.Label(bar, text="", style="Muted.TLabel")
        self.lib_count.pack(side="right")

        buttons = ttk.Frame(p)
        buttons.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(buttons, text="▶  Play", command=lambda: self.play_selected(self.lib_tree)).pack(side="left")
        ttk.Button(buttons, text="+  Add to playlist…", command=self.add_selected_to_playlist).pack(side="left", padx=8)
        ttk.Button(buttons, text="Show in folder", command=lambda: self.reveal_selected(self.lib_tree)).pack(side="left")
        ttk.Button(buttons, text="Send to iPhone / iPod", style="Accent.TButton",
                   command=lambda: self.send_files(self.selected(self.lib_tree))).pack(side="right")

        self.lib_tree = self._tree(p, [("title", "Song", 560, "w"), ("size", "Size", 90, "e")])
        self.lib_tree.bind("<Double-1>", lambda e: self.play_selected(self.lib_tree))

    def refresh_library(self):
        files = library_files()
        query = self.search_var.get().strip().lower()
        shown = [f for f in files if query in title_of(f).lower()] if query else files
        keep = set(self.lib_tree.selection())
        self.lib_tree.delete(*self.lib_tree.get_children())
        for f in shown:
            self.lib_tree.insert("", "end", iid=f, values=(title_of(f), size_of(f)))
        still = [f for f in keep if self.lib_tree.exists(f)]
        if still:
            self.lib_tree.selection_set(still)
        if not files:
            self.lib_count.configure(text="No songs yet. Download some first.")
        else:
            extra = f"  ·  {len(shown)} shown" if query else ""
            self.lib_count.configure(text=plural(len(files), "song") + extra)

    def selected(self, tree):
        return list(tree.selection())

    def play_selected(self, tree):
        files = self.selected(tree)
        if not files:
            messagebox.showinfo(APP_NAME, "Select a song first.")
            return
        path = mp3_path(files[0])
        if not os.path.exists(path):
            messagebox.showwarning(APP_NAME, "That MP3 file is missing from the music folder.")
            return
        open_path(os.path.abspath(path))
        self.set_status(f"Playing {title_of(files[0])} in your default music player.")

    def reveal_selected(self, tree):
        files = self.selected(tree)
        if not files:
            messagebox.showinfo(APP_NAME, "Select a song first.")
            return
        reveal(mp3_path(files[0]))

    def add_selected_to_playlist(self):
        files = self.selected(self.lib_tree)
        if not files:
            messagebox.showinfo(APP_NAME, "Select one or more songs first.")
            return
        name = self.ask_playlist(len(files))
        if not name:
            return
        if name not in playlist_manager.list_playlists():
            playlist_manager.create_playlist(name)
        for f in files:
            playlist_manager.add_to_playlist(name, f)
        self.current_playlist = name
        self.refresh_all()
        self.set_status(f"Added {plural(len(files), 'song')} to “{name}”.")

    def ask_playlist(self, count):
        """Small pop-up: pick an existing playlist or type a new name. Returns the name or None."""
        dlg = tk.Toplevel(self.root)
        dlg.title("Add to playlist")
        dlg.configure(bg=BG)
        dlg.resizable(False, False)
        dlg.transient(self.root)
        frame = ttk.Frame(dlg, padding=22)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"Add {plural(count, 'song')} to:", style="H2.TLabel").pack(anchor="w")
        ttk.Label(frame, text="Pick a playlist, or type a new name to create one.",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 10))
        combo = ttk.Combobox(frame, values=self.playlist_names, width=34, font=font())
        combo.pack(fill="x")
        if self.current_playlist:
            combo.set(self.current_playlist)
        result = {}

        def ok(*_):
            name = combo.get().strip()
            if not valid_name(name):
                messagebox.showwarning(APP_NAME, NAME_HELP, parent=dlg)
                return
            result["name"] = name
            dlg.destroy()

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(16, 0))
        ttk.Button(buttons, text="Add", style="Accent.TButton", command=ok).pack(side="right")
        ttk.Button(buttons, text="Cancel", command=dlg.destroy).pack(side="right", padx=8)
        dlg.bind("<Return>", ok)
        dlg.bind("<Escape>", lambda e: dlg.destroy())
        self._center(dlg)
        combo.focus_set()
        dlg.grab_set()
        self.root.wait_window(dlg)
        return result.get("name")

    # ================= Playlists page =================

    def _build_playlists(self, p):
        self._header(p, "Playlists",
                     "Group songs into playlists. Send a whole playlist to your iPhone or iPod, "
                     "or export it to a folder.")
        body = ttk.Frame(p)
        body.pack(fill="both", expand=True)

        left = ttk.Frame(body, width=px(250))
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        left_buttons = ttk.Frame(left)
        left_buttons.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(left_buttons, text="+  New", command=self.new_playlist).pack(side="left")
        ttk.Button(left_buttons, text="Delete", command=self.delete_playlist).pack(side="left", padx=8)
        self.pl_list = tk.Listbox(left, bg=SURFACE, fg=TEXT, font=font(1), relief="flat",
                                  highlightthickness=1, highlightbackground=BORDER, highlightcolor=BORDER,
                                  selectbackground=ACCENT, selectforeground="white",
                                  activestyle="none", exportselection=False)
        self.pl_list.pack(fill="both", expand=True)
        self.pl_list.bind("<<ListboxSelect>>", self._on_playlist_select)

        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(20, 0))
        self.pl_title = ttk.Label(right, text="", style="H2.TLabel")
        self.pl_title.pack(anchor="w", pady=(0, 8))
        right_buttons = ttk.Frame(right)
        right_buttons.pack(side="bottom", fill="x", pady=(12, 0))
        ttk.Button(right_buttons, text="▶  Play", command=lambda: self.play_selected(self.pl_tree)).pack(side="left")
        ttk.Button(right_buttons, text="Remove", command=self.remove_from_playlist).pack(side="left", padx=8)
        ttk.Button(right_buttons, text="Export to folder…",
                   command=lambda: self.export_playlist(self.current_playlist)).pack(side="left")
        ttk.Button(right_buttons, text="Send playlist", style="Accent.TButton",
                   command=lambda: self.send_playlist(self.current_playlist)).pack(side="right")
        self.pl_tree = self._tree(right, [("title", "Song", 420, "w"), ("note", "", 120, "w")])
        self.pl_tree.bind("<Double-1>", lambda e: self.play_selected(self.pl_tree))

    def refresh_playlists(self):
        names = sorted(playlist_manager.list_playlists(), key=str.lower)
        self.playlist_names = names
        self.pl_list.delete(0, "end")
        for n in names:
            try:
                count = len(playlist_manager.get_playlist_tracks(n))
            except FileNotFoundError:
                count = 0
            self.pl_list.insert("end", f"  {n}   ({count})")
        if self.current_playlist in names:
            i = names.index(self.current_playlist)
            self.pl_list.selection_set(i)
            self.pl_list.see(i)
        else:
            self.current_playlist = None
        self.refresh_tracks()

    def refresh_tracks(self):
        self.pl_tree.delete(*self.pl_tree.get_children())
        if not self.current_playlist:
            self.pl_title.configure(text="Select a playlist on the left." if self.playlist_names
                                    else "No playlists yet. Click “+ New” to make one.")
            return
        files = playlist_files(self.current_playlist)
        present = set(library_files())
        self.pl_title.configure(text=f"{self.current_playlist}   ·   {plural(len(files), 'song')}")
        for f in files:
            if not self.pl_tree.exists(f):
                self.pl_tree.insert("", "end", iid=f,
                                    values=(title_of(f), "" if f in present else "Missing file"))

    def _on_playlist_select(self, _event=None):
        sel = self.pl_list.curselection()
        if sel:
            self.current_playlist = self.playlist_names[sel[0]]
            self.refresh_tracks()

    def new_playlist(self):
        name = simpledialog.askstring(APP_NAME, "Name for the new playlist:", parent=self.root)
        if name is None:
            return
        name = name.strip()
        if not valid_name(name):
            messagebox.showwarning(APP_NAME, NAME_HELP)
            return
        try:
            playlist_manager.create_playlist(name)
        except FileExistsError:
            messagebox.showinfo(APP_NAME, f"A playlist called “{name}” already exists.")
        self.current_playlist = name
        self.refresh_all()
        self.set_status(f"Playlist “{name}” is ready. Add songs from the Library page.")

    def delete_playlist(self):
        name = self.current_playlist
        if not name:
            messagebox.showinfo(APP_NAME, "Select a playlist first.")
            return
        if not messagebox.askyesno(APP_NAME, f"Delete the playlist “{name}”?\n\nThe songs stay in your library."):
            return
        playlist_manager.delete_playlist(name)
        self.current_playlist = None
        self.refresh_all()
        self.set_status(f"Deleted playlist “{name}”.")

    def remove_from_playlist(self):
        files = self.selected(self.pl_tree)
        if not self.current_playlist or not files:
            messagebox.showinfo(APP_NAME, "Select songs in the playlist first.")
            return
        for f in files:
            playlist_manager.remove_from_playlist(self.current_playlist, f)
        self.refresh_all()
        self.set_status(f"Removed {plural(len(files), 'song')} from “{self.current_playlist}”.")

    def export_playlist(self, name):
        """Copy a playlist's MP3s and an .m3u file into a new folder the user picks."""
        if not name:
            messagebox.showinfo(APP_NAME, "Choose a playlist first.")
            return
        dest_root = filedialog.askdirectory(title=f"Choose where to export “{name}”")
        if not dest_root:
            return
        dest = os.path.join(dest_root, name)
        os.makedirs(dest, exist_ok=True)
        files = [f for f in playlist_files(name) if os.path.exists(mp3_path(f))]
        copied = copy_files(files, dest)
        # The exported playlist sits next to its songs, so the paths are just the file names.
        with open(os.path.join(dest, f"{name}.m3u"), "w", encoding="utf-8") as fh:
            fh.write("#EXTM3U\n")
            for f in files:
                fh.write(f + "\n")
        self.set_status(f"Exported {plural(copied, 'song')} to {dest}")
        messagebox.showinfo(APP_NAME, f"Exported {plural(copied, 'song')} and the playlist file to:\n\n{dest}")
        open_path(dest)

    # ================= Send to iPhone / iPod page =================

    def _build_send(self, p):
        self._header(p, "Send to iPhone / iPod",
                     "iPhones and iPods get music from Apple Music (iTunes on older computers). "
                     "This app puts your songs into Apple Music for you; then you sync as usual.")
        steps = [
            "Click Send below (or on the Library or Playlists page). The songs are copied into Apple Music / iTunes.",
            "Connect your iPhone or iPod to this computer with its cable.",
            "Sync it. Windows: open the Apple Devices app (or iTunes). Mac: select the device in Finder. "
            "Turn on Music sync, then click Sync.",
        ]
        for i, text in enumerate(steps, 1):
            row = ttk.Frame(p)
            row.pack(fill="x", pady=3)
            tk.Label(row, text=str(i), bg=ACCENT, fg="white", font=font(0, "bold"), width=2).pack(side="left", anchor="n")
            ttk.Label(row, text=text, wraplength=px(660), justify="left").pack(side="left", padx=(10, 0))

        self._section(p, "Apple Music / iTunes import folder",
                      "Songs copied into the “Automatically Add to Music” (or “…to iTunes”) folder "
                      "are added to your library automatically.")
        row = ttk.Frame(p)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Choose folder…", command=self.choose_auto_add).pack(side="right")
        ttk.Button(row, text="Find automatically",
                   command=lambda: self.locate_auto_add(ask=False, announce=True)).pack(side="right", padx=8)
        self.auto_label = ttk.Label(row, text="", wraplength=px(480), justify="left")
        self.auto_label.pack(side="left", fill="x", expand=True)

        self._section(p, "Send songs")
        row = ttk.Frame(p)
        row.pack(fill="x", pady=(8, 0))
        ttk.Button(row, text="Send whole library", style="Accent.TButton",
                   command=lambda: self.send_files(library_files())).pack(side="left")
        ttk.Label(row, text="or a playlist:").pack(side="left", padx=(20, 8))
        self.send_pl = ttk.Combobox(row, state="readonly", width=24, font=font())
        self.send_pl.pack(side="left")
        ttk.Button(row, text="Send playlist", style="Accent.TButton",
                   command=lambda: self.send_playlist(self.send_pl.get())).pack(side="left", padx=(8, 0))

        self._section(p, "Export a playlist to a folder",
                      "Copies the playlist's MP3s and an .m3u playlist file into one folder: handy for USB "
                      "drives and other MP3 players. Apple Music imports songs but not playlists from the "
                      "folder above; to bring a playlist across, export it here and use File > Library > "
                      "Import Playlist in Apple Music / iTunes.")
        row = ttk.Frame(p)
        row.pack(fill="x", pady=(8, 0))
        self.export_pl = ttk.Combobox(row, state="readonly", width=24, font=font())
        self.export_pl.pack(side="left")
        ttk.Button(row, text="Export…", command=lambda: self.export_playlist(self.export_pl.get())).pack(side="left", padx=(8, 0))

    def _update_auto_label(self):
        folder = self.settings.get("auto_add")
        if folder and os.path.isdir(folder):
            self.auto_label.configure(text=folder, foreground=TEXT)
        else:
            self.auto_label.configure(text="Not set yet. Click “Find automatically”, or choose the folder yourself.",
                                      foreground=MUTED)

    def locate_auto_add(self, ask=False, announce=False):
        """Find the import folder and remember it. With ask=True, fall back to asking the user."""
        found = find_auto_add_folders()
        if found:
            self.settings["auto_add"] = found[0]
            save_settings(self.settings)
            self._update_auto_label()
            if announce:
                messagebox.showinfo(APP_NAME, f"Found it:\n\n{found[0]}")
            return found[0]
        if ask or announce:
            messagebox.showinfo(APP_NAME,
                                "Couldn't find the “Automatically Add to Music” folder.\n\n"
                                "Open Apple Music or iTunes once so it creates the folder, then try again, "
                                "or choose the folder yourself.")
        return self.choose_auto_add() if ask else None

    def choose_auto_add(self):
        folder = filedialog.askdirectory(title="Choose the “Automatically Add to Music” folder",
                                         initialdir=os.path.expanduser("~/Music"))
        if not folder:
            return None
        self.settings["auto_add"] = folder
        save_settings(self.settings)
        self._update_auto_label()
        return folder

    def send_playlist(self, name):
        if not name:
            messagebox.showinfo(APP_NAME, "Choose a playlist first.")
            return
        self.send_files(playlist_files(name), label=f"“{name}”")

    def send_files(self, files, label=None):
        """Copy songs into the Apple Music / iTunes import folder."""
        files = [f for f in files if os.path.exists(mp3_path(f))]
        if not files:
            messagebox.showinfo(APP_NAME, "Select at least one song to send.")
            return
        folder = self.settings.get("auto_add")
        if not folder or not os.path.isdir(folder):
            folder = self.locate_auto_add(ask=True)
            if not folder:
                return
        # Apple Music adds a second copy if the same song is sent twice, so check first.
        sent = set(self.settings.get("sent", []))
        again = [f for f in files if f in sent]
        if again:
            answer = messagebox.askyesnocancel(
                APP_NAME,
                f"{plural(len(again), 'song')} of these were sent before. Sending again can make "
                "duplicates in Apple Music.\n\nYes: send them again\nNo: skip those songs")
            if answer is None:
                return
            if answer is False:
                files = [f for f in files if f not in sent]
                if not files:
                    self.set_status("Nothing new to send.")
                    return
        copied = copy_files(files, folder)
        sent.update(files)
        self.settings["sent"] = sorted(sent)
        save_settings(self.settings)
        what = label or plural(copied, "song")
        self.set_status(f"Sent {what} to Apple Music / iTunes.")
        messagebox.showinfo(APP_NAME, f"Sent {plural(copied, 'song')} to Apple Music / iTunes.\n\n"
                                      "Next: connect your iPhone or iPod and sync it.")

    # ----- shared -----

    def refresh_all(self):
        self.refresh_library()
        self.refresh_playlists()
        names = self.playlist_names
        self.dl_playlist["values"] = names
        for combo in (self.send_pl, self.export_pl):
            combo["values"] = names
            if combo.get() not in names:
                combo.set(self.current_playlist or (names[0] if names else ""))
        self._update_auto_label()

    def on_close(self):
        if self.downloading and not messagebox.askyesno(APP_NAME, "A download is still running. Quit anyway?"):
            return
        self.root.destroy()


def selftest(outfile):
    """Check the packaged app has a working FFmpeg and yt-dlp, write the result as JSON, and exit.
    Used by the release build: gui.exe --selftest result.json"""
    import imageio_ffmpeg
    import yt_dlp
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    try:
        runs = subprocess.run([ffmpeg, "-version"], capture_output=True, timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except Exception:
        runs = False
    result = {"ffmpeg": ffmpeg, "ffmpeg_exists": os.path.exists(ffmpeg), "ffmpeg_runs": runs,
              "yt_dlp": yt_dlp.version.__version__, "tk": tk.TkVersion, "frozen": FROZEN,
              "version": APP_VERSION, "machine": platform.machine()}
    with open(outfile, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        selftest(sys.argv[2])
        return
    if FROZEN:
        os.makedirs(app_home(), exist_ok=True)
        os.chdir(app_home())
    utils.ensure_directories()
    # When started without a console (double-click on Windows), there is nowhere
    # for yt-dlp's messages to go, so send them to data/app.log instead.
    if sys.stdout is None or sys.stderr is None:
        log = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    if sys.platform == "win32":
        try:  # sharp text on high-resolution Windows screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    global SCALE
    if sys.platform != "darwin":
        SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
