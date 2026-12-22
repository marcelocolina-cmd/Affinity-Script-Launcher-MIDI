#!/usr/bin/env python3
"""
Affinity Script Launcher - end-user GUI to launch Affinity scripts via MCP.

Features:
- Resizable launcher with square buttons (icon fills button, name below).
- First launch starts with empty buttons labeled "empty".
- Right-click a button to set it up (assign script, icon, edit/save code/action).
- Left-click an assigned button runs the script in Affinity.
- Connect to Affinity MCP, with settings behind a "..." button.
- Save/Load button configurations.
- Optional always-on-top float mode.
- Button size options: Big, Small, and compact Small rows.
- Collapsible categories, starting with "default".
"""

from __future__ import annotations

import base64
import csv
import io
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid

try:
    import mido
except Exception:
    mido = None
from pathlib import Path
from typing import Any

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

HERE = Path(__file__).resolve().parent
IS_FROZEN = bool(getattr(sys, "frozen", False))
IS_MAC = sys.platform == "darwin"
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", HERE)) if IS_FROZEN else HERE
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else HERE


def make_button(parent, **kwargs):
    """Create a tk.Button with macOS-safe colors.

    On macOS Aqua, native buttons ignore custom backgrounds but keep custom
    foregrounds, which can produce white-on-white text. Use system colors there.
    """
    if IS_MAC:
        for key in ("bg", "fg", "activebackground", "activeforeground"):
            kwargs.pop(key, None)
        # Keep layout/padding but avoid flat dark rectangles on native widgets.
        if kwargs.get("relief") == "flat":
            kwargs.pop("relief", None)
    return make_button(parent, **kwargs)
# Build-time flag for portable distributions: start with no personal data.
PORTABLE_CLEAN_START = False
if IS_FROZEN:
    if sys.platform == "darwin":
        DATA_DIR = Path.home() / "Library" / "Application Support" / "Affinity Script Launcher"
    else:
        appdata = os.environ.get("APPDATA")
        DATA_DIR = (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "Affinity Script Launcher"
else:
    DATA_DIR = HERE

if str(BUNDLE_DIR) not in sys.path:
    sys.path.insert(0, str(BUNDLE_DIR))

from affinity_mcp_client import AffinityMCPClient, DEFAULT_HOST, DEFAULT_PORT, DEFAULT_SSE_PATH  # type: ignore

APP_TITLE = "Affinity Script Launcher - MIDI"
DEFAULT_CONFIG_NAME = "affinity_script_launcher_midi_config.json"
EMPTY_BUTTON_COUNT = 1
BUTTON_SIZE_LABELS = {"big": "Big", "small": "Small", "smaller": "Smaller", "small_rows": "Small rows"}
BUTTON_TILE_SIZES = {"big": 200, "small": 96, "smaller": 56, "small_rows": 64}
SCRIPT_EXTENSIONS = [("Script files", "*.js *.jsx *.mjs *.ts"), ("JavaScript", "*.js"), ("All files", "*.*")]
ICON_EXTENSIONS = [("Image files", "*.png *.ico *.gif *.bmp"), ("PNG", "*.png"), ("ICO", "*.ico"), ("All files", "*.*")]
ICON_CONNECT = "⚡"
ICON_SETTINGS = "⚙"
ICON_FLOAT = "📌"
ICON_SIZE = "▦"
ICON_SAVE = "💾"
ICON_LOAD = "📂"
ICON_FONT = ("Segoe UI Symbol", 11)
STYLES_TAB_ID = "__styles__"
FONTS_TAB_ID = "__fonts__"
MIDI_TAB_ID = "__midi__"
LOG_TAB_ID = "__log__"
TEXT_TAB_ID = "__text__"  # legacy alias
CHARACTER_TAB_ID = "__character__"
PARAGRAPH_TAB_ID = "__paragraph__"
TRANSFORM_TAB_ID = "__transform__"


class ToolTip:
    """Small hover tip for icon-only toolbar buttons."""

    def __init__(self, widget: tk.Widget, text: str, colors: dict | None = None, delay: int = 400):
        self.widget = widget
        self.text = text
        self.delay = delay
        self.after_id: str | None = None
        self.tipwindow: tk.Toplevel | None = None
        self.tip_label: tk.Label | None = None
        c = colors or {}
        self.bg = c.get("panel2", "#2f3140")
        self.fg = c.get("fg", "#f3f4f6")
        self.border = c.get("border", "#3a3d4a")
        widget.bind("<Enter>", self._schedule)
        widget.bind("<Leave>", self._hide)
        widget.bind("<ButtonPress>", self._hide)

    def configure(self, text: str) -> None:
        self.text = text
        if self.tip_label is not None:
            self.tip_label.configure(text=text)

    def _schedule(self, _event=None) -> None:
        self._hide()
        try:
            self.after_id = self.widget.after(self.delay, self._show)
        except Exception:
            pass

    def _hide(self, _event=None) -> None:
        try:
            if self.after_id:
                self.widget.after_cancel(self.after_id)
        except Exception:
            pass
        self.after_id = None
        if self.tipwindow is not None:
            try:
                self.tipwindow.destroy()
            except Exception:
                pass
            self.tipwindow = None
            self.tip_label = None

    def _show(self) -> None:
        if self.tipwindow is not None:
            return
        try:
            x = self.widget.winfo_rootx() + 12
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
            tw = tk.Toplevel(self.widget)
            tw.wm_overrideredirect(True)
            tw.attributes("-topmost", True)
            tw.geometry(f"+{x}+{y}")
            self.tip_label = tk.Label(
                tw, text=self.text, bg=self.bg, fg=self.fg,
                relief="solid", borderwidth=1, font=("Segoe UI", 9),
                padx=6, pady=3, justify=tk.LEFT
            )
            self.tip_label.pack()
            self.tipwindow = tw
        except Exception:
            self.tipwindow = None
            self.tip_label = None


def normalize_path(p: str) -> str:
    if not p:
        return ""
    try:
        return str(Path(p).resolve())
    except Exception:
        return str(p)


def encode_file_b64(path: str) -> str:
    if not path:
        return ""
    p = Path(path)
    if not p.exists() or not p.is_file():
        return ""
    try:
        raw = p.read_bytes()
    except Exception:
        return ""
    ext = p.suffix.lower().lstrip(".") or "bin"
    return ext + ":" + base64.b64encode(raw).decode("ascii")


def decode_file_b64(data: str) -> tuple[bytes, str]:
    if not data or ":" not in data:
        return b"", ""
    ext, b64 = data.split(":", 1)
    ext = "".join(ch for ch in ext.lower().strip() if ch.isalnum())[:10] or "bin"
    try:
        raw = base64.b64decode(b64.encode("ascii"), validate=False)
    except Exception:
        return b"", ""
    return raw, ext


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


class LauncherApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title(APP_TITLE)
        app_icon = BUNDLE_DIR / "Affinity Script Launcher.ico"
        if app_icon.exists():
            try:
                self.root.iconbitmap(str(app_icon))
            except Exception:
                pass
        self.root.geometry("760x420")
        self.root.minsize(220, 240)
        self.root.configure(bg="#1e1f25")

        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        self.config_path: Path = DATA_DIR / DEFAULT_CONFIG_NAME
        self.cfg: dict = {}
        self.buttons_data: list[dict] = []
        self.host = DEFAULT_HOST
        self.port = DEFAULT_PORT
        self.sse_path = DEFAULT_SSE_PATH

        self.client: AffinityMCPClient | None = None
        self.worker_queue: queue.Queue = queue.Queue()
        self._ui_log_queue: queue.Queue = queue.Queue()
        self._log_lines: list[str] = []
        self._log_max_lines = 1500
        self.icon_cache: dict[tuple[str, int], tk.PhotoImage] = {}
        self._empty_icon_cache: dict[int, tk.PhotoImage] = {}
        self.button_widgets: dict[str, tk.Widget] = {}
        self._tile_size = BUTTON_TILE_SIZES["small"]
        self.categories: list[dict] = [{"name": "default", "expanded": True}]
        self.category_content_frames: dict[str, tk.Frame] = {}
        self.category_button_ids: dict[str, list[str]] = {}
        self.button_size = "small"
        self.button_size_var = tk.StringVar(value="small")
        self.selected_category = "default"
        self.category_tab_canvas: tk.Canvas | None = None
        self.affinity_styles: dict = {"paragraph": [], "character": [], "group": [], "fetched_at": None}
        self.styles_loading = False
        # Drag/drop reorder state
        self._drag_btn_id: str | None = None
        self._drag_start_root: tuple[int, int] | None = None
        self._drag_active = False
        self._drag_moved = False
        self._drag_hover_btn_id: str | None = None

        self.status_var = tk.StringVar(value="Disconnected")
        self.always_on_top = False
        self._geom_save_after = None
        self._last_good_geometry = ""

        self._apply_style()
        self._build_ui()
        self._startup_complete = False
        self._load_config_file(self.config_path, silent=True)
        self._render_buttons()
        self.root.after(100, self._poll_worker_queue)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Configure>", self._on_root_configure)
        # Apply saved geometry after initial layout settles, then enable geometry saving.
        self.root.after(150, self._apply_startup_geometry)
        # Mirror console output into the in-app Log tab.
        self._install_stdout_tee()
        # Bind shortcuts and start MIDI listener for saved device/mappings.
        self._bind_shortcuts()
        self.root.after(250, self._restart_midi_listener)
        self.root.after(300, lambda: self.connect_async(quiet=True))

    # ---------------- Style / UI ----------------
    def _apply_style(self) -> None:
        self.colors = {
            "bg": "#1e1f25",
            "panel": "#272832",
            "panel2": "#2f3140",
            "surface": "#1a1b20",
            "fg": "#f3f4f6",
            "muted": "#a7abb7",
            "accent": "#4f8cff",
            "accent2": "#3a6fd6",
            "danger": "#d96c6c",
            "ok": "#6fdc8c",
            "border": "#3a3d4a",
        }
        c = self.colors
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["panel2"], borderwidth=0)
        style.configure("TFrame", background=c["bg"])
        style.configure("Panel.TFrame", background=c["panel"])
        style.configure("Surface.TFrame", background=c["surface"])
        style.configure("TLabel", background=c["bg"], foreground=c["fg"])
        style.configure("Panel.TLabel", background=c["panel"], foreground=c["fg"])
        style.configure("Muted.TLabel", background=c["bg"], foreground=c["muted"])
        style.configure("TButton", background=c["panel2"], foreground=c["fg"], padding=(10, 6), relief="flat")
        style.map("TButton",
                  background=[("active", c["accent2"]), ("pressed", c["accent2"])],
                  foreground=[("active", "white")])
        style.configure("Accent.TButton", background=c["accent"], foreground="white", padding=(12, 6), relief="flat")
        style.map("Accent.TButton",
                  background=[("active", c["accent2"]), ("pressed", c["accent2"])],
                  foreground=[("active", "white"), ("pressed", "white")])
        style.configure("Ghost.TButton", background=c["panel"], foreground=c["fg"], padding=(8, 6), relief="flat")
        style.map("Ghost.TButton", background=[("active", c["panel2"])])
        style.configure("TEntry", fieldbackground=c["panel2"], foreground=c["fg"], insertcolor=c["fg"], padding=4)
        style.configure("TCombobox", fieldbackground=c["panel2"], foreground=c["fg"], padding=4)

        # Scrollbars use the same dark palette as the rest of the launcher.
        scrollbar_style = dict(
            background=c["panel2"],
            troughcolor=c["surface"],
            bordercolor=c["border"],
            lightcolor=c["panel2"],
            darkcolor=c["panel2"],
            arrowcolor=c["muted"],
            gripcolor=c["muted"],
            relief="flat",
            borderwidth=0,
            arrowsize=12,
        )
        scrollbar_map = dict(
            background=[("active", c["accent"]), ("pressed", c["accent2"])],
            arrowcolor=[("active", c["fg"]), ("pressed", "white")],
            gripcolor=[("active", c["fg"])],
        )
        for sname in ("TScrollbar", "Vertical.TScrollbar", "Horizontal.TScrollbar"):
            style.configure(sname, **scrollbar_style)
            style.map(sname, **scrollbar_map)

        self.root.option_add("*TCombobox*Listbox.background", c["panel2"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["fg"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["accent"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "white")

    def _build_ui(self) -> None:
        c = self.colors

        # Main area: content on left, compact control rail on right.
        body = tk.Frame(self.root, bg=c["bg"], padx=4, pady=4)
        body.pack(fill=tk.BOTH, expand=True)

        main_row = tk.Frame(body, bg=c["bg"])
        main_row.pack(fill=tk.BOTH, expand=True)
        main_row.grid_columnconfigure(0, weight=1)
        main_row.grid_columnconfigure(1, weight=0, minsize=38)
        main_row.grid_rowconfigure(0, weight=1)

        # Scrollable canvas for buttons / styles
        canvas_wrap = tk.Frame(main_row, bg=c["surface"], highlightbackground=c["border"], highlightthickness=1)
        canvas_wrap.grid(row=0, column=0, sticky="nsew")

        self.canvas = tk.Canvas(canvas_wrap, bg=c["surface"], highlightthickness=0, bd=0)
        self.vscroll = ttk.Scrollbar(canvas_wrap, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vscroll.set)
        self.vscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.tiles_frame = tk.Frame(self.canvas, bg=c["surface"])
        self.canvas_window = self.canvas.create_window((0, 0), window=self.tiles_frame, anchor="nw")

        # Right rail: tool icons (vertical) + category tabs. Always visible.
        right_rail = tk.Frame(main_row, bg=c["bg"], width=40)
        right_rail.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        right_rail.grid_propagate(False)

        toolbar = tk.Frame(right_rail, bg=c["bg"])
        toolbar.pack(side=tk.TOP, fill=tk.X)

        self.connect_btn = make_button(
            toolbar, text=ICON_CONNECT, command=self.toggle_connect,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=2, pady=2, font=ICON_FONT, cursor="hand2"
        )
        self.connect_btn.pack(side=tk.TOP, fill=tk.X, pady=(0, 2))
        self.connect_tip = ToolTip(self.connect_btn, "Connect to Affinity", c)

        self.settings_btn = make_button(
            toolbar, text=ICON_SETTINGS, command=self.open_connect_settings,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=2, pady=2, font=ICON_FONT, cursor="hand2"
        )
        self.settings_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        ToolTip(self.settings_btn, "Settings", c)

        self.float_btn = make_button(
            toolbar, text=ICON_FLOAT, command=self.toggle_float,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=2, pady=2, font=ICON_FONT, cursor="hand2"
        )
        self.float_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        self.float_tip = ToolTip(self.float_btn, "Float above other windows", c)

        self.size_btn = tk.Menubutton(
            toolbar, text=ICON_SIZE,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=2, pady=2, font=ICON_FONT, cursor="hand2"
        )
        self.size_menu = tk.Menu(
            self.size_btn, tearoff=0, bg=c["panel2"], fg=c["fg"],
            activebackground=c["accent"], activeforeground="white", selectcolor=c["accent2"]
        )
        for _text, _mode in (
            ("Big", "big"),
            ("Small", "small"),
            ("Smaller", "smaller"),
            ("Small rows", "small_rows"),
        ):
            self.size_menu.add_radiobutton(
                label=_text, variable=self.button_size_var, value=_mode,
                command=lambda m=_mode: self.set_button_size(m)
            )
        self.size_btn.configure(menu=self.size_menu)
        self.size_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        self.size_tip = ToolTip(self.size_btn, "Button size: Small", c)

        self.save_btn = make_button(
            toolbar, text=ICON_SAVE, command=self.save_config_as,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=2, pady=2, font=ICON_FONT, cursor="hand2"
        )
        self.save_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        ToolTip(self.save_btn, "Save configuration as...", c)

        self.load_btn = make_button(
            toolbar, text=ICON_LOAD, command=self.load_config_dialog,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=2, pady=2, font=ICON_FONT, cursor="hand2"
        )
        self.load_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        ToolTip(self.load_btn, "Load configuration", c)

        self.undo_btn = make_button(
            toolbar, text="\u21B6", command=self.undo_affinity_async,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=2, pady=2, font=ICON_FONT, cursor="hand2"
        )
        self.undo_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        ToolTip(self.undo_btn, "Undo in Affinity", c)

        self.redo_btn = make_button(
            toolbar, text="\u21B7", command=self.redo_affinity_async,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=2, pady=2, font=ICON_FONT, cursor="hand2"
        )
        self.redo_btn.pack(side=tk.TOP, fill=tk.X, pady=2)
        ToolTip(self.redo_btn, "Redo in Affinity", c)

        tk.Frame(right_rail, bg=c["border"], height=1).pack(side=tk.TOP, fill=tk.X, pady=6)

        # Category tabs on the right (rotated 90 degrees).
        self.category_strip = tk.Frame(right_rail, bg=c["bg"])
        self.category_strip.pack(side=tk.TOP, fill=tk.BOTH, expand=True)

        self.tiles_frame.bind("<Configure>", self._on_tiles_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Button-3>", self._on_background_right_click)
        self.tiles_frame.bind("<Button-3>", self._on_background_right_click)

        # Bottom hint
        bottom = tk.Frame(self.root, bg=c["panel"], padx=6, pady=2)
        bottom.pack(fill=tk.X)
        self.info_var = tk.StringVar(value="Ready")
        tk.Label(bottom, textvariable=self.info_var, bg=c["panel"], fg=c["muted"], font=("Segoe UI", 8), anchor="w").pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.status_dot = tk.Label(bottom, text="\u25CF", bg=c["panel"], fg=c["danger"], font=("Segoe UI", 8))
        self.status_dot.pack(side=tk.RIGHT)
        self.status_label = tk.Label(bottom, textvariable=self.status_var, bg=c["panel"], fg=c["muted"], font=("Segoe UI", 8))
        self.status_label.pack(side=tk.RIGHT, padx=(0, 4))

    # ---------------- Button size ----------------
    def set_button_size(self, mode: str) -> None:
        mode = mode if mode in BUTTON_TILE_SIZES else "small"
        if mode == getattr(self, "button_size", "small"):
            return
        self.button_size = mode
        self._apply_button_size(render=True)
        self._auto_save()
        self.info_var.set(f"Button size: {BUTTON_SIZE_LABELS[mode]}")

    def _apply_button_size(self, render: bool = True) -> None:
        mode = getattr(self, "button_size", "small")
        if mode not in BUTTON_TILE_SIZES:
            mode = "small"
            self.button_size = mode
        self._tile_size = BUTTON_TILE_SIZES[mode]
        try:
            # Keep right-side tabs visible even when very small.
            rail_w = 52
            if mode == "big":
                min_w = 180 + rail_w
            elif mode == "smaller":
                min_w = 96 + rail_w
            elif mode == "small_rows":
                min_w = 140 + rail_w
            else:
                min_w = 140 + rail_w
            self.root.minsize(min_w, 160)
        except tk.TclError:
            pass
        var = getattr(self, "button_size_var", None)
        if var is not None:
            var.set(mode)
        btn = getattr(self, "size_btn", None)
        if btn is not None and btn.winfo_exists():
            btn.configure(text=ICON_SIZE)
        tip = getattr(self, "size_tip", None)
        if tip is not None:
            tip.configure(f"Button size: {BUTTON_SIZE_LABELS[mode]}")
        if render:
            self._render_buttons()

    # ---------------- Window float ----------------
    def toggle_float(self) -> None:
        self.always_on_top = not self.always_on_top
        self._apply_float_state()
        self._auto_save()
        self.info_var.set(
            "Floating above other windows." if self.always_on_top else "Floating disabled."
        )

    def _apply_float_state(self) -> None:
        try:
            self.root.attributes("-topmost", bool(self.always_on_top))
        except tk.TclError:
            pass
        btn = getattr(self, "float_btn", None)
        if btn is None or not btn.winfo_exists():
            return
        c = self.colors
        if self.always_on_top:
            btn.configure(text=ICON_FLOAT, bg=c["accent"], fg="white",
                          activebackground=c["accent2"], activeforeground="white",
                          relief="sunken")
        else:
            btn.configure(text=ICON_FLOAT, bg=c["panel2"], fg=c["fg"],
                          activebackground=c["border"], activeforeground="white",
                          relief="flat")
        tip = getattr(self, "float_tip", None)
        if tip is not None:
            tip.configure(
                "Disable floating" if self.always_on_top else "Float above other windows"
            )

    def _on_tiles_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        # Make the inner frame match canvas width for wrapping.
        self.canvas.itemconfigure(self.canvas_window, width=event.width)
        self._relayout_tiles()

    # ---------------- Status / background work ----------------
    def set_status(self, msg: str, ok: bool | None = None) -> None:
        self.status_var.set(msg)
        c = self.colors
        if ok is True:
            # Connected = "pressed"/active state (blue), like float button when on.
            self.status_dot.configure(fg=c["ok"])
            self.connect_btn.configure(bg=c["accent"], fg="white",
                                       activebackground=c["accent2"], activeforeground="white",
                                       relief="sunken")
            if hasattr(self, "connect_tip"):
                self.connect_tip.configure("Disconnect from Affinity")
        elif ok is False:
            # Disconnected = not pressed (dark/black), like float button when off.
            self.status_dot.configure(fg=c["danger"])
            self.connect_btn.configure(bg=c["panel2"], fg=c["fg"],
                                       activebackground=c["border"], activeforeground="white",
                                       relief="flat")
            if hasattr(self, "connect_tip"):
                self.connect_tip.configure("Connect to Affinity")
        else:
            # transitional
            self.status_dot.configure(fg="#e0c36a")
        # Don't overwrite info_var here; callers set it explicitly when needed.

    def _install_stdout_tee(self) -> None:
        """Mirror process stdout/stderr lines into the in-app Log tab."""
        if getattr(self, "_stdout_tee_installed", False):
            return
        try:
            import sys, io
            app = self
            class _Tee(io.TextIOBase):
                def __init__(self, orig):
                    self._orig = orig
                    self._buf = ""
                def write(self, s):
                    try:
                        n = self._orig.write(s)
                    except Exception:
                        n = len(s)
                    try:
                        self._buf += str(s)
                        while "\n" in self._buf:
                            line, self._buf = self._buf.split("\n", 1)
                            line = line.rstrip("\r")
                            if line:
                                q = getattr(app, "_ui_log_queue", None)
                                if q is not None:
                                    q.put(line)
                    except Exception:
                        pass
                    return n
                def flush(self):
                    try:
                        self._orig.flush()
                    except Exception:
                        pass
                def isatty(self):
                    try:
                        return bool(getattr(self._orig, "isatty", lambda: False)())
                    except Exception:
                        return False
            sys.stdout = _Tee(sys.stdout)
            sys.stderr = _Tee(sys.stderr)
            self._stdout_tee_installed = True
        except Exception:
            pass

    def _poll_worker_queue(self) -> None:
        try:
            while True:
                fn = self.worker_queue.get_nowait()
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        except queue.Empty:
            pass
        # Drain UI log queue (stdout tee / midi log) into in-memory buffer and live Log tab.
        try:
            drained = []
            q = self._ui_log_queue
            while True:
                try:
                    drained.append(str(q.get_nowait()))
                except queue.Empty:
                    break
            if drained:
                self._log_lines.extend(drained)
                if len(self._log_lines) > self._log_max_lines:
                    self._log_lines = self._log_lines[-self._log_max_lines:]
                # Append to visible log widget if the Log tab is active.
                w = getattr(self, "_log_text_widget", None)
                if w is not None:
                    try:
                        if int(w.winfo_exists()):
                            at_end = True
                            try:
                                at_end = float(w.index("@0,%d linestart" % max(0, w.winfo_height()-1)).split('.')[0]) >= float(w.index("end-1c").split('.')[0]) - 2
                            except Exception:
                                at_end = True
                            state = str(w.cget("state"))
                            w.configure(state="normal")
                            w.insert("end", "\n".join(drained) + "\n")
                            # Trim widget size too
                            try:
                                lines = int(float(w.index("end-1c").split('.')[0]))
                                if lines > self._log_max_lines:
                                    w.delete("1.0", f"{lines - self._log_max_lines}.0")
                            except Exception:
                                pass
                            if at_end:
                                w.see("end")
                            w.configure(state=state)
                    except Exception:
                        pass
        except Exception:
            pass
        self.root.after(100, self._poll_worker_queue)

    def run_bg(self, work, on_done=None) -> None:
        def runner():
            try:
                result = work()
                err = None
                tb = None
            except Exception as e:
                result = None
                err = e
                tb = traceback.format_exc()

            def done():
                if err is not None:
                    self.info_var.set(f"Error: {err}")
                    print(tb)
                    if on_done:
                        on_done(None, err)
                else:
                    if on_done:
                        on_done(result, None)

            self.worker_queue.put(done)

        threading.Thread(target=runner, daemon=True).start()
    # ---------------- Config ----------------
    def _is_empty_button(self, btn: dict) -> bool:
        return not str(btn.get("source") or "").strip() and not str(btn.get("script") or "").strip()

    def _ensure_empty_button(self, category: str | None = None) -> None:
        # Ensure there is always one empty placeholder button to add a new action.
        if not self.categories:
            self.categories = [{"name": "default", "expanded": True}]
        cat = category or (self.categories[0].get("name") if self.categories else "default") or "default"
        cat = str(cat)
        if cat in {STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID, FONTS_TAB_ID, MIDI_TAB_ID}:
            return
        # Remove extra empty buttons in this category (keep one, prefer last).
        empties = [b for b in self.buttons_data if (b.get("category") or "default") == cat and self._is_empty_button(b)]
        if len(empties) > 1:
            keep = empties[-1]
            self.buttons_data = [b for b in self.buttons_data if not ((b.get("category") or "default") == cat and self._is_empty_button(b) and b is not keep)]
            empties = [keep]
        if not empties:
            self.buttons_data.append({
                "id": uuid.uuid4().hex[:10],
                "label": "empty",
                "script": "",
                "source": "",
                "icon": "",
                "icon_data": "",
                "category": cat,
            })
        else:
            # Keep the empty button at the bottom of its category.
            empty = empties[0]
            rest = [b for b in self.buttons_data if b is not empty]
            # find last index of this category in rest
            insert_at = len(rest)
            for i in range(len(rest) - 1, -1, -1):
                if (rest[i].get("category") or "default") == cat:
                    insert_at = i + 1
                    break
            rest.insert(insert_at, empty)
            self.buttons_data = rest

    def default_config(self) -> dict:
        return {
            "version": 1,
            "host": DEFAULT_HOST,
            "port": DEFAULT_PORT,
            "sse_path": DEFAULT_SSE_PATH,
            "always_on_top": False,
            "button_size": "small",
            "categories": [{"name": "default", "expanded": True}],
            "buttons": [
                {
                    "id": uuid.uuid4().hex[:10],
                    "label": "empty",
                    "script": "",
                    "source": "",
                    "icon": "",
                    "icon_data": "",
                    "category": "default",
                }
                for _ in range(EMPTY_BUTTON_COUNT)
            ],
        }

    def _load_config_file(self, path: Path, silent: bool = False) -> None:
        data = load_json(path) if path.exists() else self.default_config()
        if not isinstance(data, dict):
            data = self.default_config()
        self.cfg = data
        self.host = str(data.get("host") or DEFAULT_HOST)
        self.port = int(data.get("port") or DEFAULT_PORT)
        self.sse_path = str(data.get("sse_path") or DEFAULT_SSE_PATH)
        self.always_on_top = bool(data.get("always_on_top", False))
        mode = str(data.get("button_size") or "small")
        self.button_size = mode if mode in BUTTON_TILE_SIZES else "small"
        selected = str(data.get("selected_category") or "default")
        self.selected_category = selected
        if not isinstance(self.cfg.get("shortcuts"), dict):
            self.cfg["shortcuts"] = {}
        if not isinstance(self.cfg.get("midi_mappings"), dict):
            self.cfg["midi_mappings"] = {}
        if not isinstance(self.cfg.get("midi_device"), str):
            self.cfg["midi_device"] = ""
        if not isinstance(self.cfg.get("clara_csv_path"), str):
            self.cfg["clara_csv_path"] = ""
        self._apply_float_state()
        self._apply_button_size(render=False)
        raw_buttons = data.get("buttons") or []
        self.buttons_data = []
        for b in raw_buttons:
            if not isinstance(b, dict):
                continue
            self.buttons_data.append({
                "id": str(b.get("id") or uuid.uuid4().hex[:10]),
                "label": str(b.get("label") or "empty"),
                "script": str(b.get("script") or ""),
                "source": str(b.get("source") or ""),
                "icon": str(b.get("icon") or ""),
                "icon_data": str(b.get("icon_data") or ""),
                "category": str(b.get("category") or "default"),
            })

        cats: list[dict] = []
        seen: set[str] = set()
        raw_categories = data.get("categories")
        if isinstance(raw_categories, list):
            for item in raw_categories:
                if isinstance(item, dict):
                    name = str(item.get("name") or "").strip()
                    expanded = bool(item.get("expanded", True))
                else:
                    name = str(item).strip()
                    expanded = True
                if not name or str(name).strip().lower() == "text tools":
                    continue
                if name not in seen:
                    cats.append({"name": name, "expanded": expanded})
                    seen.add(name)
        special_ids = {STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID, FONTS_TAB_ID, MIDI_TAB_ID}
        for b in self.buttons_data:
            name = b.get("category") or "default"
            if str(name).strip().lower() == "text tools" or str(name) in special_ids:
                b["category"] = "default"
                name = "default"
            if name not in seen:
                cats.append({"name": name, "expanded": True})
                seen.add(name)
        if "default" not in seen:
            cats.insert(0, {"name": "default", "expanded": True})
            seen.add("default")
        cats.sort(key=lambda c: (c["name"] != "default", c["name"].lower()))
        self.categories = cats
        names = [c.get("name") for c in self.categories]
        if self.selected_category not in names and self.selected_category not in (STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID, FONTS_TAB_ID, MIDI_TAB_ID):
            self.selected_category = names[0] if names else "default"
        self.config_path = path
        # Always keep one empty placeholder button per category.
        for cat in self.categories:
            self._ensure_empty_button(str(cat.get("name") or "default"))
        if not silent:
            self.info_var.set(f"Loaded: {path.name}")
        self._render_buttons()
        geom = data.get("geometry")
        if geom and getattr(self, "_startup_complete", False):
            self._apply_geometry(str(geom))

    def save_config(self, silent: bool = False) -> None:
        self._save_config_file(self.config_path, silent=silent)

    def _save_config_file(self, path: Path, silent: bool = False) -> None:
        data = {
            "version": 1,
            "host": self.host,
            "port": int(self.port),
            "sse_path": self.sse_path,
            "always_on_top": bool(self.always_on_top),
            "button_size": self.button_size,
            "selected_category": self.selected_category,
            "geometry": self._safe_geometry(),
            "categories": self.categories,
            "buttons": self.buttons_data,
            "shortcuts": self.cfg.get("shortcuts", {}) if isinstance(self.cfg.get("shortcuts"), dict) else {},
            "midi_mappings": self.cfg.get("midi_mappings", {}) if isinstance(self.cfg.get("midi_mappings"), dict) else {},
            "midi_device": self.cfg.get("midi_device", "") if isinstance(self.cfg.get("midi_device"), str) else "",
            "clara_csv_path": self.cfg.get("clara_csv_path", "") if isinstance(self.cfg.get("clara_csv_path"), str) else "",
        }
        save_json(path, data)
        self.config_path = path
        if not silent:
            self.info_var.set(f"Saved: {path.name}")

    def save_config_as(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Save launcher configuration",
            initialdir=str(self.config_path.parent),
            initialfile=self.config_path.name,
            defaultextension=".json",
            filetypes=[("Launcher config", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            self._save_config_file(Path(path))
        except Exception as e:
            messagebox.showerror("Save", f"Could not save configuration:\n{e}", parent=self.root)

    def load_config_dialog(self) -> None:
        path = filedialog.askopenfilename(
            title="Load launcher configuration",
            initialdir=str(self.config_path.parent),
            filetypes=[("Launcher config", "*.json"), ("All files", "*.*")]
        )
        if not path:
            return
        try:
            self._load_config_file(Path(path), silent=False)
        except Exception as e:
            messagebox.showerror("Load", f"Could not load configuration:\n{e}", parent=self.root)

    # ---------------- Connection ----------------
    def toggle_connect(self) -> None:
        if self.client is None:
            self.connect_async()
        else:
            self.disconnect()

    def connect_async(self, quiet: bool = False) -> None:
        if self.client is not None:
            self.set_status("Connected", True)
            return
        host, port, sse_path = self.host, int(self.port), self.sse_path
        self.set_status("Connecting...", None)
        if not quiet:
            self.info_var.set(f"Connecting to {host}:{port}{sse_path} ...")
        self.connect_btn.configure(state=tk.DISABLED)

        def work():
            client = AffinityMCPClient(host=host, port=port, sse_path=sse_path)
            client.connect()
            init = client.initialize()
            return client, init

        def done(result, err):
            self.connect_btn.configure(state=tk.NORMAL)
            if err:
                self.client = None
                self.set_status("Disconnected", False)
                if quiet:
                    # Startup auto-connect: no popup, just a clear status.
                    self.info_var.set("Not connected. Start Affinity (MCP enabled), then click Connect.")
                else:
                    self.info_var.set("Not connected.")
                    messagebox.showerror(
                        "Connect",
                        "Could not connect to Affinity MCP.\n\n"
                        f"{err}\n\n"
                        "Make sure Affinity is running and MCP is enabled.",
                        parent=self.root,
                    )
                return
            client, init = result
            self.client = client
            server = (init.get("result") or {}).get("serverInfo") if isinstance(init, dict) else None
            name = server.get("name") if isinstance(server, dict) else "Affinity MCP"
            self.set_status("Connected", True)
            self.info_var.set("")  # connected, no message

            # Read preamble/docs in background (required by Affinity MCP before execute_script).
            def preamble_work():
                return self._read_preamble(client)

            def preamble_done(res2, err2):
                # Keep UI quiet on success; only note if preamble couldn't be confirmed.
                if err2:
                    self.info_var.set("Connected (preamble will retry on first run)")

            self.run_bg(preamble_work, preamble_done)

        self.run_bg(work, done)

    def disconnect(self) -> None:
        client = self.client
        self.client = None
        if client:
            try:
                client.close()
            except Exception:
                pass
        self.set_status("Disconnected", False)

    def open_connect_settings(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Launcher settings")
        win.configure(bg=self.colors["bg"])
        win.transient(self.root)
        if self.always_on_top:
            try:
                win.attributes("-topmost", True)
            except tk.TclError:
                pass
        win.grab_set()
        win.resizable(False, False)

        frm = tk.Frame(win, bg=self.colors["bg"], padx=16, pady=16)
        frm.pack(fill=tk.BOTH, expand=True)

        tk.Label(frm, text="Affinity MCP connection", bg=self.colors["bg"], fg=self.colors["fg"],
                 font=("Segoe UI", 11, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))

        host_var = tk.StringVar(value=self.host)
        port_var = tk.StringVar(value=str(self.port))
        sse_var = tk.StringVar(value=self.sse_path)

        def row(r, label, var, width=28):
            tk.Label(frm, text=label, bg=self.colors["bg"], fg=self.colors["muted"], font=("Segoe UI", 9)).grid(row=r, column=0, sticky="w", pady=6)
            e = tk.Entry(frm, textvariable=var, width=width, bg=self.colors["panel2"], fg=self.colors["fg"],
                         insertbackground=self.colors["fg"], relief="flat", highlightthickness=1,
                         highlightbackground=self.colors["border"], highlightcolor=self.colors["accent"])
            e.grid(row=r, column=1, sticky="we", pady=6, padx=(10, 0))
            return e

        row(1, "Host", host_var)
        row(2, "Port", port_var)
        row(3, "SSE path", sse_var)
        frm.columnconfigure(1, weight=1)

        size_display = {label: mode for mode, label in BUTTON_SIZE_LABELS.items()}
        size_var = tk.StringVar(value=BUTTON_SIZE_LABELS.get(self.button_size, "Small"))
        tk.Label(frm, text="Button size", bg=self.colors["bg"], fg=self.colors["muted"],
                 font=("Segoe UI", 9)).grid(row=4, column=0, sticky="w", pady=6)
        ttk.Combobox(
            frm, textvariable=size_var, values=list(BUTTON_SIZE_LABELS.values()),
            state="readonly", width=18
        ).grid(row=4, column=1, sticky="w", pady=6, padx=(10, 0))

        ttk.Separator(frm, orient=tk.HORIZONTAL).grid(
            row=5, column=0, columnspan=2, sticky="ew", pady=(12, 8)
        )
        float_var = tk.BooleanVar(value=self.always_on_top)
        tk.Checkbutton(
            frm, text="Float above other windows (always on top)",
            variable=float_var, bg=self.colors["bg"], fg=self.colors["fg"],
            selectcolor=self.colors["panel2"], activebackground=self.colors["bg"],
            activeforeground=self.colors["fg"], highlightthickness=0,
            font=("Segoe UI", 9)
        ).grid(row=6, column=0, columnspan=2, sticky="w")

        btns = tk.Frame(frm, bg=self.colors["bg"])
        btns.grid(row=7, column=0, columnspan=2, sticky="e", pady=(14, 0))

        def save():
            try:
                host = host_var.get().strip() or DEFAULT_HOST
                port = int(port_var.get().strip() or DEFAULT_PORT)
                sse = sse_var.get().strip() or DEFAULT_SSE_PATH
            except Exception as e:
                messagebox.showerror("Settings", f"Invalid value: {e}", parent=win)
                return
            self.host, self.port, self.sse_path = host, port, sse
            self.always_on_top = bool(float_var.get())
            self.button_size = size_display.get(size_var.get(), "small")
            self._apply_float_state()
            self._apply_button_size(render=True)
            self._auto_save()
            self.info_var.set("Settings updated.")
            win.destroy()

        make_button(btns, text="Cancel", command=win.destroy, bg=self.colors["panel2"], fg=self.colors["fg"],
                  relief="flat", padx=12, pady=6).pack(side=tk.LEFT, padx=(0, 8))
        make_button(btns, text="Save", command=save, bg=self.colors["accent"], fg="white",
                  activebackground=self.colors["accent2"], activeforeground="white",
                  relief="flat", padx=12, pady=6).pack(side=tk.LEFT)

        win.update_idletasks()
        x = self.root.winfo_rootx() + 80
        y = self.root.winfo_rooty() + 60
        win.geometry(f"+{x}+{y}")

    # ---------------- MCP preamble + run ----------------
    def _read_preamble(self, client: AffinityMCPClient) -> str:
        errors: list[str] = []
        successes: list[str] = []

        def call_tool(tname: str, args: dict) -> tuple[bool, Any]:
            try:
                res = client.request("tools/call", {"name": tname, "arguments": args}, timeout=120)
                result_obj = res.get("result") if isinstance(res, dict) else None
                is_error = bool(res.get("error")) if isinstance(res, dict) else True
                if isinstance(result_obj, dict) and result_obj.get("isError"):
                    is_error = True
                return (not is_error), res
            except Exception as e:
                return False, str(e)

        # List available tools
        tools_available: set[str] = set()
        tools: list[dict] = []
        try:
            lr = client.request("tools/list", {})
            tools = ((lr.get("result") or {}).get("tools") or []) if isinstance(lr, dict) else []
            tools_available = {t.get("name") for t in tools if t.get("name")}
        except Exception as e:
            errors.append(f"tools/list: {e}")

        # 1) resources
        try:
            rr = client.request("resources/list", {})
            resources = ((rr.get("result") or {}).get("resources") or []) if isinstance(rr, dict) else []
            preamble = [r for r in resources if "preamble" in ((r.get("uri") or "") + " " + (r.get("name") or "")).lower()]
            for r in (preamble or resources):
                uri = r.get("uri")
                if not uri:
                    continue
                try:
                    read = client.request("resources/read", {"uri": uri})
                    if isinstance(read, dict) and not read.get("error"):
                        successes.append(f"resources/read {uri}")
                except Exception:
                    pass
        except Exception:
            pass

        # 2) Affinity SDK documentation (this is what this server exposes)
        if "list_sdk_documentation" in tools_available and "read_sdk_documentation_topic" in tools_available:
            topics: list[str] = []
            try:
                list_res = client.request("tools/call", {"name": "list_sdk_documentation", "arguments": {}}, timeout=120)
                result_obj = list_res.get("result") if isinstance(list_res, dict) else None
                if isinstance(result_obj, dict):
                    for c in (result_obj.get("content") or []):
                        if isinstance(c, dict) and isinstance(c.get("text"), str):
                            for line in c["text"].splitlines():
                                line = line.strip().strip("-*# \t`")
                                if not line:
                                    continue
                                token = line.split(":")[0].split()[0].strip() if line.split(":")[0].split() else ""
                                if token and len(token) <= 60 and all(ch.isalnum() or ch in "-_." for ch in token):
                                    topics.append(token)
            except Exception:
                pass
            for cand in ["preamble", "overview", "getting-started", "introduction", "scripting", "api"]:
                topics.append(cand)
            seen = set()
            uniq = []
            for t in topics:
                k = t.lower()
                if k not in seen:
                    seen.add(k); uniq.append(t)
            for topic in uniq[:25]:
                for key in ("topic", "name", "id", "slug", "title"):
                    ok, _ = call_tool("read_sdk_documentation_topic", {key: topic})
                    if ok:
                        successes.append(f"read_sdk_documentation_topic({{{key!r}:{topic!r}}})")
                        break

        # 3) Generic doc/hint tools
        for t in tools:
            name = t.get("name") or ""
            hay = (name + " " + (t.get("description") or "")).lower()
            if not any(k in hay for k in ("preamble", "documentation", "topic", "hint", "guide", "docs")):
                continue
            schema = t.get("inputSchema") or {}
            props = schema.get("properties") or {}
            arg_key = None
            for key in ("topic", "name", "id", "doc", "documentation", "hint", "key", "section", "type"):
                if key in props:
                    arg_key = key
                    break
            if arg_key is None and len(props) == 1:
                arg_key = next(iter(props.keys()))
            enum_values = []
            if arg_key and isinstance(props.get(arg_key), dict):
                ev = props[arg_key].get("enum")
                if isinstance(ev, list):
                    enum_values = [str(v) for v in ev]
            values = enum_values or (["preamble", "overview", "getting-started", "introduction", "scripting"] if arg_key else [None])
            if not props:
                values = [None]
            for v in values[:20]:
                args = {} if (arg_key is None or v is None) else {arg_key: v}
                ok, _ = call_tool(name, args)
                if ok:
                    successes.append(f"{name}({args})")

        if successes:
            # unique-ish
            out = []
            seen = set()
            for s in successes:
                if s not in seen:
                    seen.add(s); out.append(s)
            return "; ".join(out[:8])
        raise RuntimeError("Could not read Affinity MCP preamble/docs. " + ("; ".join(errors[:5])))
    def run_source_async(self, source: str, label: str = "Script") -> None:
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root)
            return
        if not (source or "").strip():
            messagebox.showwarning("No script", "This button has no script code yet.", parent=self.root)
            return
        name = label or "Script"
        self.info_var.set(f"Running: {name} ...")

        def work():
            res = self._execute_source(self.client, source)
            return "execute_script", None, res

        def done(result, err):
            if err:
                self.info_var.set(f"Error: {err}")
                messagebox.showerror("Run script", f"Could not run script:\n{err}", parent=self.root)
                return
            _tool_name, _preamble_note, res = result
            is_error, msg, joined = self._mcp_result_error(res)
            if is_error:
                self.info_var.set(f"Error: {msg[:120]}")
                messagebox.showerror("Run script", f"{name}:\n\n{msg}\n\n{joined[:1500]}", parent=self.root)
            else:
                self.info_var.set(f"Ran: {name}")

        self.run_bg(work, done)

    def run_script_async(self, script_path: str, label: str = "") -> None:
        # Backward-compat wrapper (older code paths). Prefer embedded source.
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root)
            return
        script_path = normalize_path(script_path)
        if not script_path or not Path(script_path).exists():
            messagebox.showerror("Run script", f"Script file not found:\n{script_path}", parent=self.root)
            return
        name = label or Path(script_path).name
        try:
            source = Path(script_path).read_text(encoding="utf-8")
        except Exception:
            source = Path(script_path).read_text(encoding="utf-8", errors="replace")
        self.run_source_async(source, label=name)

    def undo_affinity_async(self) -> None:
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root)
            return
        self.info_var.set("Undo in Affinity...")

        def work():
            source = r"""
try {
  const { Document } = require('/document.js');
  let doc = Document.current || (Document.all && Document.all[0]);
  if (!doc) throw new Error('No active Affinity document.');
  let can = true;
  try { if (typeof doc.canUndo === 'function') can = !!doc.canUndo(); else if (doc.canUndo !== undefined) can = !!doc.canUndo; } catch(e) {}
  if (!can) { console.log('__UNDO__nothing'); return; }
  const r = doc.undo();
  console.log('__UNDO__ok:' + String(r));
} catch(e) {
  console.log('__UNDO__err:' + String(e && e.message ? e.message : e));
}
"""
            res = self._execute_source(self.client, source)
            is_error, msg, joined = self._mcp_result_error(res)
            if is_error:
                raise RuntimeError(msg + ("\n" + joined if joined and joined != msg else ""))
            return joined

        def done(result, err):
            if err:
                self.info_var.set(f"Undo error: {err}")
                return
            txt = str(result or "")
            if "__UNDO__nothing" in txt:
                self.info_var.set("Nothing to undo in Affinity.")
            elif "__UNDO__err:" in txt:
                self.info_var.set("Undo failed: " + txt.split("__UNDO__err:",1)[1].splitlines()[0][:120])
            else:
                self.info_var.set("Undo sent to Affinity.")

        self.run_bg(work, done)

    def _is_session_lost_error(self, err: Exception) -> bool:
        msg = str(err).lower()
        return ("session not found" in msg
                or "404" in msg and "session" in msg
                or "not connected" in msg
                or "connection aborted" in msg
                or "connection reset" in msg
                or "broken pipe" in msg
                or "eoferror" in msg
                or "winerror 10054" in msg)

    def _reset_client(self) -> None:
        client = self.client
        self.client = None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    def _ensure_client(self) -> AffinityMCPClient:
        if self.client is not None:
            return self.client
        host = (self.host_var.get() or DEFAULT_HOST).strip() or DEFAULT_HOST
        port = int((self.port_var.get() or str(DEFAULT_PORT)).strip() or DEFAULT_PORT)
        sse_path = (self.path_var.get() or DEFAULT_SSE_PATH).strip() or DEFAULT_SSE_PATH
        if not sse_path.startswith("/"):
            sse_path = "/" + sse_path
        client = AffinityMCPClient(host=host, port=port, sse_path=sse_path)
        client.connect()
        client.initialize()
        self.client = client
        return client

    def _mcp_result_error(self, res: Any) -> tuple[bool, str, str]:
        is_error = False
        error_text = ""
        if isinstance(res, dict) and res.get("error"):
            is_error = True
            error_text = str(res.get("error"))
        result_obj = res.get("result") if isinstance(res, dict) else None
        if isinstance(result_obj, dict) and result_obj.get("isError"):
            is_error = True
        texts: list[str] = []
        if isinstance(result_obj, dict):
            for c in (result_obj.get("content") or []):
                if isinstance(c, dict) and isinstance(c.get("text"), str):
                    texts.append(c.get("text"))
        joined = "\n".join(texts).strip()
        if joined:
            lower = joined.lower()
            if (lower.startswith("syntaxerror") or lower.startswith("referenceerror") or lower.startswith("typeerror")
                    or lower.startswith("error") or lower.startswith("exception")
                    or "\nsyntaxerror:" in lower or "\nreferenceerror:" in lower or "\ntypeerror:" in lower):
                is_error = True
                error_text = joined.splitlines()[0][:300]
        msg = error_text or (joined.splitlines()[0][:300] if joined else "Script reported an error.")
        return is_error, msg, joined

    def _execute_source(self, _client: AffinityMCPClient, source: str) -> dict:
        def do_call(client: AffinityMCPClient) -> dict:
            tools_res = client.request("tools/list", {})
            tools = ((tools_res.get("result") or {}).get("tools") or []) if isinstance(tools_res, dict) else []
            tool = None
            for t in tools:
                if t.get("name") == "execute_script":
                    tool = t
                    break
            if tool is None:
                for t in tools:
                    n = (t.get("name") or "").lower()
                    if "execute" in n and "script" in n:
                        tool = t
                        break
            if tool is None:
                tool = {"name": "execute_script", "inputSchema": {"properties": {"script": {"type": "string"}}}}
            schema = tool.get("inputSchema") or {}
            props = schema.get("properties") or {}
            arg_key = "script" if "script" in props else (next(iter(props.keys())) if len(props) == 1 else "script")
            args = {arg_key: source}
            res = client.request("tools/call", {"name": tool["name"], "arguments": args}, timeout=300)

            def is_preamble_error(resp):
                if not isinstance(resp, dict):
                    return False
                ro = resp.get("result") or {}
                if not isinstance(ro, dict) or not ro.get("isError"):
                    return False
                texts = []
                for c in (ro.get("content") or []):
                    if isinstance(c, dict) and isinstance(c.get("text"), str):
                        texts.append(c.get("text"))
                joined = "\n".join(texts).lower()
                return ("preamble" in joined and "read" in joined)

            if is_preamble_error(res):
                self._read_preamble(client)
                res = client.request("tools/call", {"name": tool["name"], "arguments": args}, timeout=300)
            return res

        client = self.client or _client
        try:
            return do_call(client)
        except Exception as e:
            if not self._is_session_lost_error(e):
                raise
            # MCP session expired/disconnected; reconnect once and retry.
            self._reset_client()
            client = self._ensure_client()
            try:
                self._read_preamble(client)
            except Exception:
                pass
            return do_call(client)

    def _styles_script(self) -> str:
        return r"""
const app = require('/application.js');
try {
  let doc = null;
  try {
    const { Document } = require('/document.js');
    if (Document) {
      try { if (!doc) doc = Document.current; } catch (e) {}
      try { if (!doc && typeof Document.getActiveDocument === 'function') doc = Document.getActiveDocument(); } catch (e) {}
      try { if (!doc && typeof Document.activeDocument === 'function') doc = Document.activeDocument(); } catch (e) {}
      try { if (!doc && Document.activeDocument) doc = Document.activeDocument; } catch (e) {}
      try { if (!doc && Document.all && Document.all.length) doc = Document.all[0]; } catch (e) {}
    }
  } catch (e) {}
  try { if (!doc && app && app.documents && app.documents.current) doc = app.documents.current; } catch (e) {}
  try { if (!doc && app && typeof app.activeDocument === 'function') doc = app.activeDocument(); } catch (e) {}
  try { if (!doc && app && app.activeDocument) doc = app.activeDocument; } catch (e) {}
  try { if (!doc && app && app.documents && app.documents.length) doc = app.documents[0]; } catch (e) {}
  if (!doc) throw new Error('No active Affinity document. Open a document in Affinity and try again.');
  const out = {paragraph: [], character: [], group: []};
  function names(items) {
    const res = [];
    if (!items) return res;
    for (const it of items) {
      try {
        const n = (typeof it === 'string') ? it : (it && (it.name || it.label || it.id));
        if (n) res.push(String(n));
      } catch (e) {}
    }
    return res;
  }
  function tryGet(obj, methods) {
    for (const m of methods) {
      try {
        if (obj && typeof obj[m] === 'function') {
          const v = obj[m]();
          if (v && (Array.isArray(v) || typeof v.length === 'number')) return Array.from(v);
        }
      } catch (e) {}
      try {
        if (obj && obj[m] && (Array.isArray(obj[m]) || typeof obj[m].length === 'number')) return Array.from(obj[m]);
      } catch (e) {}
    }
    return null;
  }
  function collectNames(target, methods) {
    const res = [];
    const seen = new Set();
    function add(v) {
      const name = (v === undefined || v === null) ? '' : String((typeof v === 'object' && v !== null) ? (v.name || v.label || v.styleName || v.id || '') : v).trim();
      if (name && name !== 'No Style' && !seen.has(name)) { seen.add(name); res.push(name); }
    }
    function walk(v) {
      if (v === undefined || v === null) return;
      if (typeof v === 'string') { add(v); return; }
      if (Array.isArray(v) || typeof v.length === 'number') {
        try { for (const it of Array.from(v)) walk(it); return; } catch (e) {}
      }
      if (typeof v === 'object') { add(v); return; }
    }
    for (const m of methods) {
      try {
        let v = null;
        if (target && typeof target[m] === 'function') v = target[m]();
        else if (target && target[m] !== undefined) v = target[m];
        walk(v);
      } catch (e) {}
    }
    return res;
  }
  function collectStyleObjects(target, methods) {
    const res = [];
    function walk(v) {
      if (v === undefined || v === null) return;
      if (Array.isArray(v) || (typeof v === 'object' && typeof v.length === 'number' && typeof v !== 'string')) {
        try { for (const it of Array.from(v)) walk(it); } catch (e) {}
        return;
      }
      if (typeof v === 'object') { res.push(v); }
      else if (typeof v === 'string') { res.push({name: v}); }
    }
    for (const m of methods) {
      try {
        let v = null;
        if (target && typeof target[m] === 'function') v = target[m]();
        else if (target && target[m] !== undefined) v = target[m];
        walk(v);
      } catch (e) {}
    }
    return res;
  }
  function styleKind(obj) {
    // Try to classify a style object as paragraph/character/group.
    const vals = [];
    for (const k of ['type','styleType','kind','textStyleType','category']) {
      try { if (obj && obj[k] !== undefined && obj[k] !== null) vals.push(String(obj[k]).toLowerCase()); } catch(e) {}
    }
    try { if (obj && obj.isParagraphStyle === true) vals.push('paragraph'); } catch(e) {}
    try { if (obj && obj.isCharacterStyle === true) vals.push('character'); } catch(e) {}
    try { if (obj && obj.isGroupStyle === true) vals.push('group'); } catch(e) {}
    const joined = vals.join(' ');
    if (/paragraph|para/.test(joined)) return 'paragraph';
    if (/character|char|glyph/.test(joined)) return 'character';
    if (/group/.test(joined)) return 'group';
    return '';
  }
  function styleName(obj) {
    try {
      if (obj === undefined || obj === null) return '';
      if (typeof obj === 'string') return obj.trim();
      for (const k of ['name','label','styleName','id']) {
        if (obj[k] !== undefined && obj[k] !== null) {
          const s = String(obj[k]).trim();
          if (s) return s;
        }
      }
    } catch(e) {}
    return '';
  }
  function addName(list, seen, v) {
    const name = (v === undefined || v === null) ? '' : String(v).trim();
    if (name && name !== 'No Style' && !seen.has(name)) { seen.add(name); list.push(name); }
  }
  function collectFromTargets(targets, label) {
    // 1) typed/explicit name lists
    for (const t of targets) {
      if (!t || !t.obj) continue;
      for (const n of collectNames(t.obj, ['paragraphStyles','getParagraphStyles','allParagraphStyles','paragraphStyleNames','paragraphTextStyles','getParagraphTextStyles'])) addName(out.paragraph, paraSeen, n);
      for (const n of collectNames(t.obj, ['characterStyles','getCharacterStyles','allCharacterStyles','characterStyleNames','characterTextStyles','getCharacterTextStyles'])) addName(out.character, charSeen, n);
      for (const n of collectNames(t.obj, ['groupStyles','getGroupStyles','objectStyles','getObjectStyles','styleGroups','textStyleGroups'])) addName(out.group, groupSeen, n);
    }
    // 2) generic style collections (classify by type if available)
    const genericMethods = ['textStyles','getTextStyles','allTextStyles','styles','getStyles','namedStyles','allStyles','textStyleNames','styleNames'];
    for (const t of targets) {
      if (!t || !t.obj) continue;
      const objs = collectStyleObjects(t.obj, genericMethods);
      for (const o of objs) {
        const nm = styleName(o);
        if (!nm) continue;
        const k = styleKind(o);
        if (k === 'paragraph') addName(out.paragraph, paraSeen, nm);
        else if (k === 'character') addName(out.character, charSeen, nm);
        else if (k === 'group') addName(out.group, groupSeen, nm);
        else {
          // Unknown kind: keep as paragraph candidate only if no typed API gave us anything; record for debug.
          unknownStyleNames.add(nm);
        }
      }
    }
  }

  const paraSeen = new Set();
  const charSeen = new Set();
  const groupSeen = new Set();
  const unknownStyleNames = new Set();

  // Collect from multiple likely targets (doc is primary).
  const targets = [{obj: doc, label: 'doc'}];
  try { if (app) targets.push({obj: app, label:'app'}); } catch(e) {}
  try { if (doc && doc.styles) targets.push({obj: doc.styles, label:'doc.styles'}); } catch(e) {}
  try { if (doc && doc.textStyles) targets.push({obj: doc.textStyles, label:'doc.textStyles'}); } catch(e) {}
  try { if (app && app.textStyles) targets.push({obj: app.textStyles, label:'app.textStyles'}); } catch(e) {}
  try {
    const { Document } = require('/document.js');
    if (Document) targets.push({obj: Document, label:'Document'});
  } catch(e) {}

  collectFromTargets(targets, 'direct');

  // If we found unclassified style names but no typed buckets, try to infer:
  // keep them visible under Paragraph as a fallback (better than hiding), but mark debug.
  if (unknownStyleNames.size && !out.paragraph.length && !out.character.length && !out.group.length) {
    for (const nm of unknownStyleNames) addName(out.paragraph, paraSeen, nm);
    out._unknownStyleBucket = 'paragraph_fallback';
  } else if (unknownStyleNames.size) {
    out._unknownStyleNames = Array.from(unknownStyleNames).slice(0, 30);
  }

  // Scan stories for paragraph/character style names actually used in the document.
  // This also acts as the main source when the SDK does not expose a style list API.
  try {
    const Nodes = require('/nodes.js');
    const paraFound = out.paragraph.slice();
    const charFound = out.character.slice();
    const paraSeen2 = new Set(paraFound);
    const charSeen2 = new Set(charFound);

    function styleNameFromAtts(atts, kind) {
      if (!atts) return '';
      try { if (atts.styleName !== undefined && atts.styleName !== null) return atts.styleName; } catch (e) {}
      try {
        if (kind === 'paragraph') {
          const { ParagraphAttStringType } = require('/paragraphatts.js');
          if (ParagraphAttStringType && ParagraphAttStringType.StyleName !== undefined && typeof atts.getStringValue === 'function') {
            return atts.getStringValue(ParagraphAttStringType.StyleName);
          }
        } else {
          const { GlyphAttStringType } = require('/glyphatts.js');
          if (GlyphAttStringType && GlyphAttStringType.StyleName !== undefined && typeof atts.getStringValue === 'function') {
            return atts.getStringValue(GlyphAttStringType.StyleName);
          }
        }
      } catch (e) {}
      return '';
    }
    function scanStory(story) {
      if (!story || story.length <= 0) return;
      out._storiesScanned = (out._storiesScanned || 0) + 1;
      // Paragraph styles (runs + ranges, to catch all)
      try {
        if (typeof story.getParagraphAttRunsFrom === 'function') {
          for (const run of story.getParagraphAttRunsFrom(0)) {
            try {
              const atts = run.paragraphAtts || (typeof run.begin === 'number' ? story.getParagraphAtts(run.begin) : null);
              addName(paraFound, paraSeen2, styleNameFromAtts(atts, 'paragraph'));
            } catch (e) {}
          }
        }
      } catch (e) {}
      try {
        if (story.paragraphRanges) {
          for (const r of story.paragraphRanges) {
            try { addName(paraFound, paraSeen2, styleNameFromAtts(story.getParagraphAtts(r.begin), 'paragraph')); } catch (e) {}
          }
        }
      } catch (e) {}
      try {
        let pos = 0;
        let guard = 0;
        while (pos < story.length && guard++ < 20000) {
          let para = null;
          try { para = story.getParagraphRange(pos); } catch (e) { break; }
          if (!para || para.end === undefined || para.end === null) break;
          const begin = (para.begin === undefined || para.begin === null) ? pos : para.begin;
          try { addName(paraFound, paraSeen2, styleNameFromAtts(story.getParagraphAtts(begin), 'paragraph')); } catch (e) {}
          const next = (typeof para.end === 'number' && para.end >= pos) ? (para.end + 1) : (pos + 1);
          pos = next;
          if (next <= begin) break;
        }
      } catch (e) {}
      // Character styles
      try {
        if (story.glyphAttRunsFrom) {
          for (const run of story.glyphAttRunsFrom(0)) {
            try {
              const atts = run.glyphAtts || (typeof run.begin === 'number' ? story.getGlyphAtts(run.begin) : null);
              addName(charFound, charSeen2, styleNameFromAtts(atts, 'character'));
            } catch (e) {}
          }
        }
      } catch (e) {}
      try {
        let pos = 0;
        let guard = 0;
        while (pos < story.length && guard++ < 50000) {
          try { addName(charFound, charSeen2, styleNameFromAtts(story.getGlyphAtts(pos), 'character')); } catch (e) {}
          let next = pos + 1;
          try { if (typeof story.getGlyphAttsRunEnd === 'function') { const epos = story.getGlyphAttsRunEnd(pos, story.length); if (typeof epos === 'number' && epos > pos) next = epos; } } catch (e) {}
          pos = next;
        }
      } catch (e) {}
    }
    const seenNodes = new Set();
    function scanNode(node) {
      if (!node) return;
      try {
        const h = node.handle || (node.node && node.node.handle);
        if (h !== undefined && h !== null) {
          const key = String(h);
          if (seenNodes.has(key)) return;
          seenNodes.add(key);
        }
      } catch (e) {}
      try {
        if (node.storyInterface && node.storyInterface.story) scanStory(node.storyInterface.story);
      } catch (e) {}
      try { if (node.story && node.story.length) scanStory(node.story); } catch (e) {}
      try {
        const children = node.children;
        if (children) {
          for (const ch of children) scanNode(ch);
        }
      } catch (e) {}
    }

    // Walk spreads/pages and all nodes.
    try {
      const spreads = Nodes.getNodeChildren(doc.rootNode.handle, Nodes.NodeChildType.Main, false) || [];
      for (const s of spreads) {
        try { scanNode(Nodes.createTypedNode(s.handle)); } catch (e) {}
        try {
          const children = Nodes.getNodeChildrenRecursive(s.handle, Nodes.NodeChildType.Main, false) || [];
          for (const child of children) {
            try { scanNode(Nodes.createTypedNode(child.handle)); } catch (e) {}
          }
        } catch (e) {}
      }
    } catch (e) { out.scanError = String(e); }
    // Also try layers/pages collections if available.
    try { if (doc.layers && doc.layers.all) { for (const n of doc.layers.all) scanNode(n); } } catch (e) {}
    try { if (doc.layers) { for (const n of doc.layers) scanNode(n); } } catch (e) {}
    try { if (doc.pages) { for (const p of doc.pages) scanNode(p); } } catch (e) {}
    try { if (doc.masterPages) { for (const p of doc.masterPages) scanNode(p); } } catch (e) {}

    out.paragraph = paraFound;
    out.character = charFound;
  } catch (e) { out.paragraphScanError = String(e); }

  console.log("__AFFINITY_STYLES__" + JSON.stringify(out));
} catch (e) {
  console.log("__AFFINITY_STYLES__" + JSON.stringify({error: String(e && e.message ? e.message : e)}));
}
"""

    def _parse_styles_payload(self, joined: str) -> dict:
        marker = "__AFFINITY_STYLES__"
        if marker not in joined:
            raise RuntimeError(joined or "No styles payload returned by Affinity.")
        payload = joined.split(marker, 1)[1].strip()
        line = payload.splitlines()[0].strip()
        data = json.loads(line)
        if not isinstance(data, dict):
            raise RuntimeError("Unexpected styles payload.")
        if data.get("error"):
            raise RuntimeError(str(data["error"]))
        def clean(v):
            out = []
            for x in (v or []):
                s = str(x).strip()
                if s and s not in out:
                    out.append(s)
            return out
        return {
            "paragraph": clean(data.get("paragraph")),
            "character": clean(data.get("character")),
            "group": clean(data.get("group")),
            "fetched_at": time.strftime("%H:%M:%S"),
        }

    def fetch_affinity_styles_async(self, force: bool = False) -> None:
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root)
            return
        if self.styles_loading:
            return
        self.styles_loading = True
        self.info_var.set("Loading styles from Affinity...")

        def work():
            res = self._execute_source(self.client, self._styles_script())
            is_error, msg, joined = self._mcp_result_error(res)
            if is_error:
                raise RuntimeError(msg + ("\n" + joined if joined and joined != msg else ""))
            return self._parse_styles_payload(joined)

        def done(result, err):
            self.styles_loading = False
            if err:
                self.info_var.set(f"Styles error: {err}")
                messagebox.showerror("Affinity styles", f"Could not read styles from Affinity:\n{err}", parent=self.root)
                if self.selected_category == STYLES_TAB_ID:
                    self._render_buttons()
                return
            self.affinity_styles = result
            total = len(result.get("paragraph", [])) + len(result.get("character", [])) + len(result.get("group", []))
            self.info_var.set(f"Loaded {total} style(s) from Affinity.")
            if self.selected_category == STYLES_TAB_ID:
                self._render_buttons()

        self.run_bg(work, done)

    def _apply_style_script(self, kind: str, style_name: str) -> str:
        name = json.dumps(style_name)
        if kind in ("paragraph", "character"):
            is_para = kind == "paragraph"
            return r"""
const { DocumentCommand } = require('/commands.js');
const { Selection, TextSelection } = require('/selections.js');
const { StoryDelta } = require('/storydelta.js');
const { ParagraphAttStringType, GlyphAttStringType } = require('affinity:story');
const name = """ + name + r""";
const isParagraph = """ + ("true" if is_para else "false") + r""";
const app = require('/application.js');
let doc = null;
try {
  const { Document } = require('/document.js');
  if (Document) {
    try { if (!doc) doc = Document.current; } catch (e) {}
    try { if (!doc && typeof Document.getActiveDocument === 'function') doc = Document.getActiveDocument(); } catch (e) {}
    try { if (!doc && typeof Document.activeDocument === 'function') doc = Document.activeDocument(); } catch (e) {}
    try { if (!doc && Document.activeDocument) doc = Document.activeDocument; } catch (e) {}
    try { if (!doc && Document.all && Document.all.length) doc = Document.all[0]; } catch (e) {}
  }
} catch (e) {}
try { if (!doc && app && app.documents && app.documents.current) doc = app.documents.current; } catch (e) {}
try { if (!doc && app && typeof app.activeDocument === 'function') doc = app.activeDocument(); } catch (e) {}
try { if (!doc && app && app.activeDocument) doc = app.activeDocument; } catch (e) {}
try { if (!doc && app && app.documents && app.documents.length) doc = app.documents[0]; } catch (e) {}
if (!doc) throw new Error('No active Affinity document. Open a document in Affinity and try again.');

function nodeId(n) {
  try { if (n && n.handle !== undefined && n.handle !== null) return String(n.handle); } catch (e) {}
  try { if (n && n.id !== undefined && n.id !== null) return String(n.id); } catch (e) {}
  return null;
}

const selectedNodes = (doc.selection && doc.selection.nodes) ? Array.from(doc.selection.nodes) : [];
const textNodes = selectedNodes.filter(n => n && n.storyInterface && n.storyInterface.story);
if (!textNodes.length) throw new Error('Select a text frame (or text) first.');

const selectionItems = (doc.selection && doc.selection.items) ? Array.from(doc.selection.items) : [];

for (const node of textNodes) {
  const story = node.storyInterface.story;
  const length = (story && typeof story.length === 'number') ? story.length : 0;
  if (length <= 0) continue;

  // Prefer the user's current text selection for this node; fall back to full story.
  let ranges = [];
  try {
    const nid = nodeId(node);
    for (const item of selectionItems) {
      let itemNode = null;
      try { itemNode = item.node; } catch (e) {}
      const iid = nodeId(itemNode);
      if (nid && iid && nid !== iid) continue;
      const subs = (item && item.subSelections) ? item.subSelections : [];
      for (const sub of subs) {
        try {
          // TextSelection-like: has ranges / begin/end
          if (sub && sub.ranges) {
            for (const r of sub.ranges) {
              const b = (r && typeof r.begin === 'number') ? r.begin : 0;
              const e = (r && typeof r.end === 'number') ? r.end : b;
              if (e > b) ranges.push({begin: b, end: e});
            }
          } else if (sub && typeof sub.begin === 'number' && typeof sub.end === 'number' && sub.end > sub.begin) {
            ranges.push({begin: sub.begin, end: sub.end});
          }
        } catch (e) {}
      }
    }
  } catch (e) {}

  if (!ranges.length) ranges = [{begin: 0, end: length}];

  const sel = Selection.create(doc);
  try { sel.addNode(node); } catch (e) { try { sel.addNodes([node]); } catch (e2) {} }
  let added = false;
  try {
    sel.addSubSelection(node, TextSelection.create(ranges));
    added = true;
  } catch (e) {}
  if (!added) {
    try { sel.addSubSelectionForNode(node, TextSelection.create(ranges)); added = true; } catch (e) {}
  }
  if (!added) {
    // Last resort: whole story
    const sel2 = Selection.create(doc);
    try { sel2.addNode(node); } catch (e) { try { sel2.addNodes([node]); } catch (e2) {} }
    try { sel2.addSubSelection(node, TextSelection.create([{begin:0, end:length}])); } catch (e) { try { sel2.addSubSelectionForNode(node, TextSelection.create([{begin:0, end:length}])); } catch (e2) {} }
    const delta2 = isParagraph
      ? StoryDelta.createParagraphString(ParagraphAttStringType.StyleName, name)
      : StoryDelta.createGlyphString(GlyphAttStringType.StyleName, name);
    doc.executeCommand(DocumentCommand.createFormatText(sel2, delta2));
    continue;
  }

  const delta = isParagraph
    ? StoryDelta.createParagraphString(ParagraphAttStringType.StyleName, name)
    : StoryDelta.createGlyphString(GlyphAttStringType.StyleName, name);
  doc.executeCommand(DocumentCommand.createFormatText(sel, delta));
}
console.log((isParagraph ? 'Applied paragraph style: ' : 'Applied character style: ') + name);
"""
        return r"""
const { Document } = require('/document.js');
const name = """ + name + r""";
const app = require('/application.js');
let doc = null;
  try {
    const { Document } = require('/document.js');
    if (Document) {
      try { if (!doc) doc = Document.current; } catch (e) {}
      try { if (!doc && typeof Document.getActiveDocument === 'function') doc = Document.getActiveDocument(); } catch (e) {}
      try { if (!doc && typeof Document.activeDocument === 'function') doc = Document.activeDocument(); } catch (e) {}
      try { if (!doc && Document.activeDocument) doc = Document.activeDocument; } catch (e) {}
      try { if (!doc && Document.all && Document.all.length) doc = Document.all[0]; } catch (e) {}
    }
  } catch (e) {}
  try { if (!doc && app && app.documents && app.documents.current) doc = app.documents.current; } catch (e) {}
  try { if (!doc && app && typeof app.activeDocument === 'function') doc = app.activeDocument(); } catch (e) {}
  try { if (!doc && app && app.activeDocument) doc = app.activeDocument; } catch (e) {}
  try { if (!doc && app && app.documents && app.documents.length) doc = app.documents[0]; } catch (e) {}
  if (!doc) throw new Error('No active Affinity document. Open a document in Affinity and try again.');
const nodes = doc.selection && doc.selection.nodes ? doc.selection.nodes : [];
if (!nodes.length) throw new Error('Select an object first.');
let applied = 0;
for (const node of nodes) {
  try {
    if (typeof node.setStyle === 'function') { node.setStyle(name); applied++; continue; }
  } catch (e) {}
  try {
    if (typeof node.applyStyle === 'function') { node.applyStyle(name); applied++; continue; }
  } catch (e) {}
}
if (!applied) throw new Error('Selected object does not expose a style-apply method in this Affinity build.');
console.log('Applied style: ' + name);
"""

    # ---------------- Formatting / transform panels ----------------
    def _render_panel_shell(self, title: str, subtitle: str):
        c = self.colors
        section = tk.Frame(self.tiles_frame, bg=c["surface"])
        section.grid(row=0, column=0, sticky="nsew")
        section.grid_columnconfigure(0, weight=1)
        self.tiles_frame.grid_columnconfigure(0, weight=1)

        header = tk.Frame(section, bg=c["panel"], padx=6, pady=4,
                          highlightbackground=c["border"], highlightthickness=1)
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(header, text=title, bg=c["panel"], fg=c["fg"],
                 font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        tk.Label(header, text=subtitle, bg=c["panel"], fg=c["muted"],
                 font=("Segoe UI", 7)).pack(side=tk.RIGHT)

        body = tk.Frame(section, bg=c["surface"])
        body.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        body.grid_columnconfigure(0, weight=1)
        return c, body

    def _canvas_bg(self, canvas):
        try:
            return canvas.cget('bg')
        except Exception:
            return '#2f3140'

    def _draw_ui_icon(self, canvas: tk.Canvas, kind: str, fg: str, muted: str) -> None:
        # Small vector icons inspired by common Affinity/desktop typography & transform controls.
        k = kind
        # Small vector icons inspired by common Affinity/desktop typography & transform controls.
        k = kind
        def line(*a, **kw):
            kw.setdefault('fill', fg)
            canvas.create_line(*a, **kw)
        def poly(*a, **kw):
            kw.setdefault('fill', fg)
            kw.setdefault('outline', fg)
            canvas.create_polygon(*a, **kw)
        def txt(x,y,t,**kw):
            kw.setdefault('fill', fg)
            canvas.create_text(x,y,text=t,**kw)

        if k == "size":
            txt(8,13,"A",font=("Segoe UI",10,"bold")); line(18,5,18,19); poly(18,3,15,6,21,6); poly(18,21,15,18,21,18)
        elif k == "tracking":
            txt(6,8,"V",font=("Segoe UI",7,"bold")); txt(14,8,"A",font=("Segoe UI",7,"bold")); line(4,18,20,18); poly(3,18,6,15,6,21); poly(21,18,18,15,18,21)
        elif k == "baseline":
            txt(7,9,"A",font=("Segoe UI",9,"bold")); line(2,15,12,15,fill=muted); line(18,5,18,19); poly(18,3,15,6,21,6); poly(18,21,15,18,21,18)
        elif k == "shear":
            poly(6,6,18,6,17,8,13,8,10,18,7,18,10,8,5,8)
        elif k == "hscale":
            txt(12,8,"T",font=("Segoe UI",9,"bold")); line(4,18,20,18); poly(3,18,6,15,6,21); poly(21,18,18,15,18,21)
        elif k == "vscale":
            txt(7,12,"T",font=("Segoe UI",9,"bold")); line(18,4,18,20); poly(18,2,15,5,21,5); poly(18,22,15,19,21,19)
        elif k == "leading":
            line(4,6,20,6); line(4,12,14,12); line(4,18,20,18); line(17,9,17,21); poly(17,8,14,11,20,11); poly(17,22,14,19,20,19)
        elif k in ("indent_left","indent_first","indent_right"):
            for y in (6,12,18): line(4,y,20,y)
            if k == "indent_left":
                line(8,6,8,18,fill=muted); poly(11,12,8,9,8,15)
            elif k == "indent_first":
                line(8,6,14,6); line(4,12,20,12); line(4,18,20,18); poly(10,6,7,3,7,9)
            else:
                line(16,6,16,18,fill=muted); poly(13,12,16,9,16,15)
        elif k in ("space_before","space_after"):
            line(4,10,20,10); line(4,14,20,14); line(4,18,20,18)
            if k == "space_before":
                poly(12,2,9,5,15,5); line(12,5,12,9)
            else:
                poly(12,22,9,19,15,19); line(12,15,12,19)
        elif k == "align_left":
            for y,w in ((6,14),(10,10),(14,14),(18,8)): line(4,y,4+w,y)
        elif k == "align_center":
            for y,w in ((6,14),(10,10),(14,14),(18,8)): line(12-w/2,y,12+w/2,y)
        elif k == "align_right":
            for y,w in ((6,14),(10,10),(14,14),(18,8)): line(20-w,y,20,y)
        elif k == "align_justify":
            for y in (6,10,14,18): line(4,y,20,y)
        elif k.startswith("align_obj_"):
            # object align icons
            canvas.create_rectangle(4,4,20,20,outline=muted)
            r = (8,9,16,15)
            if k == "align_obj_left": r=(5,9,11,15)
            if k == "align_obj_hc": r=(9,9,15,15)
            if k == "align_obj_right": r=(13,9,19,15)
            if k == "align_obj_top": r=(9,5,15,11)
            if k == "align_obj_vc": r=(9,9,15,15)
            if k == "align_obj_bottom": r=(9,13,15,19)
            canvas.create_rectangle(*r, outline=fg, fill="")
            if k == "align_obj_hc": line(12,5,12,19,fill=muted)
            if k == "align_obj_vc": line(5,12,19,12,fill=muted)
        elif k.startswith("dist_"):
            canvas.create_rectangle(4,5,8,19,outline=fg); canvas.create_rectangle(10,5,14,19,outline=fg); canvas.create_rectangle(16,5,20,19,outline=fg)
            if k == "dist_h": line(8,12,10,12); line(14,12,16,12)
            else:
                canvas.delete("all"); canvas.create_rectangle(5,4,19,8,outline=fg); canvas.create_rectangle(5,10,19,14,outline=fg); canvas.create_rectangle(5,16,19,20,outline=fg)
        elif k == "rotate_cw":
            canvas.create_arc(5,5,19,19,start=40,extent=250,style="arc",outline=fg); poly(17,6,20,9,16,10)
        elif k == "rotate_ccw":
            canvas.create_arc(5,5,19,19,start=250,extent=250,style="arc",outline=fg); poly(7,6,4,9,8,10)
        elif k == "flip_h":
            canvas.create_rectangle(5,7,10,17,outline=fg); canvas.create_rectangle(14,7,19,17,outline=fg); line(12,5,12,19,fill=muted)
        elif k == "flip_v":
            canvas.create_rectangle(7,5,17,10,outline=fg); canvas.create_rectangle(7,14,17,19,outline=fg); line(5,12,19,12,fill=muted)
        elif k == "arrange_front":
            canvas.create_rectangle(10,4,20,14,outline=muted); canvas.create_rectangle(4,10,14,20,outline=fg,fill=self._canvas_bg(canvas))
        elif k == "arrange_back":
            canvas.create_rectangle(4,10,14,20,outline=muted); canvas.create_rectangle(10,4,20,14,outline=fg,fill=self._canvas_bg(canvas))
        elif k == "arrange_forward":
            canvas.create_rectangle(10,4,20,14,outline=muted); canvas.create_rectangle(4,10,14,20,outline=fg,fill=self._canvas_bg(canvas)); line(7,7,7,3); poly(7,2,5,5,9,5)
        elif k == "arrange_backward":
            canvas.create_rectangle(4,10,14,20,outline=muted); canvas.create_rectangle(10,4,20,14,outline=fg,fill=self._canvas_bg(canvas)); line(17,17,17,21); poly(17,22,15,19,19,19)
        else:
            txt(12,12,"?",font=("Segoe UI",9,"bold"))

    def _icon_widget(self, parent, kind: str, c: dict, size=30):
        holder = tk.Frame(parent, bg=c["panel2"], width=size, height=size,
                          highlightbackground=c["border"], highlightthickness=1)
        holder.grid_propagate(False)
        cv = tk.Canvas(holder, width=size-4, height=size-4, bg=c["panel2"], highlightthickness=0, bd=0)
        cv.place(relx=0.5, rely=0.5, anchor="center")
        try:
            self._draw_ui_icon(cv, kind, c["fg"], c["muted"])
        except Exception:
            cv.create_text((size-4)//2,(size-4)//2,text="?",fill=c["fg"])
        return holder

    def _action_button(self, parent, label: str, action: str, icon_kind: str, c: dict, width=36):
        b = make_button(parent, command=lambda a=action, l=label: self.run_text_action_async(a, l),
                      bg=c["panel2"], fg=c["fg"], activebackground=c["accent2"], activeforeground="white",
                      relief="flat", bd=0, padx=2, pady=2, cursor="hand2", width=1)
        # use icon canvas inside button
        cv = tk.Canvas(b, width=24, height=24, bg=c["panel2"], highlightthickness=0, bd=0)
        cv.pack()
        try:
            self._draw_ui_icon(cv, icon_kind, c["fg"], c["muted"])
        except Exception:
            cv.create_text(12,12,text=label[:2],fill=c["fg"],font=("Segoe UI",8,"bold"))
        def _sync(_e=None, bg=None):
            bg = bg or c["panel2"]
            try: cv.configure(bg=bg)
            except Exception: pass
        def _click(_e=None):
            try:
                b.invoke()
            except Exception:
                pass
            return "break"
        b.bind("<Enter>", lambda e: _sync(bg=c["accent2"]))
        b.bind("<Leave>", lambda e: _sync(bg=c["panel2"]))
        cv.bind("<Button-1>", _click)
        cv.bind("<Enter>", lambda e: _sync(bg=c["accent2"]))
        cv.bind("<Leave>", lambda e: _sync(bg=c["panel2"]))
        ToolTip(b, label, c)
        ToolTip(cv, label, c)
        return b

    def _add_icon_grid(self, body, row, items, c, cols=6):
        grid = tk.Frame(body, bg=c["surface"])
        grid.grid(row=row, column=0, sticky="ew")
        for i in range(cols):
            grid.grid_columnconfigure(i, weight=1)
        for idx, (label, action, icon_kind) in enumerate(items):
            b = self._action_button(grid, label, action, icon_kind, c)
            b.grid(row=idx // cols, column=idx % cols, sticky="ew", padx=2, pady=2)
        return row + 1

    def _add_value_row(self, body, row, label, icon_kind, action_prefix, from_, to, step, default, fmt, c,
                        shift_step=None, show_icon=True):
        wrap = tk.Frame(body, bg=c["surface"])
        wrap.grid(row=row, column=0, sticky="ew", padx=2, pady=4)
        wrap.grid_columnconfigure(1, weight=1)

        if show_icon:
            icon_holder = tk.Frame(wrap, bg=c["panel2"], width=36, height=36,
                                   highlightbackground=c["border"], highlightthickness=1)
            icon_holder.grid(row=0, column=0, rowspan=2, padx=(0, 8), pady=0, sticky="sw")
            icon_holder.grid_propagate(False)
            ic = tk.Canvas(icon_holder, width=24, height=24, bg=c["panel2"], highlightthickness=0, bd=0)
            ic.place(relx=0.5, rely=0.5, anchor="center")
            if icon_kind:
                self._draw_ui_icon(ic, icon_kind, c["fg"], c["muted"])
            ToolTip(icon_holder, label, c)
            ToolTip(ic, label, c)

        right = tk.Frame(wrap, bg=c["surface"])
        right.grid(row=0, column=1 if show_icon else 0, rowspan=2, sticky="ew", columnspan=1)
        right.grid_columnconfigure(0, weight=1)

        tk.Label(right, text=label, bg=c["surface"], fg=c["fg"], font=("Segoe UI", 8), anchor="w").grid(
            row=0, column=0, sticky="w", pady=(0, 2)
        )
        var = tk.StringVar(value=fmt.format(default))

        controls = tk.Frame(right, bg=c["surface"])
        controls.grid(row=1, column=0, sticky="ew")
        controls.grid_columnconfigure(0, weight=1)

        def current_val():
            try:
                return float(var.get().replace(',', '.'))
            except Exception:
                return float(default)

        def apply_value(_e=None, src=None):
            val = max(from_, min(to, current_val()))
            var.set(fmt.format(val))
            if src != 'scale':
                try:
                    scale.set(val)
                except Exception:
                    pass
            # move focus away from entry so Return/typing doesn't keep "activating" this control
            try:
                if src != 'entry' and self.root.focus_get() == entry:
                    self.root.focus_set()
            except Exception:
                pass
            self.run_text_action_async(action_prefix + "_set", f"{label} = {fmt.format(val)}", value=val)

        style_name = f"Val.{action_prefix.replace(':','_').replace('.','_')}.Horizontal.TScale"
        try:
            st = ttk.Style(self.root)
            st.configure(style_name, troughcolor=c["panel2"], background=c["accent"],
                         bordercolor=c["surface"], lightcolor=c["accent2"], darkcolor=c["accent2"])
        except Exception:
            style_name = "Horizontal.TScale"

        scale = ttk.Scale(controls, from_=from_, to=to, orient=tk.HORIZONTAL, style=style_name,
                          command=lambda v: (var.set(fmt.format(float(v)))))
        scale.set(default)
        scale.grid(row=0, column=0, sticky="ews", padx=(0, 6))
        scale.bind("<ButtonRelease-1>", lambda e: apply_value(src='scale'))

        entry = tk.Entry(controls, textvariable=var, width=6, bg=c["panel2"], fg=c["fg"],
                         insertbackground=c["fg"], relief="flat", highlightthickness=1,
                         highlightbackground=c["border"], justify="center")
        entry.grid(row=0, column=1, padx=(0, 4), sticky="s")
        def _commit_entry(_e=None):
            # commit typed value without triggering MCP unless user pressed Return
            val = max(from_, min(to, current_val()))
            var.set(fmt.format(val))
            try: scale.set(val)
            except Exception: pass
        entry.bind("<Return>", lambda e: (apply_value(e, src='entry'), self.root.focus_set(), 'break')[-1])
        entry.bind("<FocusOut>", lambda e: _commit_entry(e))

        btns = tk.Frame(controls, bg=c["surface"])
        btns.grid(row=0, column=2, sticky="s")

        def resolve_step(event=None):
            shift = False
            try:
                shift = bool(event and (int(getattr(event, 'state', 0)) & 0x0001))
            except Exception:
                shift = False
            if shift and shift_step is not None:
                return float(shift_step)
            return float(step)

        def nudge(direction, event=None):
            s = resolve_step(event)
            val = max(from_, min(to, current_val() + (direction * s)))
            var.set(fmt.format(val))
            try:
                scale.set(val)
            except Exception:
                pass
            apply_value()

        def bind_hold(btn, direction):
            state = {"job": None, "holding": False, "step": float(step)}

            def start(ev):
                state["holding"] = True
                state["step"] = resolve_step(ev)
                # apply one step immediately
                val = max(from_, min(to, current_val() + (direction * state["step"])))
                var.set(fmt.format(val))
                try:
                    scale.set(val)
                except Exception:
                    pass
                apply_value()

                def repeat():
                    if not state["holding"]:
                        return
                    val2 = max(from_, min(to, current_val() + (direction * state["step"])))
                    var.set(fmt.format(val2))
                    try:
                        scale.set(val2)
                    except Exception:
                        pass
                    apply_value()
                    state["job"] = btn.after(180, repeat)

                state["job"] = btn.after(350, repeat)
                return "break"

            def stop(_ev=None):
                state["holding"] = False
                job = state.get("job")
                if job:
                    try:
                        btn.after_cancel(job)
                    except Exception:
                        pass
                    state["job"] = None
                return "break"

            btn.bind("<ButtonPress-1>", start)
            btn.bind("<ButtonRelease-1>", stop)
            btn.bind("<Leave>", stop)
            btn.bind("<ButtonRelease-3>", stop)

        minus = make_button(btns, text="-", width=2, bg=c["panel2"], fg=c["fg"], relief="flat", bd=0,
                          activebackground=c["accent2"], activeforeground="white", cursor="hand2",
                          font=("Segoe UI", 10, "bold"))
        minus.pack(side=tk.LEFT, padx=1, anchor="s")
        plus = make_button(btns, text="+", width=2, bg=c["panel2"], fg=c["fg"], relief="flat", bd=0,
                         activebackground=c["accent2"], activeforeground="white", cursor="hand2",
                         font=("Segoe UI", 10, "bold"))
        plus.pack(side=tk.LEFT, padx=1, anchor="s")
        bind_hold(minus, -1)
        bind_hold(plus, +1)
        tip = f"{label} (hold +/- to repeat"
        if shift_step is not None:
            tip += f", Shift={shift_step:g}"
        tip += ")"
        ToolTip(minus, tip, c)
        ToolTip(plus, tip, c)
        return row + 1

    def _render_character_panel(self) -> None:
        c, body = self._render_panel_shell("Character", "select text/frame in Affinity")
        def section_label(row, text):
            tk.Label(body, text=text, bg=c["surface"], fg=c["fg"], font=("Segoe UI", 8, "bold"), anchor="w").grid(row=row, column=0, sticky="ew", padx=2, pady=(6,2))
            return row + 1
        row = 0
        row = section_label(row, "Character")
        # Keep simple glyphs for B/I/U/S; they are clear and universal
        grid = tk.Frame(body, bg=c["surface"])
        grid.grid(row=row, column=0, sticky="ew")
        for i in range(5): grid.grid_columnconfigure(i, weight=1)
        simple = [
            ("Bold","char:bold_toggle","B",("Segoe UI",10,"bold")),
            ("Italic","char:italic_toggle","I",("Segoe UI",10,"italic")),
            ("Underline","char:underline_toggle","U",("Segoe UI",10,"underline")),
            ("Strike","char:strike_toggle","S",("Segoe UI",10,"overstrike")),
            ("All Caps","char:caps_all","TT",("Segoe UI",9,"bold")),
            ("Small Caps","char:caps_small","Tt",("Segoe UI",9,"bold")),
            ("No Caps","char:caps_none","tx",("Segoe UI",9)),
            ("Superscript","char:superscript","x?",("Segoe UI",9)),
            ("Subscript","char:subscript","x?",("Segoe UI",9)),
            ("Normal Pos.","char:normalpos","x",("Segoe UI",9)),
        ]
        for idx,(label,action,txt,font) in enumerate(simple):
            b = make_button(grid, text=txt, command=lambda a=action,l=label:self.run_text_action_async(a,l),
                          bg=c["panel2"], fg=c["fg"], activebackground=c["accent2"], activeforeground="white",
                          relief="flat", bd=0, padx=2, pady=4, cursor="hand2", font=font)
            b.grid(row=idx//5, column=idx%5, sticky="ew", padx=2, pady=2)
            ToolTip(b, label, c)
        row += 1

        row = self._add_value_row(body, row, "Size (pt)", "size", "char:size", 1, 400, 1, 12, "{:.1f}", c, shift_step=0.1)
        row = self._add_value_row(body, row, "Tracking", "tracking", "char:tracking", -200, 500, 0.01, 0, "{:.2f}", c, shift_step=0.001)
        row = self._add_value_row(body, row, "Baseline", "baseline", "char:baseline", -100, 100, 1, 0, "{:.1f}", c, shift_step=0.1)
        row = self._add_value_row(body, row, "Shear", "shear", "char:shear", -45, 45, 0.01, 0, "{:.2f}", c, shift_step=0.001)
        row = self._add_value_row(body, row, "H Scale %", "hscale", "char:hscale", 10, 400, 1, 100, "{:.0f}", c, shift_step=0.1)
        row = self._add_value_row(body, row, "V Scale %", "vscale", "char:vscale", 10, 400, 1, 100, "{:.0f}", c, shift_step=0.1)

        tk.Label(body, text="Uses selected text range when available; otherwise whole text frame.",
                 bg=c["surface"], fg=c["muted"], font=("Segoe UI", 7), justify=tk.LEFT,
                 wraplength=170, anchor="w").grid(row=row, column=0, sticky="w", padx=4, pady=(8, 4))

    def _render_paragraph_panel(self) -> None:
        c, body = self._render_panel_shell("Paragraph", "select text/frame in Affinity")
        def section_label(row, text):
            tk.Label(body, text=text, bg=c["surface"], fg=c["fg"], font=("Segoe UI", 8, "bold"), anchor="w").grid(row=row, column=0, sticky="ew", padx=2, pady=(6,2))
            return row + 1
        row = 0
        row = section_label(row, "Alignment")
        row = self._add_icon_grid(body, row, [
            ("Align Left","para:align_left","align_left"),
            ("Align Center","para:align_center","align_center"),
            ("Align Right","para:align_right","align_right"),
            ("Justify","para:align_justify","align_justify"),
            ("Justify Left","para:align_justify_left","align_left"),
            ("Justify Center","para:align_justify_center","align_center"),
            ("Justify Right","para:align_justify_right","align_right"),
            ("Justify All","para:align_justify_all","align_justify"),
        ], c, cols=4)

        row = section_label(row, "Spacing / Indents")
        row = self._add_value_row(body, row, "Leading", "leading", "para:leading", 1, 400, 1, 12, "{:.0f}", c)
        row = self._add_value_row(body, row, "Left Indent", "indent_left", "para:leftindent", -200, 500, 1, 0, "{:.0f}", c)
        row = self._add_value_row(body, row, "First Indent", "indent_first", "para:firstindent", -200, 500, 1, 0, "{:.0f}", c)
        row = self._add_value_row(body, row, "Right Indent", "indent_right", "para:rightindent", -200, 500, 1, 0, "{:.0f}", c)
        row = self._add_value_row(body, row, "Space Before", "space_before", "para:spacebefore", 0, 500, 1, 0, "{:.0f}", c)
        row = self._add_value_row(body, row, "Space After", "space_after", "para:spaceafter", 0, 500, 1, 0, "{:.0f}", c)

        tk.Label(body, text="Uses selected text range when available; otherwise whole text frame.",
                 bg=c["surface"], fg=c["muted"], font=("Segoe UI", 7), justify=tk.LEFT,
                 wraplength=170, anchor="w").grid(row=row, column=0, sticky="w", padx=4, pady=(8, 4))

    def _render_transform_panel(self) -> None:
        c, body = self._render_panel_shell("Transform", "select object in Affinity")
        def section_label(row, text):
            tk.Label(body, text=text, bg=c["surface"], fg=c["fg"], font=("Segoe UI", 8, "bold"), anchor="w").grid(row=row, column=0, sticky="ew", padx=2, pady=(6,2))
            return row + 1
        row = 0
        row = section_label(row, "Align")
        anchor_wrap = tk.Frame(body, bg=c["surface"])
        anchor_wrap.grid(row=row, column=0, sticky="ew", padx=2, pady=(0,4))
        tk.Label(anchor_wrap, text="Align to:", bg=c["surface"], fg=c["muted"], font=("Segoe UI", 8)).pack(side=tk.LEFT)
        self._align_anchor_var = tk.StringVar(value=getattr(self, "_align_anchor_value", "Selection Bounds"))
        anchor_cb = ttk.Combobox(anchor_wrap, textvariable=self._align_anchor_var,
                                 values=["Selection Bounds", "Spread", "Margin", "First Selected", "Last Selected"],
                                 state="readonly", width=16)
        anchor_cb.pack(side=tk.LEFT, padx=(6,0), fill=tk.X, expand=True)
        def _on_anchor(_e=None):
            self._align_anchor_value = self._align_anchor_var.get()
        anchor_cb.bind("<<ComboboxSelected>>", _on_anchor)
        row += 1

        row = self._add_icon_grid(body, row, [
            ("Align Left","obj:align_left","align_obj_left"),
            ("Align Horizontal Center","obj:align_hcenter","align_obj_hc"),
            ("Align Right","obj:align_right","align_obj_right"),
            ("Align Top","obj:align_top","align_obj_top"),
            ("Align Vertical Center","obj:align_vcenter","align_obj_vc"),
            ("Align Bottom","obj:align_bottom","align_obj_bottom"),
            ("Distribute Horizontally","obj:distribute_h","dist_h"),
            ("Distribute Vertically","obj:distribute_v","dist_v"),
        ], c, cols=4)

        row = section_label(row, "Flip")
        row = self._add_icon_grid(body, row, [
            ("Flip Horizontal","obj:flip_h","flip_h"),
            ("Flip Vertical","obj:flip_v","flip_v"),
        ], c, cols=4)

        row = section_label(row, "Arrange")
        row = self._add_icon_grid(body, row, [
            ("Bring to Front","obj:front","arrange_front"),
            ("Forward One","obj:forward_one","arrange_forward"),
            ("Back One","obj:back_one","arrange_backward"),
            ("Send to Back","obj:back","arrange_back"),
        ], c, cols=4)

        tk.Label(body, text="Transform actions apply to selected object(s). 'Selection Bounds' aligns within the selection bounds.",
                 bg=c["surface"], fg=c["muted"], font=("Segoe UI", 7), justify=tk.LEFT,
                 wraplength=180, anchor="w").grid(row=row, column=0, sticky="w", padx=4, pady=(8, 4))

    def _text_action_script(self, action: str, value: float | None = None, align_anchor: str = "Selection Bounds") -> str:
        action_js = json.dumps(action)
        value_js = "null" if value is None else repr(float(value))
        anchor_js = json.dumps(align_anchor)
        return r"""
const action = """ + action_js + r""";
const value = """ + value_js + r""";
const alignAnchor = """ + anchor_js + r""";
const { Document } = require('/document.js');
const { StoryDelta } = require('/storydelta.js');
const { DocumentCommand, GroupTransformAnchor, GroupTransformData, GroupTransformType } = require('/commands.js');
const { Transform } = require('/geometry.js');
const { FontWeight } = require('/fonts.js');
const { UnitType } = require('affinity:common');
const {
  ParagraphAlignXType,
  ParagraphAttDoubleType,
  GlyphAttDoubleType,
  CapsType,
  SuperSubType,
  ParagraphLeadingType
} = require('affinity:story');

const doc = Document.current;
if (!doc) throw new Error('No active Affinity document found.');
const sel = doc.selection;
if (!sel) throw new Error('No active selection in Affinity.');

function num(v, d=0){ const n = Number(v); return Number.isFinite(n) ? n : d; }
function ptToDocUnits(pt) {
  try {
    const uvc = doc.unitValueConverter;
    if (uvc && typeof uvc.getConversionFactor === 'function') {
      return pt * uvc.getConversionFactor(UnitType.Point, UnitType.Pixel);
    }
  } catch(e) {}
  // fallback: assume 72dpi pixels
  return pt;
}

function applyDelta(delta) {
  // formatText applies to current text selection/range in Affinity.
  doc.formatText(delta);
  return { ok: true, action };
}

function needTextSelection() {
  // For text formatting we rely on Affinity's current selection/text caret/frame selection.
  // If there is no selection at all, give a clear message.
  const hasNodes = (sel.items && sel.items.length) || (sel.nodes && sel.nodes.length) || sel.firstNode;
  if (!hasNodes) throw new Error('Select a text frame or text in Affinity first.');
}

function charAction(a) {
  needTextSelection();
  if (a === 'bold_toggle') return applyDelta(StoryDelta.createWeight(FontWeight.Bold));
  if (a === 'italic_toggle') return applyDelta(StoryDelta.createItalic(true));
  if (a === 'underline_toggle') return applyDelta(StoryDelta.createUnderlineType(1));
  if (a === 'strike_toggle') return applyDelta(StoryDelta.createStrikeoutType(1));
  if (a === 'caps_all') return applyDelta(StoryDelta.createCapsType(CapsType.AllCaps));
  if (a === 'caps_small') return applyDelta(StoryDelta.createCapsType(CapsType.SmallCaps));
  if (a === 'caps_none') return applyDelta(StoryDelta.createCapsType(CapsType.None));
  if (a === 'superscript') return applyDelta(StoryDelta.createSuperSubType(SuperSubType.Superscript));
  if (a === 'subscript') return applyDelta(StoryDelta.createSuperSubType(SuperSubType.Subscript));
  if (a === 'normalpos') return applyDelta(StoryDelta.createSuperSubType(SuperSubType.None));
  if (a.endsWith('_set')) {
    const key = a.slice(0, -4);
    const v = num(value, 0);
    if (key === 'size') return applyDelta(StoryDelta.createGlyphDouble(GlyphAttDoubleType.Height, ptToDocUnits(v)));
    if (key === 'tracking') return applyDelta(StoryDelta.createGlyphDouble(GlyphAttDoubleType.CharacterSpacing, v)); // permille/SDK units
    if (key === 'baseline') return applyDelta(StoryDelta.createGlyphDouble(GlyphAttDoubleType.OffsetY, ptToDocUnits(v)));
    if (key === 'shear') return applyDelta(StoryDelta.createGlyphDouble(GlyphAttDoubleType.ShearX, v));
    if (key === 'hscale') return applyDelta(StoryDelta.createGlyphDouble(GlyphAttDoubleType.ScaleX, v / 100.0));
    if (key === 'vscale') return applyDelta(StoryDelta.createGlyphDouble(GlyphAttDoubleType.ScaleY, v / 100.0));
    throw new Error('Unsupported character setting: ' + key);
  }
  throw new Error('Unsupported character action: ' + action);
}

function paraAction(a) {
  needTextSelection();
  if (a.startsWith('align_')) {
    const map = {
      align_left: ParagraphAlignXType.Left,
      align_center: ParagraphAlignXType.Centre,
      align_right: ParagraphAlignXType.Right,
      align_justify: ParagraphAlignXType.JustifyLeft,
      align_justify_left: ParagraphAlignXType.JustifyLeft,
      align_justify_center: ParagraphAlignXType.JustifyCentre,
      align_justify_right: ParagraphAlignXType.JustifyRight,
      align_justify_all: ParagraphAlignXType.JustifyAll,
    };
    const t = map[a];
    if (t === undefined) throw new Error('Unsupported paragraph alignment: ' + a);
    return applyDelta(StoryDelta.createAlignX(t));
  }
  if (a.endsWith('_set')) {
    const key = a.slice(0, -4);
    const v = num(value, 0);
    if (key === 'leading') {
      // Ensure leading type is absolute, then set absolute leading (points -> doc units).
      applyDelta(StoryDelta.createLeadingType(ParagraphLeadingType.ExactlyAbsolute));
      return applyDelta(StoryDelta.createParagraphDouble(ParagraphAttDoubleType.AbsoluteLeading, ptToDocUnits(v)));
    }
    const map = {
      leftindent: ParagraphAttDoubleType.LeftIndent,
      firstindent: ParagraphAttDoubleType.FirstLineIndent,
      rightindent: ParagraphAttDoubleType.RightIndent,
      spacebefore: ParagraphAttDoubleType.SpaceBefore,
      spaceafter: ParagraphAttDoubleType.SpaceAfter,
    };
    const t = map[key];
    if (t === undefined) throw new Error('Unsupported paragraph setting: ' + key);
    return applyDelta(StoryDelta.createParagraphDouble(t, ptToDocUnits(v)));
  }
  throw new Error('Unsupported paragraph action: ' + action);
}

function ensureObjectSelection() {
  const has = (sel.items && sel.items.length) || (sel.nodes && sel.nodes.length) || sel.firstNode;
  if (!has) throw new Error('Select an object in Affinity first.');
}

function anchorFromName(name) {
  const n = String(name || 'Selection Bounds').toLowerCase();
  if (n.includes('spread')) return GroupTransformAnchor.Spread;
  if (n.includes('margin')) return GroupTransformAnchor.PageMargins; // page margins
  if (n.includes('first')) return GroupTransformAnchor.FirstSelected;
  if (n.includes('last')) return GroupTransformAnchor.LastSelected;
  if (n.includes('selection')) return GroupTransformAnchor.LogicalEdge; // selection bounds
  return GroupTransformAnchor.LogicalEdge;
}

function applyGroupAlign(typeX, typeY) {
  ensureObjectSelection();
  const anchor = anchorFromName(alignAnchor);
  const x = new GroupTransformData();
  x.type = typeX;
  x.anchor = anchor;
  const y = new GroupTransformData();
  y.type = typeY;
  y.anchor = anchor;
  doc.applyGroupTransform(x, y);
  return { ok: true, action, anchor: String(alignAnchor) };
}

function nodeCenter(node) {
  function fromBox(b) {
    if (!b) return null;
    let x=b.x, y=b.y, w=b.width, h=b.height;
    try { if (typeof x === 'function') x=b.x(); } catch(e) {}
    try { if (typeof y === 'function') y=b.y(); } catch(e) {}
    try { if (typeof w === 'function') w=b.width(); } catch(e) {}
    try { if (typeof h === 'function') h=b.height(); } catch(e) {}
    x=+x; y=+y; w=+w; h=+h;
    if ([x,y,w,h].every(Number.isFinite)) return { x: x + w/2, y: y + h/2 };
    return null;
  }
  try { if (node && typeof node.getSpreadVisibleBox === 'function') { const c = fromBox(node.getSpreadVisibleBox(true)); if (c) return c; } } catch(e) {}
  try { if (node && typeof node.getSpreadVisibleBox === 'function') { const c = fromBox(node.getSpreadVisibleBox()); if (c) return c; } } catch(e) {}
  try { if (node && typeof node.getSpreadBounds === 'function') { const c = fromBox(node.getSpreadBounds()); if (c) return c; } } catch(e) {}
  try { const c = fromBox(node.spreadVisibleBox || node.exactSpreadBaseBox || node.baseBox || node.localVisibleBox || node.bounds); if (c) return c; } catch(e) {}
  return null;
}

function _isValidTransform(t) {
  try {
    if (!t || typeof t !== 'object') return false;
    // Affinity Transform may not expose a/b/c/d/tx/ty properties; trust Transform objects.
    if (typeof t.multiply === 'function') return true;
    const a=+t.a, b=+t.b, c=+t.c, d=+t.d, tx=+t.tx, ty=+t.ty;
    return [a,b,c,d,tx,ty].every(Number.isFinite);
  } catch(e) { return false; }
}

function aroundCenterDelta(node, makeLocal) {
  // Build a DELTA transform (world-space) to pass to DocumentCommand.createTransform.
  // IMPORTANT: createTransform applies the transform as a delta (multiplies into existing transform),
  // so we must NOT bake the node's current transform into the result.
  // Mirror around visual center: M = T(center) * local * T(-center)
  const local = makeLocal(new Transform());
  const c = nodeCenter(node);
  if (!c) return local;
  const pre = new Transform();
  pre.translate(-c.x, -c.y);
  const post = new Transform();
  post.translate(c.x, c.y);
  let M = null;
  try { M = post.multiply(local.multiply(pre)); } catch(e) { M = null; }
  return (M && _isValidTransform(M)) ? M : local;
}

function transformSelection(mutator) {
  ensureObjectSelection();
  const node = sel.firstNode || (sel.nodes && sel.nodes[0]);
  if (!node) throw new Error('No selected object found.');
  const t = node.transform;
  if (!t) throw new Error('Selected object has no transform.');
  const nt = mutator(t, node);
  if (!nt) throw new Error('Could not compute transform.');
  const cmd = DocumentCommand.createTransform(sel, nt, {});
  doc.executeCommand(cmd, false);
  return { ok: true, action };
}

function objAction(a) {
  // Alignment
  if (a === 'align_left')   return applyGroupAlign(GroupTransformType.Min,  GroupTransformType.None);
  if (a === 'align_hcenter')return applyGroupAlign(GroupTransformType.Mid,  GroupTransformType.None);
  if (a === 'align_right')  return applyGroupAlign(GroupTransformType.Max,  GroupTransformType.None);
  if (a === 'align_top')    return applyGroupAlign(GroupTransformType.None, GroupTransformType.Min);
  if (a === 'align_vcenter')return applyGroupAlign(GroupTransformType.None, GroupTransformType.Mid);
  if (a === 'align_bottom') return applyGroupAlign(GroupTransformType.None, GroupTransformType.Max);
  if (a === 'distribute_h') return applyGroupAlign(GroupTransformType.Space, GroupTransformType.None);
  if (a === 'distribute_v') return applyGroupAlign(GroupTransformType.None, GroupTransformType.Space);

  // Flip Horizontal = mirror left-right across vertical center axis (scale X).
  // Flip Vertical   = mirror top-bottom across horizontal center axis (scale Y).
  // createTransform applies a delta, so pass only the mirror delta (not t composed in).
  if (a === 'flip_h') return transformSelection((t, node) => aroundCenterDelta(node, (m) => { m.scale(-1, 1); return m; }));
  if (a === 'flip_v') return transformSelection((t, node) => aroundCenterDelta(node, (m) => { m.scale(1, -1); return m; }));

  // Arrange / z-order
  if (a === 'front' || a === 'back' || a === 'forward_one' || a === 'back_one') {
    ensureObjectSelection();
    // Try document methods first (if present)
    const map = {
      front: ['bringToFront','toFront','arrangeFront'],
      back: ['sendToBack','toBack','arrangeBack'],
      forward_one: ['bringForward','moveForward','arrangeForward'],
      back_one: ['sendBackward','moveBackward','arrangeBackward'],
    };
    const names = map[a] || [];
    const node = sel.firstNode || (sel.nodes && sel.nodes[0]);
    for (const n of names) {
      try { if (typeof doc[n] === 'function') { doc[n](); return {ok:true, action, method:n}; } } catch(e) {}
      try { if (node && typeof node[n] === 'function') { node[n](); return {ok:true, action, method:'node.'+n}; } } catch(e) {}
    }

    // Fallback: reorder in parent via createMoveNodes (MCP-documented path)
    if (!node) throw new Error('No selected object found.');

    function nodeId(v) {
      try { const id = v && (v.nodeId ?? v.id ?? v.uid); return (id === undefined || id === null) ? '' : String(id); } catch(e) { return ''; }
    }
    function sameNode(aNode, bNode) {
      if (!aNode || !bNode) return false;
      try { if (typeof aNode.isSameNode === 'function' && aNode.isSameNode(bNode)) return true; } catch(e) {}
      try { if (typeof bNode.isSameNode === 'function' && bNode.isSameNode(aNode)) return true; } catch(e) {}
      try { if (aNode === bNode) return true; } catch(e) {}
      const ai = nodeId(aNode), bi = nodeId(bNode);
      if (ai && bi && ai === bi) return true;
      return false;
    }
    function collectKids(container) {
      const out = [];
      // Preferred: sibling walk (works reliably in Affinity MCP)
      try {
        let cur = container && container.firstChild ? container.firstChild : null;
        let guard = 0;
        while (cur && guard < 500) {
          out.push(cur);
          let next = null;
          try { next = cur.nextSibling; } catch(e) { next = null; }
          cur = next;
          guard++;
        }
        if (out.length) return out;
      } catch(e) {}
      // Fallback: children collection/array
      try {
        const kids = container && container.children;
        if (kids && kids.length !== undefined) {
          for (let i=0; i<kids.length; i++) {
            const ch = kids[i];
            if (ch) out.push(ch);
          }
        }
      } catch(e) {}
      return out;
    }

    let parent = null;
    let kids = [];
    let idx = -1;
    try { parent = node.parent; } catch(e) { parent = null; }
    if (parent) {
      kids = collectKids(parent);
      idx = kids.findIndex((ch) => sameNode(ch, node));
    }
    // Walk ancestors if needed
    if (idx < 0) {
      let cur = parent;
      for (let depth=0; cur && depth<8; depth++) {
        const k = collectKids(cur);
        const i = k.findIndex((ch) => sameNode(ch, node));
        if (i >= 0) { parent = cur; kids = k; idx = i; break; }
        let next = null; try { next = cur.parent; } catch(e) { next = null; }
        cur = next;
      }
    }
    if (!parent || !kids.length || idx < 0) {
      throw new Error('Arrange action could not locate the selected object in its parent container (MCP limitation for this object/container). Action: ' + a);
    }

    const count = kids.length;
    let ref = null;
    let placeAfter = false;
    if (a === 'front') { ref = kids[count - 1]; placeAfter = true; }
    else if (a === 'back') { ref = kids[0]; placeAfter = false; }
    else if (a === 'forward_one') {
      if (idx >= count - 1) return {ok:true, action, note:'already-front'};
      ref = kids[idx + 1]; placeAfter = true;
    } else if (a === 'back_one') {
      if (idx <= 0) return {ok:true, action, note:'already-back'};
      ref = kids[idx - 1]; placeAfter = false;
    }
    if (!ref) throw new Error('Arrange could not determine target position.');
    if (sameNode(ref, node)) return {ok:true, action, note:'no-op'};

    // MCP docs: createMoveNodes(selection, target, NodeMoveType, NodeChildType)
    // NodeMoveType/NodeChildType come from 'affinity:dom' (not globals). Import lazily.
    let nmt = (typeof NodeMoveType !== 'undefined') ? NodeMoveType : null;
    let nct = (typeof NodeChildType !== 'undefined') ? NodeChildType : null;
    if (!nmt || !nct) {
      try {
        const dom = require('affinity:dom');
        if (!nmt) nmt = dom.NodeMoveType || null;
        if (!nct) nct = dom.NodeChildType || null;
      } catch(e) {}
    }
    if (!nmt) {
      try { const dom2 = require('/dom.js'); if (!nmt) nmt = dom2.NodeMoveType || null; if (!nct) nct = dom2.NodeChildType || null; } catch(e) {}
    }
    const moveType = nmt ? (placeAfter ? (nmt.After ?? nmt.after ?? 1) : (nmt.Before ?? nmt.before ?? 0)) : (placeAfter ? 1 : 0);
    const childType = nct ? (nct.Main ?? nct.main ?? 0) : 0;
    const attempts = [
      () => DocumentCommand.createMoveNodes(sel, ref, moveType, childType),
      () => DocumentCommand.createMoveNodes(sel, ref, moveType),
    ];
    let cmd = null;
    let lastErr = null;
    for (const fn of attempts) { try { cmd = fn(); if (cmd) break; } catch(e) { lastErr = e; } }
    if (!cmd) throw new Error('Arrange action not supported by this Affinity build: ' + a + (lastErr ? (' (' + String(lastErr && lastErr.message ? lastErr.message : lastErr) + ')') : ''));
    doc.executeCommand(cmd, false);
    return { ok:true, action, method:'createMoveNodes', fromIndex: idx, toRefIndex: kids.findIndex((ch)=>sameNode(ch, ref)), placeAfter };
  }

  throw new Error('Unsupported object action: ' + action);
}

if (action.startsWith('char:')) {
  console.log(JSON.stringify(charAction(action.slice(5))));
} else if (action.startsWith('para:')) {
  console.log(JSON.stringify(paraAction(action.slice(5))));
} else if (action.startsWith('obj:')) {
  console.log(JSON.stringify(objAction(action.slice(4))));
} else {
  throw new Error('Unsupported action: ' + action);
}
"""

    def run_text_action_async(self, action: str, label: str, value: float | None = None) -> None:
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root)
            return
        self.info_var.set(f"Applying: {label}...")

        def work():
            anchor = getattr(self, "_align_anchor_value", "Selection Bounds")
            source = self._text_action_script(action, value, align_anchor=anchor)
            res = self._execute_source(self.client, source)
            is_error, msg, joined = self._mcp_result_error(res)
            if is_error:
                raise RuntimeError(msg + ("\n" + joined if joined and joined != msg else ""))
            return joined or label

        def done(result, err):
            if err:
                self.info_var.set(f"Action error: {err}")
                messagebox.showerror("Action", f"Could not apply {label}:\n{err}", parent=self.root)
                return
            self.info_var.set(f"Applied: {label}")

        self.run_bg(work, done)

    def redo_affinity_async(self) -> None:
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root)
            return
        self.info_var.set("Redo in Affinity...")

        def work():
            source = r"""
const { Document } = require('/document.js');
const doc = Document.current;
if (!doc) throw new Error('No active Affinity document found.');
try {
  let can = true;
  try { if (typeof doc.canRedo === 'function') can = !!doc.canRedo(); else if (doc.canRedo !== undefined) can = !!doc.canRedo; } catch(e) {}
  if (!can) { console.log('__REDO__nothing'); return; }
  const r = doc.redo();
  console.log('__REDO__ok:' + String(r));
} catch(e) {
  console.log('__REDO__err:' + String(e && e.message ? e.message : e));
}
"""
            res = self._execute_source(self.client, source)
            is_error, msg, joined = self._mcp_result_error(res)
            if is_error:
                raise RuntimeError(msg + ("\n" + joined if joined and joined != msg else ""))
            return joined

        def done(result, err):
            if err:
                self.info_var.set(f"Redo error: {err}")
                return
            txt = str(result or "")
            if "__REDO__nothing" in txt:
                self.info_var.set("Nothing to redo in Affinity.")
            elif "__REDO__err:" in txt:
                self.info_var.set("Redo failed: " + txt.split("__REDO__err:",1)[1].splitlines()[0][:120])
            else:
                self.info_var.set("Redo sent to Affinity.")

        self.run_bg(work, done)

    def apply_affinity_style_async(self, kind: str, style_name: str) -> None:
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root)
            return
        label = f"{kind} style: {style_name}"
        self.info_var.set(f"Applying {label}...")

        def work():
            source = self._apply_style_script(kind, style_name)
            res = self._execute_source(self.client, source)
            is_error, msg, joined = self._mcp_result_error(res)
            if is_error:
                raise RuntimeError(msg + ("\n" + joined if joined and joined != msg else ""))
            return joined or label

        def done(result, err):
            if err:
                self.info_var.set(f"Style error: {err}")
                messagebox.showerror("Apply style", f"Could not apply {label}:\n{err}", parent=self.root)
                return
            self.info_var.set(f"Applied {label}")

        self.run_bg(work, done)

    # ---------------- Buttons rendering ----------------
    def _render_category_tabs(self) -> None:
        strip = getattr(self, "category_strip", None)
        if strip is None or not strip.winfo_exists():
            return
        for w in strip.winfo_children():
            w.destroy()
        self.category_tab_canvas = None

        c = self.colors
        if not self.categories:
            self.categories = [{"name": "default", "expanded": True}]

        names = [str(cat.get("name") or "default") for cat in self.categories]
        # Keep selected category valid (special tabs are also valid).
        special = {STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID, FONTS_TAB_ID, MIDI_TAB_ID, LOG_TAB_ID}
        if self.selected_category not in names and self.selected_category not in special:
            self.selected_category = names[0]

        tab_items = [(name, name, f"Category: {name}") for name in names]
        tab_items.append((CHARACTER_TAB_ID, "Character", "Character formatting"))
        tab_items.append((PARAGRAPH_TAB_ID, "Paragraph", "Paragraph formatting"))
        tab_items.append((TRANSFORM_TAB_ID, "Transform", "Alignment, flip, arrange"))
        tab_items.append((STYLES_TAB_ID, "Styles", "Affinity styles (from MCP)"))
        tab_items.append((FONTS_TAB_ID, "Fonts", "Installed fonts (test)"))
        tab_items.append((MIDI_TAB_ID, "MIDI", "MIDI / shortcuts (test)"))
        tab_items.append((LOG_TAB_ID, "Log", "Launcher / MIDI log"))

        for idx, (tab_id, label, tip) in enumerate(tab_items):
            is_selected = tab_id == self.selected_category
            tab_w = 28
            tab_h = max(72, 10 + len(label) * 8)
            canvas = tk.Canvas(strip, width=tab_w, height=tab_h, bg=c["bg"], highlightthickness=0, bd=0)
            canvas.pack(side=tk.TOP, pady=(0 if idx == 0 else 4, 0))

            fill = c["accent"] if is_selected else c["panel2"]
            outline = c["accent"] if is_selected else c["border"]
            text_fill = "white" if is_selected else c["fg"]

            canvas.create_rectangle(1, 1, tab_w - 1, tab_h - 1, fill=fill, outline=outline, width=1)
            canvas.create_text(
                tab_w / 2, tab_h / 2,
                text=label,
                fill=text_fill,
                font=("Segoe UI", 9, "bold"),
                angle=90,
            )

            def select(_e=None, tid=tab_id):
                self.select_category(tid)

            canvas.bind("<Button-1>", select)
            canvas.configure(cursor="hand2")
            ToolTip(canvas, tip, c)
            if is_selected:
                self.category_tab_canvas = canvas

    def select_category(self, name: str) -> None:
        names = [str(cat.get("name") or "default") for cat in self.categories]
        special = {STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID, FONTS_TAB_ID, MIDI_TAB_ID, LOG_TAB_ID}
        if name not in names and name not in special:
            return
        self.selected_category = name
        self._render_buttons()
        self._auto_save()
        if name == STYLES_TAB_ID and not self.affinity_styles.get("fetched_at") and not self.styles_loading:
            # Auto-fetch when opened (best effort).
            if self.client is not None:
                self.fetch_affinity_styles_async()

    # ---------------- MIDI / Shortcuts / Fonts (test build) ----------------
    def _all_buttons_flat(self):
        # The app stores buttons as a flat list of dicts with a "category" field.
        out = []
        for b in getattr(self, "buttons_data", []) or []:
            if isinstance(b, dict):
                bb = dict(b)
                bb["_category"] = str(b.get("category") or "default")
                out.append(bb)
        return out

    def _button_label(self, b):
        # Buttons are saved with "label" (the setup window's name), not "name".
        name = str(b.get("label") or b.get("name") or "button").strip() or "button"
        cat = str(b.get("_category") or b.get("category") or "default")
        return f"{cat} / {name} ({str(b.get('id',''))[:8]})"

    def _get_button_by_id(self, button_id):
        for b in getattr(self, "buttons_data", []) or []:
            if isinstance(b, dict) and str(b.get("id")) == str(button_id):
                return b
        return None

    def _get_shortcut_for_button(self, button_id: str) -> str:
        shortcuts = self.cfg.get("shortcuts", {})
        if not isinstance(shortcuts, dict):
            return ""
        bid = str(button_id)
        for k, v in shortcuts.items():
            if str(v) == bid:
                return str(k)
        return ""

    def _get_midi_for_button(self, button_id: str) -> str:
        mappings = self.cfg.get("midi_mappings", {})
        if not isinstance(mappings, dict):
            return ""
        bid = str(button_id)
        for k, v in mappings.items():
            if str(v) == bid:
                return str(k)
        return ""

    def _set_button_shortcut(self, button_id: str, shortcut: str) -> None:
        shortcuts = self.cfg.setdefault("shortcuts", {})
        if not isinstance(shortcuts, dict):
            shortcuts = {}
            self.cfg["shortcuts"] = shortcuts
        bid = str(button_id)
        for k in [k for k, v in list(shortcuts.items()) if str(v) == bid]:
            shortcuts.pop(k, None)
        combo = (shortcut or "").strip()
        if combo:
            for k in [k for k in list(shortcuts.keys()) if str(k).lower() == combo.lower()]:
                shortcuts.pop(k, None)
            shortcuts[combo] = bid

    def _set_button_midi_mapping(self, button_id: str, midi_key: str) -> None:
        mappings = self.cfg.setdefault("midi_mappings", {})
        if not isinstance(mappings, dict):
            mappings = {}
            self.cfg["midi_mappings"] = mappings
        bid = str(button_id)
        for k in [k for k, v in list(mappings.items()) if str(v) == bid]:
            mappings.pop(k, None)
        key = (midi_key or "").strip()
        if key:
            for k in [k for k in list(mappings.keys()) if str(k).lower() == key.lower()]:
                mappings.pop(k, None)
            mappings[key] = bid

    def _trigger_button_by_id(self, button_id, source: str = ""):
        b = self._get_button_by_id(button_id)
        if not b:
            msg = f"Mapped button not found ({source or 'trigger'}): {button_id}"
            self.info_var.set(msg)
            try: self._midi_log(msg)
            except Exception: pass
            return
        label = self._button_label(b)
        has_action = bool(str(b.get("source") or "").strip() or str(b.get("script") or "").strip())
        msg = f"{source} triggered: {label}" if source else f"Triggered: {label}"
        if not has_action:
            msg += " (button has no script; opening setup)"
        def _run():
            self.info_var.set(msg)
            try: self._midi_log(msg)
            except Exception: pass
            self.run_script_for_button(b)
        self.root.after(0, _run)

    def _bind_shortcuts(self):
        # Bind once; handler reads current mappings live.
        if getattr(self, "_shortcuts_bound", False):
            return
        try:
            self.root.bind_all("<KeyPress>", self._on_keypress_shortcut, add="+")
            # Some Windows/Tk setups deliver Alt combos more reliably via these.
            self.root.bind_all("<Alt-KeyPress>", self._on_keypress_shortcut, add="+")
            self.root.bind_all("<Control-Alt-KeyPress>", self._on_keypress_shortcut, add="+")
            self._shortcuts_bound = True
            try:
                self._midi_log("shortcuts bound")
            except Exception:
                pass
        except Exception:
            pass

    def _normalize_shortcut_event(self, event):
        keysym = (getattr(event, "keysym", "") or "").strip()
        if not keysym:
            return None
        if keysym.lower() in {"shift_l","shift_r","control_l","control_r","alt_l","alt_r","meta_l","meta_r","caps_lock"}:
            return None
        mods = []
        state = int(getattr(event, "state", 0) or 0)
        if state & 0x0004: mods.append("Ctrl")
        if state & 0x0001: mods.append("Shift")
        if state & 0x20000 or state & 0x0008: mods.append("Alt")
        key = keysym.upper()
        rename = {"RETURN":"ENTER","ESCAPE":"ESC","PRIOR":"PAGE_UP","NEXT":"PAGE_DOWN"}
        key = rename.get(key, key)
        return "+".join(mods + [key]) if mods else key

    def _shortcut_canonical(self, combo: str) -> str:
        parts = [p.strip() for p in str(combo or "").split("+") if p.strip()]
        if not parts:
            return ""
        mods = []
        key = parts[-1]
        for p in parts[:-1]:
            u = p.upper()
            if u == "CONTROL": u = "CTRL"
            if u in {"CTRL","SHIFT","ALT"} and u not in mods:
                mods.append(u)
        order = {"CTRL":0,"SHIFT":1,"ALT":2}
        mods.sort(key=lambda x: order.get(x, 99))
        key_u = key.upper()
        rename = {"RETURN":"ENTER","ESCAPE":"ESC","PRIOR":"PAGE_UP","NEXT":"PAGE_DOWN"}
        key_u = rename.get(key_u, key_u)
        return "+".join(mods + [key_u]) if mods else key_u

    def _on_keypress_shortcut(self, event):
        shortcuts = self.cfg.get("shortcuts", {})
        if not isinstance(shortcuts, dict) or not shortcuts:
            return
        w = self.root.focus_get()
        try:
            cls = w.winfo_class() if w else ""
        except Exception:
            cls = ""
        combo = self._normalize_shortcut_event(event)
        if not combo:
            return
        # Don't hijack typing in text inputs.
        if cls in {"Text", "Entry", "TEntry", "Spinbox", "TSpinbox", "TCombobox", "Combobox"}:
            if "+" in combo:
                try:
                    self._midi_log(f"shortcut ignored (focus={cls}): {combo}")
                except Exception:
                    pass
            return
        button_id = shortcuts.get(combo)
        matched_combo = combo
        if not button_id:
            combo_l = combo.lower()
            for k, v in shortcuts.items():
                if str(k).lower() == combo_l:
                    button_id = v
                    matched_combo = str(k)
                    break
        if not button_id:
            # Canonical fallback (handles modifier order/name differences).
            ev_can = self._shortcut_canonical(combo)
            for k, v in shortcuts.items():
                if self._shortcut_canonical(str(k)) == ev_can:
                    button_id = v
                    matched_combo = str(k)
                    break
        if button_id:
            try:
                self._midi_log(f"shortcut trigger {matched_combo} -> {button_id} (event={combo} focus={cls})")
            except Exception:
                pass
            self._trigger_button_by_id(str(button_id), source=f"Shortcut {matched_combo}")
            return "break"
        # Debug: show modifier combos that didn't match (helps diagnose mismatches).
        if "+" in combo:
            try:
                self._midi_log(f"shortcut no-match {combo} focus={cls} keysym={getattr(event,'keysym','')} state={getattr(event,'state',0)}")
            except Exception:
                pass
            try:
                # Visible hint only when shortcuts exist; helps live debugging.
                self.info_var.set(f"Shortcut pressed (no match): {combo}")
            except Exception:
                pass

    def _capture_shortcut(self, parent=None):
        parent = parent or self.root
        dlg = tk.Toplevel(parent)
        dlg.title("Capture Shortcut"); dlg.configure(bg=self.colors["bg"])
        dlg.transient(parent)
        dlg.geometry("320x140")
        try:
            dlg.grab_set()
        except Exception:
            pass
        ttk.Label(dlg, text="Press a key combination...\n(Click Cancel to abort)", justify="center").pack(padx=16, pady=18)
        result = {"value": None}
        def on_key(event):
            combo = self._normalize_shortcut_event(event)
            if not combo:
                return
            result["value"] = combo
            try:
                dlg.destroy()
            except Exception:
                pass
            return "break"
        def cancel():
            try:
                dlg.destroy()
            except Exception:
                pass
        ttk.Button(dlg, text="Cancel", command=cancel).pack(pady=(0, 12))
        dlg.bind("<KeyPress>", on_key, add="+")
        dlg.protocol("WM_DELETE_WINDOW", cancel)
        try:
            dlg.lift()
            dlg.focus_force()
        except Exception:
            pass
        self.root.wait_window(dlg)
        return result["value"]

    def _ensure_mido_backend(self):
        if mido is None:
            return False, "mido is not installed"
        if getattr(self, "_mido_backend_ready", False):
            return True, getattr(self, "_mido_backend_name", "")
        last_err = None
        for name in ("mido.backends.rtmidi", "mido.backends.pygame", "mido.backends.rtmidi_python", "mido.backends.portmidi"):
            try:
                mido.set_backend(name)
                # Probe for real availability (catches missing backend modules like rtmidi).
                mido.get_input_names()
                self._mido_backend_ready = True
                self._mido_backend_name = name
                return True, name
            except Exception as e:
                last_err = e
                continue
        return False, str(last_err or "No usable MIDI backend found (install pygame or python-rtmidi)")

    def _capture_midi(self, timeout_sec=8.0, parent=None):
        parent = parent or self.root
        ok, backend_or_err = self._ensure_mido_backend()
        if not ok:
            messagebox.showwarning("MIDI", f"MIDI backend unavailable: {backend_or_err}\n\nInstalled options: mido + pygame are supported.\nIf needed: pip install mido pygame", parent=parent)
            return None
        port_name = self.cfg.get("midi_device", "") or ""
        if not port_name:
            # Try to auto-select first available device for convenience.
            try:
                names = mido.get_input_names() or []
            except Exception:
                names = []
            if names:
                port_name = str(names[0])
                self.cfg["midi_device"] = port_name
                try:
                    self._save_config_file(self.config_path, silent=True)
                except Exception:
                    pass
            else:
                messagebox.showwarning("MIDI", "No MIDI input device found. Connect a device and open the MIDI tab.", parent=parent)
                return None

        done = threading.Event()
        req = {"port": port_name, "done": False, "key": None, "msg": None, "err": None, "event": done}
        msg_box = req  # compat name below

        # Reuse the active listener for this same device when possible.
        # Opening the same MIDI input twice can fail on Windows backends.
        use_listener = (
            getattr(self, "_midi_thread", None) is not None
            and getattr(self._midi_thread, "is_alive", lambda: False)()
            and getattr(self, "_midi_listener_device", "") == port_name
        )
        self._midi_capture_req = req
        if not use_listener:
            try:
                self._start_midi_listener()
            except Exception as e:
                req["err"] = str(e)
                req["done"] = True
                done.set()

        # Timeout guard so capture never hangs forever.
        def _timeout():
            if not req.get("done"):
                req["err"] = req.get("err") or f"No MIDI message received on '{port_name}' within {int(timeout_sec)}s."
                req["done"] = True
                done.set()
        try:
            self.root.after(int(timeout_sec * 1000), _timeout)
        except Exception:
            pass

        dlg = tk.Toplevel(parent)
        dlg.title("Capture MIDI"); dlg.configure(bg=self.colors["bg"])
        dlg.transient(parent)
        dlg.geometry("360x150")
        ttk.Label(dlg, text=f"Listening on:\n{port_name}\n\nSend a Note On or CC...", justify="center").pack(padx=16, pady=14)
        def cancel():
            req["done"] = True
            done.set()
            try:
                dlg.destroy()
            except Exception:
                pass
        ttk.Button(dlg, text="Cancel", command=cancel).pack(pady=(0,10))
        dlg.protocol("WM_DELETE_WINDOW", cancel)
        def poll():
            if req.get("done") or done.is_set():
                try:
                    if dlg.winfo_exists(): dlg.destroy()
                except Exception:
                    pass
                return
            self.root.after(100, poll)
        try:
            dlg.deiconify()
            dlg.lift()
            dlg.focus_force()
            dlg.grab_set()
        except Exception:
            pass
        poll()
        try:
            dlg.wait_window()
        except Exception:
            self.root.wait_window(dlg)

        # Clear capture request if it was ours
        if getattr(self, "_midi_capture_req", None) is req:
            self._midi_capture_req = None

        # Always restart after capture. Some backends/devices stop delivering after
        # a capture interaction or modal dialog; a clean restart is more reliable.
        try:
            self._midi_log(f"capture finished (err={msg_box.get('err')}, key={msg_box.get('key')}); restarting listener")
            self._restart_midi_listener(force=True)
        except Exception:
            pass

        if msg_box.get("err"):
            messagebox.showerror("MIDI", msg_box["err"], parent=parent)
            return None
        if msg_box.get("key"):
            return str(msg_box["key"])
        msg = msg_box.get("msg")
        if msg is None:
            return None
        if getattr(msg, "type", "") == "note_on":
            return f"note_on:ch{getattr(msg,'channel',0)+1}:note{getattr(msg,'note',0)}"
        if getattr(msg, "type", "") == "control_change":
            return f"cc:ch{getattr(msg,'channel',0)+1}:cc{getattr(msg,'control',0)}"
        return None

    def _midi_match_key(self, msg):
        if msg is None:
            return None
        t = getattr(msg, "type", "")
        if t == "note_on":
            if int(getattr(msg, "velocity", 0) or 0) == 0:
                return None
            return f"note_on:ch{getattr(msg,'channel',0)+1}:note{getattr(msg,'note',0)}"
        if t == "control_change":
            return f"cc:ch{getattr(msg,'channel',0)+1}:cc{getattr(msg,'control',0)}"
        return None

    def _midi_log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        try:
            print(line, flush=True)
        except Exception:
            pass
        try:
            log_path = DATA_DIR / "affinity_midi_debug.log"
            with log_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass
        # Mirror into in-app Log tab (thread-safe). (Also captured by stdout tee when available.)
        try:
            q = getattr(self, "_ui_log_queue", None)
            if q is not None and not getattr(self, "_stdout_tee_installed", False):
                q.put(line)
        except Exception:
            pass

    def _start_midi_listener(self):
        # Stop any previous listener first (prevents duplicate listeners / port conflicts).
        try:
            old_stop = getattr(self, "_midi_stop", None)
            if old_stop is not None:
                old_stop.set()
        except Exception:
            pass
        stop_event = threading.Event()
        self._midi_stop = stop_event
        self._midi_thread = None
        ok, backend_err = self._ensure_mido_backend()
        if not ok:
            try:
                self.info_var.set(f"MIDI unavailable: {backend_err}")
            except Exception:
                pass
            self._midi_log(f"backend unavailable: {backend_err}")
            return
        device = self.cfg.get("midi_device", "")
        if not device:
            try:
                self.info_var.set("MIDI: no device selected")
            except Exception:
                pass
            self._midi_log("no device selected")
            return
        self._midi_listener_device = device
        gen = int(getattr(self, "_midi_listener_gen", 0) or 0) + 1
        self._midi_listener_gen = gen

        def worker(my_gen: int, my_stop: threading.Event, my_device: str):
            inp = None
            try:
                self._midi_log(f"opening input: {my_device}")
                inp = mido.open_input(my_device)
                try:
                    nmap = len(self.cfg.get("midi_mappings", {}) or {}) if isinstance(self.cfg.get("midi_mappings", {}), dict) else 0
                    def _ui():
                        self.info_var.set(f"MIDI listening: {my_device} ({nmap} mapping(s))")
                        try:
                            if hasattr(self, "midi_status_label"):
                                self.midi_status_label.configure(text=f"Listening: {my_device} ({nmap} mapping(s))", fg=self.colors["muted"])
                        except Exception:
                            pass
                    self.root.after(0, _ui)
                    self._midi_log(f"listening: {my_device} mappings={nmap}")
                except Exception:
                    pass
                # Drain stale pending messages so old buffered notes don't fire immediately.
                try:
                    for _ in inp.iter_pending():
                        pass
                except Exception:
                    pass
                while not my_stop.is_set() and getattr(self, "_midi_listener_gen", None) == my_gen:
                    msg = None
                    try:
                        # iter_pending() is the safest non-blocking path across pygame/rtmidi backends.
                        for pending in inp.iter_pending():
                            msg = pending
                            break
                    except Exception:
                        msg = None
                    if msg is None:
                        time.sleep(0.01)
                        continue
                    if my_stop.is_set() or getattr(self, "_midi_listener_gen", None) != my_gen:
                        break

                    # Debug visibility: show that MIDI traffic is arriving.
                    try:
                        mtype = getattr(msg, "type", "?")
                        if mtype not in {"clock", "active_sensing"}:
                            preview = str(msg)
                            self._midi_log(f"msg: {preview}")
                            def _ui():
                                self.info_var.set(f"MIDI msg: {preview[:120]}")
                                try:
                                    if hasattr(self, "midi_status_label"):
                                        self.midi_status_label.configure(text=f"Last MIDI: {preview[:80]}", fg=self.colors["fg"])
                                except Exception:
                                    pass
                            self.root.after(0, _ui)
                    except Exception:
                        pass

                    # Capture mode (used by Button Setup / MIDI tab capture buttons).
                    cap = getattr(self, "_midi_capture_req", None)
                    if isinstance(cap, dict) and cap.get("port") == my_device and not cap.get("done"):
                        cap_key = self._midi_match_key(msg)
                        if cap_key:
                            cap["msg"] = msg
                            cap["key"] = cap_key
                            cap["done"] = True
                            ev = cap.get("event")
                            if ev is not None:
                                try:
                                    ev.set()
                                except Exception:
                                    pass
                            self._midi_log(f"capture matched: {cap_key}")
                            try:
                                self.root.after(0, lambda p=cap_key: self.info_var.set(f"MIDI captured: {p}"))
                            except Exception:
                                pass
                            continue
                        else:
                            # Ignore non-note/cc messages while capturing.
                            continue

                    key = self._midi_match_key(msg)
                    if not key:
                        continue
                    mappings = self.cfg.get("midi_mappings", {})
                    if not isinstance(mappings, dict):
                        continue
                    button_id = mappings.get(key)
                    if not button_id:
                        kl = str(key).lower()
                        for mk, mv in mappings.items():
                            if str(mk).lower() == kl:
                                button_id = mv
                                key = str(mk)
                                break
                    if button_id:
                        self._midi_log(f"trigger {key} -> {button_id}")
                        self.root.after(0, lambda k=key, bid=str(button_id): self._trigger_button_by_id(bid, source=f"MIDI {k}"))
                    else:
                        self._midi_log(f"unmapped {key}")
                        self.root.after(0, lambda k=key: self.info_var.set(f"MIDI received (unmapped): {k}"))
            except Exception as e:
                if not my_stop.is_set() and getattr(self, "_midi_listener_gen", None) == my_gen:
                    self._midi_log(f"listener error: {e}")
                    try:
                        self.root.after(0, lambda err=str(e): self.info_var.set(f"MIDI listener stopped: {err}"))
                    except Exception:
                        pass
            finally:
                try:
                    if inp is not None:
                        inp.close()
                except Exception:
                    pass
                self._midi_log(f"listener closed: {my_device}")

        t = threading.Thread(target=worker, args=(gen, stop_event, device), daemon=True)
        self._midi_thread = t
        t.start()
        try:
            self.info_var.set(f"MIDI starting: {device}")
        except Exception:
            pass
        try:
            if hasattr(self, "midi_status_label"):
                self.midi_status_label.configure(text=f"Starting MIDI listener... ({device})", fg=self.colors["muted"])
        except Exception:
            pass

        t = threading.Thread(target=worker, args=(gen, stop_event, device), daemon=True)
        self._midi_thread = t
        t.start()
        try:
            self.info_var.set(f"MIDI starting: {device}")
        except Exception:
            pass
        try:
            if hasattr(self, "midi_status_label"):
                self.midi_status_label.configure(text=f"Starting MIDI listener... ({device})", fg=self.colors["muted"])
        except Exception:
            pass

    def _restart_midi_listener(self, force: bool = False):
        device = str(self.cfg.get("midi_device", "") or "")
        cur_thread = getattr(self, "_midi_thread", None)
        cur_dev = str(getattr(self, "_midi_listener_device", "") or "")
        cur_alive = bool(cur_thread is not None and getattr(cur_thread, "is_alive", lambda: False)())
        if not force and cur_alive and cur_dev == device and device:
            # Listener already running for this device; mappings are read live.
            try:
                nmap = len(self.cfg.get("midi_mappings", {}) or {}) if isinstance(self.cfg.get("midi_mappings", {}), dict) else 0
                self.info_var.set(f"MIDI listening: {device} ({nmap} mapping(s))")
                if hasattr(self, "midi_status_label"):
                    self.midi_status_label.configure(text=f"Listening: {device} ({nmap} mapping(s))", fg=self.colors["muted"])
            except Exception:
                pass
            return
        # Cancel any pending restart/start.
        try:
            pending = getattr(self, "_midi_restart_after", None)
            if pending:
                self.root.after_cancel(pending)
        except Exception:
            pass
        self._midi_restart_after = None
        # Stop old listener and restart after a short delay so the MIDI port is released.
        try:
            if getattr(self, "_midi_stop", None):
                self._midi_stop.set()
        except Exception:
            pass
        try:
            if hasattr(self, "midi_status_label"):
                self.midi_status_label.configure(text=f"Restarting MIDI listener... ({device or 'no device'})", fg=self.colors["muted"])
        except Exception:
            pass
        def _do_start():
            self._midi_restart_after = None
            self._start_midi_listener()
        # Delay start slightly to avoid port-in-use race with previous listener thread.
        try:
            self._midi_restart_after = self.root.after(350, _do_start)
        except Exception:
            self._midi_restart_after = None
            self._start_midi_listener()

    # ---------------- Clara font-tag CSV import ----------------
    def _default_clara_csv_path(self) -> Path:
        name = "clara-font-manager-database.csv"
        candidates = [
            HERE.parent / "Font Manager Database" / name,
            APP_DIR.parent / "Font Manager Database" / name,
            DATA_DIR / name,
            HERE / name,
        ]
        seen: set[str] = set()
        for cand in candidates:
            key = str(cand)
            if key in seen:
                continue
            seen.add(key)
            if cand.exists():
                return cand
        return candidates[0]

    def _parse_clara_csv(self, path: Path):
        """Parse Clara Font Manager CSV export.

        Returns (tags, font_tags) where font_tags maps "Family::Style" -> [tag, ...].
        Supported record_type values: "tag" (tag definition) and "font_tag" (assignment).
        """
        raw = Path(path).read_bytes()
        text = None
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw.decode("utf-8", errors="replace")

        tags: list[str] = []
        font_tags: dict[str, list[str]] = {}
        seen_tags: set[str] = set()
        reader = csv.reader(io.StringIO(text))
        next(reader, None)  # header
        for row in reader:
            if not row:
                continue
            rec = (row[0] if len(row) > 0 else "").strip().lower()
            font_key = (row[2] if len(row) > 2 else "").strip()
            tag = (row[3] if len(row) > 3 else "").strip()
            if rec == "tag" and tag:
                if tag not in seen_tags:
                    seen_tags.add(tag)
                    tags.append(tag)
            elif rec == "font_tag" and font_key and tag:
                lst = font_tags.setdefault(font_key, [])
                if tag not in lst:
                    lst.append(tag)
        return tags, font_tags

    def _split_clara_font_key(self, font_key: str):
        text = str(font_key or "").strip()
        if "::" in text:
            family, style = text.split("::", 1)
            return family.strip(), style.strip()
        return text, ""

    def _render_fonts_panel(self):
        c = self.colors
        for w in self.tiles_frame.winfo_children():
            w.destroy()
        section = tk.Frame(self.tiles_frame, bg=c["bg"])
        section.grid(row=0, column=0, sticky="nsew")
        self.tiles_frame.grid_columnconfigure(0, weight=1)

        tk.Label(section, text="Fonts / Clara tags (test)", bg=c["bg"], fg=c["fg"],
                 font=("Segoe UI Semibold", 10), anchor="w").pack(fill=tk.X, pady=(2, 2))
        tk.Label(section, text="Import Clara CSV, filter by tag, preview fonts. Double-click a row to apply to selected Affinity text.",
                 bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8), anchor="w", justify=tk.LEFT,
                 wraplength=260).pack(fill=tk.X, pady=(0, 8))

        # CSV import row
        csv_box = tk.Frame(section, bg=c["bg"])
        csv_box.pack(fill=tk.X, pady=(0, 4))
        saved_path = self.cfg.get("clara_csv_path", "") if isinstance(self.cfg.get("clara_csv_path"), str) else ""
        if not saved_path and not PORTABLE_CLEAN_START:
            auto = self._default_clara_csv_path()
            if auto.exists():
                saved_path = str(auto)
                self.cfg["clara_csv_path"] = saved_path
        csv_var = tk.StringVar(value=saved_path)
        tk.Label(csv_box, text="Clara CSV:", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8)).pack(side=tk.LEFT)
        ttk.Entry(csv_box, textvariable=csv_var, width=16).pack(side=tk.LEFT, padx=(6, 4), fill=tk.X, expand=True)

        csv_status = tk.Label(section, text="", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8),
                              anchor="w", justify=tk.LEFT, wraplength=260)
        csv_status.pack(fill=tk.X, pady=(0, 4))

        tag_row = tk.Frame(section, bg=c["bg"])
        tag_row.pack(fill=tk.X, pady=(0, 4))
        tk.Label(tag_row, text="Tag:", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8)).pack(side=tk.LEFT)
        tag_var = tk.StringVar(value="All")
        tag_combo = ttk.Combobox(tag_row, textvariable=tag_var, values=["All"], state="readonly", width=14)
        tag_combo.pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)

        filter_row = tk.Frame(section, bg=c["bg"])
        filter_row.pack(fill=tk.X, pady=(0, 4))
        tk.Label(filter_row, text="Filter:", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8)).pack(side=tk.LEFT)
        filt_var = tk.StringVar(value="")
        ttk.Entry(filter_row, textvariable=filt_var, width=16).pack(side=tk.LEFT, padx=(6, 0), fill=tk.X, expand=True)

        # Scrollable preview list (canvas + rows)
        list_wrap = tk.Frame(section, bg=c["bg"])
        list_wrap.pack(fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(list_wrap, bg=c["panel2"], highlightthickness=1, highlightbackground=c["border"], bd=0)
        sb = ttk.Scrollbar(list_wrap, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        rows_frame = tk.Frame(canvas, bg=c["panel2"])
        win_id = canvas.create_window((0, 0), window=rows_frame, anchor="nw")
        rows_frame.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win_id, width=e.width))
        def _wheel(event):
            try:
                delta = int(-1 * (event.delta / 120)) if event.delta else 0
                if delta:
                    canvas.yview_scroll(delta, "units")
            except Exception:
                pass
        canvas.bind("<MouseWheel>", _wheel)
        rows_frame.bind("<MouseWheel>", _wheel)

        status = tk.Label(section, text="Loading fonts...", bg=c["bg"], fg=c["muted"],
                          font=("Segoe UI", 8), anchor="w")
        status.pack(fill=tk.X, pady=(0, 4))

        installed_fonts: list[str] = []
        clara_tags: list[str] = []
        clara_font_tags: dict[str, list[str]] = {}
        entries: list[tuple[str, str]] = []  # (display meta, family name to apply)
        selected_idx = {"i": -1}
        row_widgets: list[tk.Frame] = []

        def safe_gui():
            try:
                return bool(status.winfo_exists() and canvas.winfo_exists())
            except Exception:
                return False

        def select_row(i: int):
            selected_idx["i"] = i
            for idx, row in enumerate(row_widgets):
                bg = c["accent2"] if idx == i else c["panel2"]
                fg = "white" if idx == i else c["fg"]
                subfg = "#dbe7ff" if idx == i else c["muted"]
                try:
                    row.configure(bg=bg)
                    for child in row.winfo_children():
                        child.configure(bg=bg)
                        if str(child.cget("text")).startswith("Aa Bb"):
                            child.configure(fg=fg)
                        else:
                            child.configure(fg=subfg)
                except Exception:
                    pass

        def apply_selected(_e=None):
            i = selected_idx["i"]
            if i < 0 or i >= len(entries):
                self.info_var.set("Select a font first.")
                return
            family = entries[i][1]
            if not family:
                return
            self._apply_font_to_affinity_async(family)

        def refresh_list(*_):
            if not safe_gui():
                return
            try:
                import tkinter.font as tkfont
            except Exception:
                tkfont = None
            q = filt_var.get().strip().lower()
            active_tag = tag_var.get().strip()
            entries.clear()
            for w in rows_frame.winfo_children():
                w.destroy()
            row_widgets.clear()
            selected_idx["i"] = -1
            # Keep font objects alive to prevent Tk fallback/GC issues.
            preview_fonts = []

            if clara_font_tags:
                for key in sorted(clara_font_tags.keys(), key=lambda k: str(k).lower()):
                    item_tags = clara_font_tags[key]
                    if active_tag and active_tag != "All" and active_tag not in item_tags:
                        continue
                    family, style_name = self._split_clara_font_key(key)
                    meta = family if not style_name else f"{family}  ({style_name})"
                    if item_tags:
                        meta = f"{meta}   [{', '.join(item_tags)}]"
                    hay = f"{key} {family} {style_name} {' '.join(item_tags)}".lower()
                    if q and q not in hay:
                        continue
                    entries.append((meta, family))
            else:
                for family in installed_fonts:
                    if q and q not in family.lower():
                        continue
                    entries.append((family, family))

            max_rows = 250
            shown = entries[:max_rows]
            for idx, (meta, family) in enumerate(shown):
                row = tk.Frame(rows_frame, bg=c["panel2"], highlightthickness=0, bd=0)
                row.pack(fill=tk.X, padx=2, pady=1)
                # preview label (actual font family)
                fnt = ("Segoe UI", 13)
                if tkfont is not None:
                    try:
                        fnt_obj = tkfont.Font(root=self.root, family=family, size=13)
                        # Keep it even if Tk resolves to a fallback; this avoids GC/font-handle issues.
                        preview_fonts.append(fnt_obj)
                        fnt = fnt_obj
                    except Exception:
                        fnt = (family, 13)
                else:
                    fnt = (family, 13)
                sample = f"Aa Bb Cc 123  ?  {family}"
                preview = tk.Label(row, text=sample, bg=c["panel2"], fg=c["fg"], anchor="w", font=fnt)
                preview.pack(fill=tk.X, padx=6, pady=(4, 0))
                meta_lbl = tk.Label(row, text=meta, bg=c["panel2"], fg=c["muted"], anchor="w",
                                    font=("Segoe UI", 7), justify=tk.LEFT, wraplength=250)
                meta_lbl.pack(fill=tk.X, padx=6, pady=(0, 4))

                def _bind_click(widget, i=idx):
                    widget.bind("<Button-1>", lambda _e, ii=i: select_row(ii))
                    widget.bind("<Double-Button-1>", lambda _e, ii=i: (select_row(ii), apply_selected()))
                    widget.bind("<MouseWheel>", _wheel)
                _bind_click(row, idx)
                _bind_click(preview, idx)
                _bind_click(meta_lbl, idx)
                row_widgets.append(row)
            # attach refs to the frame so they live as long as the list does
            rows_frame._preview_fonts = preview_fonts

            source = f"Clara CSV ({len(clara_font_tags)} tagged fonts)" if clara_font_tags else "installed fonts"
            tag_info = "" if (not active_tag or active_tag == "All") else f" | tag: {active_tag}"
            extra = f" (showing first {max_rows})" if len(entries) > max_rows else ""
            status.configure(text=f"{len(entries)} fonts from {source}{tag_info}{extra}", fg=c["muted"])
            canvas.yview_moveto(0)

        def update_tag_combo():
            values = ["All"] + list(clara_tags)
            tag_combo["values"] = values
            if tag_var.get() not in values:
                tag_var.set("All")
            refresh_list()

        def reload_csv():
            nonlocal clara_tags, clara_font_tags
            path_text = csv_var.get().strip()
            if not path_text:
                clara_tags, clara_font_tags = [], {}
                csv_status.configure(text="No Clara CSV imported (showing installed fonts).", fg=c["muted"])
                update_tag_combo()
                return
            path = Path(path_text)
            if not path.exists():
                clara_tags, clara_font_tags = [], {}
                csv_status.configure(text=f"CSV not found: {path.name}", fg=c["danger"])
                update_tag_combo()
                return
            try:
                clara_tags, clara_font_tags = self._parse_clara_csv(path)
                csv_status.configure(
                    text=f"Imported {len(clara_tags)} tags / {len(clara_font_tags)} tagged fonts from {path.name}",
                    fg=c["ok"],
                )
                self.cfg["clara_csv_path"] = str(path)
                update_tag_combo()
            except Exception as e:
                clara_tags, clara_font_tags = [], {}
                csv_status.configure(text=f"CSV import error: {e}", fg=c["danger"])
                update_tag_combo()

        def browse_csv():
            initial = str(Path(csv_var.get()).parent) if csv_var.get() else str(HERE.parent)
            filename = filedialog.askopenfilename(
                title="Import Clara Font Manager CSV",
                initialdir=initial,
                filetypes=[("Clara CSV", "*.csv"), ("All files", "*.*")],
                parent=self.root,
            )
            if not filename:
                return
            csv_var.set(filename)
            self.cfg["clara_csv_path"] = filename
            self.save_config(silent=True)
            reload_csv()
            self.info_var.set(f"Clara CSV imported: {Path(filename).name}")

        def clear_csv():
            csv_var.set("")
            self.cfg["clara_csv_path"] = ""
            self.save_config(silent=True)
            reload_csv()
            self.info_var.set("Clara CSV cleared; showing installed fonts.")

        ttk.Button(csv_box, text="Import", command=browse_csv).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(csv_box, text="Clear", command=clear_csv).pack(side=tk.LEFT)

        filt_var.trace_add("write", refresh_list)
        tag_combo.bind("<<ComboboxSelected>>", refresh_list)

        def load_fonts():
            try:
                import tkinter.font as tkfont
                return sorted(set(tkfont.families(self.root)))
            except Exception:
                return []

        def on_loaded(result, err):
            nonlocal installed_fonts
            if not safe_gui():
                return
            if err:
                status.configure(text=f"Font load error: {err}", fg=c["danger"])
                return
            installed_fonts = result or []
            refresh_list()

        ttk.Button(section, text="Apply selected font to Affinity", command=apply_selected).pack(fill=tk.X, pady=(8, 0))

        reload_csv()
        self.run_bg(load_fonts, on_loaded)

    def _apply_font_to_affinity_async(self, family_name):
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root); return
        family_name = (family_name or "").strip()
        if not family_name: return
        self.info_var.set(f"Applying font: {family_name}...")
        def work():
            fam = json.dumps(family_name)
            source = "const family = " + fam + ";\n" + r"""
const { Document } = require('/document.js');
const { StoryDelta } = require('/storydelta.js');
const doc = Document.current;
if (!doc) throw new Error('No active Affinity document found.');
try {
  doc.formatText(StoryDelta.createFamilyName(family));
  console.log(JSON.stringify({ok:true, family}));
} catch(e) {
  console.log(JSON.stringify({ok:false, error:String(e && e.message ? e.message : e), family}));
}
"""
            res = self._execute_source(self.client, source)
            is_error, msg, joined = self._mcp_result_error(res)
            if is_error:
                raise RuntimeError(msg + ("\n" + joined if joined and joined != msg else ""))
            return joined
        def done(result, err):
            if err:
                self.info_var.set(f"Font error: {err}")
                messagebox.showerror("Font", f"Could not apply font:\n{err}", parent=self.root); return
            txt = str(result or "")
            if '"ok":false' in txt.lower() or '"ok": false' in txt.lower():
                self.info_var.set(f"Font apply failed: {family_name}")
                messagebox.showwarning("Font", f"Affinity could not apply font:\n{txt}", parent=self.root)
            else:
                self.info_var.set(f"Font applied: {family_name}")
        self.run_bg(work, done)

    def _render_log_panel(self):
        c = self.colors
        for w in self.tiles_frame.winfo_children():
            w.destroy()
        self._log_text_widget = None

        section = tk.Frame(self.tiles_frame, bg=c["bg"])
        section.grid(row=0, column=0, sticky="nsew")
        self.tiles_frame.grid_columnconfigure(0, weight=1)
        self.tiles_frame.grid_rowconfigure(0, weight=1)
        section.grid_columnconfigure(0, weight=1)
        section.grid_rowconfigure(2, weight=1)

        tk.Label(section, text="Python / launcher log", bg=c["bg"], fg=c["fg"],
                 font=("Segoe UI Semibold", 10), anchor="w").grid(row=0, column=0, sticky="w", pady=(2, 2))
        tk.Label(section, text="Shows console output from this launcher (including MIDI debug messages).",
                 bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8), anchor="w", justify=tk.LEFT).grid(row=1, column=0, sticky="w", pady=(0, 8))

        actions = tk.Frame(section, bg=c["bg"])
        actions.grid(row=1, column=1, sticky="e", pady=(0, 8))

        def _refresh():
            t = getattr(self, "_log_text_widget", None)
            if t is None:
                return
            try:
                if not int(t.winfo_exists()):
                    return
            except Exception:
                return
            try:
                t.configure(state="normal")
                t.delete("1.0", "end")
                if self._log_lines:
                    t.insert("end", "\n".join(self._log_lines[-self._log_max_lines:]) + "\n")
                else:
                    t.insert("end", "(no log lines captured yet)\n")
                t.see("end")
                t.configure(state="disabled")
            except Exception:
                pass

        def _copy():
            txt = "\n".join(getattr(self, "_log_lines", []) or [])
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(txt)
                self.info_var.set("Log copied to clipboard.")
            except Exception:
                self.info_var.set("Could not copy log.")

        def _clear_view():
            self._log_lines = []
            _refresh()
            self.info_var.set("Log view cleared (file log not deleted).")

        def _open_file():
            p = DATA_DIR / "affinity_midi_debug.log"
            try:
                if not p.exists():
                    p.write_text("", encoding="utf-8")
                os.startfile(str(p))  # type: ignore[attr-defined]
            except Exception as e:
                self.info_var.set(f"Could not open log file: {e}")

        make_button(actions, text="Refresh", command=_refresh, bg=c["panel2"], fg=c["fg"], activebackground=c["border"],
                  activeforeground="white", relief="flat", padx=8, pady=3, cursor="hand2").pack(side="left", padx=(0, 4))
        make_button(actions, text="Copy", command=_copy, bg=c["panel2"], fg=c["fg"], activebackground=c["border"],
                  activeforeground="white", relief="flat", padx=8, pady=3, cursor="hand2").pack(side="left", padx=4)
        make_button(actions, text="Clear view", command=_clear_view, bg=c["panel2"], fg=c["fg"], activebackground=c["border"],
                  activeforeground="white", relief="flat", padx=8, pady=3, cursor="hand2").pack(side="left", padx=4)
        make_button(actions, text="Open log file", command=_open_file, bg=c["panel2"], fg=c["fg"], activebackground=c["border"],
                  activeforeground="white", relief="flat", padx=8, pady=3, cursor="hand2").pack(side="left", padx=(4, 0))

        body = tk.Frame(section, bg=c["panel"], highlightthickness=1, highlightbackground=c["border"])
        body.grid(row=2, column=0, columnspan=2, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        text = tk.Text(body, wrap="none", bg=c["surface"], fg=c["fg"], insertbackground=c["fg"],
                       relief="flat", borderwidth=0, highlightthickness=0, font=("Consolas", 9))
        ysb = ttk.Scrollbar(body, orient="vertical", command=text.yview, style="Dark.Vertical.TScrollbar")
        xsb = ttk.Scrollbar(body, orient="horizontal", command=text.xview, style="Dark.Horizontal.TScrollbar")
        text.configure(yscrollcommand=ysb.set, xscrollcommand=xsb.set)
        text.grid(row=0, column=0, sticky="nsew")
        ysb.grid(row=0, column=1, sticky="ns")
        xsb.grid(row=1, column=0, sticky="ew")

        self._log_text_widget = text
        try:
            if self._log_lines:
                text.insert("end", "\n".join(self._log_lines[-self._log_max_lines:]) + "\n")
            else:
                # Seed from MIDI debug log tail if available so the tab is useful immediately.
                hint = "(no console lines captured yet)"
                try:
                    p = DATA_DIR / "affinity_midi_debug.log"
                    if p.exists():
                        tail = p.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
                        if tail:
                            hint += "\n\n--- affinity_midi_debug.log (tail) ---\n" + "\n".join(tail)
                except Exception:
                    pass
                text.insert("end", hint + "\n")
            text.see("end")
            text.configure(state="disabled")
        except Exception:
            pass

        self.info_var.set("Log tab shows launcher console output (py.exe).")

    def _render_midi_panel(self):
        c = self.colors
        for w in self.tiles_frame.winfo_children():
            w.destroy()
        section = tk.Frame(self.tiles_frame, bg=c["bg"])
        section.grid(row=0, column=0, sticky="nsew")
        self.tiles_frame.grid_columnconfigure(0, weight=1)
        tk.Label(section, text="MIDI / Shortcuts (test)", bg=c["bg"], fg=c["fg"], font=("Segoe UI Semibold", 10), anchor="w").pack(fill=tk.X, pady=(2, 2))
        tk.Label(section, text="Map a button to a keyboard shortcut (app-focused) or a MIDI Note/CC. MIDI requires 'mido' + backend.", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8), anchor="w", justify=tk.LEFT, wraplength=220).pack(fill=tk.X, pady=(0, 8))

        dev_box = tk.Frame(section, bg=c["bg"]); dev_box.pack(fill=tk.X, pady=(0, 8))
        tk.Label(dev_box, text="MIDI input:", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8)).pack(anchor="w")
        dev_var = tk.StringVar(value=self.cfg.get("midi_device", ""))
        dev_combo = ttk.Combobox(dev_box, textvariable=dev_var, values=[], state="readonly"); dev_combo.pack(fill=tk.X, pady=(2,2))
        midi_status = tk.Label(dev_box, text="", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8), anchor="w", justify=tk.LEFT, wraplength=220)
        midi_status.pack(fill=tk.X, pady=(2,0))
        self.midi_status_label = midi_status
        def refresh_devices():
            vals = []
            err = None
            ok, backend_or_err = self._ensure_mido_backend()
            if not ok:
                err = backend_or_err
            else:
                try:
                    vals = list(mido.get_input_names())
                except Exception as e:
                    err = f"{e}"
            dev_combo["values"] = vals
            if dev_var.get() and dev_var.get() in vals:
                dev_combo.set(dev_var.get())
            elif vals and not dev_var.get():
                dev_var.set(vals[0])
            if err:
                midi_status.configure(text=f"MIDI unavailable: {err}", fg=c["danger"])
                self.info_var.set(f"MIDI unavailable: {err}")
            elif not vals:
                midi_status.configure(text=f"No MIDI input devices found (backend: {getattr(self,'_mido_backend_name','ok')}).", fg=c["muted"])
            else:
                midi_status.configure(text=f"{len(vals)} MIDI input device(s) found (backend: {getattr(self,'_mido_backend_name','ok')}).", fg=c["muted"])
        def save_device():
            self.cfg["midi_device"] = dev_var.get().strip(); self.save_config(silent=True); self._restart_midi_listener(force=True); self.info_var.set(f"MIDI device set: {self.cfg.get('midi_device','') or '(none)'}")
        dev_btns = tk.Frame(dev_box, bg=c["bg"]); dev_btns.pack(fill=tk.X)
        ttk.Button(dev_btns, text="Refresh", command=refresh_devices).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0,4))
        ttk.Button(dev_btns, text="Use device", command=save_device).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(dev_box, text="Restart MIDI listener", command=lambda: (self._restart_midi_listener(force=True), self.info_var.set(f"MIDI listener restarted ({self.cfg.get('midi_device','') or 'no device'})"))).pack(fill=tk.X, pady=(4,0))

        tk.Label(section, text="Button to map:", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 8)).pack(anchor="w")
        buttons = [b for b in self._all_buttons_flat()
                   if str(b.get("id")) and str(b.get("label") or b.get("name") or "").strip()
                   and str(b.get("label") or b.get("name")).strip().lower() != "empty"
                   and not self._is_empty_button(b)]
        labels = [self._button_label(b) for b in buttons]
        btn_var = tk.StringVar(value=labels[0] if labels else "")
        btn_combo = ttk.Combobox(section, textvariable=btn_var, values=labels, state="readonly"); btn_combo.pack(fill=tk.X, pady=(2, 8))
        if not buttons:
            tk.Label(section, text="No action buttons yet. Create a button in a category first, then map it here.", bg=c["bg"], fg=c["danger"], font=("Segoe UI", 8), anchor="w", justify=tk.LEFT, wraplength=240).pack(fill=tk.X, pady=(0,8))
        def current_button_id():
            idx = btn_combo.current()
            if idx < 0 and labels:
                # combobox can show a value without current() in some cases
                val = btn_var.get()
                if val in labels:
                    idx = labels.index(val)
            if 0 <= idx < len(buttons):
                return str(buttons[idx].get("id"))
            return None

        sh_box = tk.LabelFrame(section, text="Keyboard shortcut", bg=c["bg"], fg=c["fg"], bd=1, relief="groove"); sh_box.pack(fill=tk.X, pady=(0,8))
        sh_var = tk.StringVar(value=""); sh_row = tk.Frame(sh_box, bg=c["bg"]); sh_row.pack(fill=tk.X, padx=6, pady=6)
        ttk.Entry(sh_row, textvariable=sh_var).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(sh_row, text="Capture", command=lambda: (lambda v=self._capture_shortcut(): sh_var.set(v) if v else None)()).pack(side=tk.LEFT, padx=(6,0))
        def assign_shortcut():
            bid=current_button_id(); combo=sh_var.get().strip()
            if not bid:
                self.info_var.set("Select a button to map first.")
                messagebox.showwarning("Shortcut", "Select a button to map first.", parent=self.root)
                return
            if not combo:
                self.info_var.set("Capture or type a shortcut first.")
                messagebox.showwarning("Shortcut", "Capture or type a shortcut first (example: Ctrl+Shift+K).", parent=self.root)
                return
            shortcuts=self.cfg.setdefault("shortcuts", {})
            if not isinstance(shortcuts, dict): shortcuts={}; self.cfg["shortcuts"]=shortcuts
            for k in [k for k,v in shortcuts.items() if str(v)==bid]: shortcuts.pop(k,None)
            for k in [k for k,v in shortcuts.items() if str(k).lower()==combo.lower() and str(v)!=bid]: shortcuts.pop(k,None)
            shortcuts[combo]=bid; self.save_config(silent=True); self._bind_shortcuts(); self.info_var.set(f"Shortcut mapped: {combo}"); render_mappings()
        def clear_shortcut_for_button():
            bid=current_button_id(); shortcuts=self.cfg.get("shortcuts", {})
            if not bid:
                self.info_var.set("Select a button to clear first.")
                return
            if not isinstance(shortcuts, dict): return
            removed=[k for k,v in list(shortcuts.items()) if str(v)==bid]
            for k in removed: shortcuts.pop(k,None)
            self.save_config(silent=True); self._bind_shortcuts(); render_mappings(); self.info_var.set("Shortcut cleared." if removed else "No shortcut mapped for that button.")
        sh_btns=tk.Frame(sh_box,bg=c["bg"]); sh_btns.pack(fill=tk.X,padx=6,pady=(0,6))
        ttk.Button(sh_btns,text="Assign to button",command=assign_shortcut).pack(side=tk.LEFT,fill=tk.X,expand=True,padx=(0,4))
        ttk.Button(sh_btns,text="Clear button shortcut",command=clear_shortcut_for_button).pack(side=tk.LEFT,fill=tk.X,expand=True)

        md_box = tk.LabelFrame(section, text="MIDI mapping", bg=c["bg"], fg=c["fg"], bd=1, relief="groove"); md_box.pack(fill=tk.X, pady=(0,8))
        md_var = tk.StringVar(value=""); md_row = tk.Frame(md_box, bg=c["bg"]); md_row.pack(fill=tk.X, padx=6, pady=6)
        ttk.Entry(md_row, textvariable=md_var).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(md_row, text="Capture", command=lambda: (lambda v=self._capture_midi(): md_var.set(v) if v else None)()).pack(side=tk.LEFT, padx=(6,0))
        def assign_midi():
            bid=current_button_id(); key=md_var.get().strip()
            if not bid:
                self.info_var.set("Select a button to map first.")
                messagebox.showwarning("MIDI", "Select a button to map first.", parent=self.root)
                return
            if not key:
                self.info_var.set("Capture or type a MIDI mapping first.")
                messagebox.showwarning("MIDI", "Capture a MIDI message first (or type e.g. note_on:ch1:note60).", parent=self.root)
                return
            mappings=self.cfg.setdefault("midi_mappings", {})
            if not isinstance(mappings, dict): mappings={}; self.cfg["midi_mappings"]=mappings
            for k in [k for k,v in mappings.items() if str(v)==bid]: mappings.pop(k,None)
            for k in [k for k,v in mappings.items() if str(k).lower()==key.lower() and str(v)!=bid]: mappings.pop(k,None)
            mappings[key]=bid; self.save_config(silent=True); self._restart_midi_listener(); self.info_var.set(f"MIDI mapped: {key}"); render_mappings()
        def clear_midi_for_button():
            bid=current_button_id(); mappings=self.cfg.get("midi_mappings", {})
            if not bid:
                self.info_var.set("Select a button to clear first.")
                return
            if not isinstance(mappings, dict): return
            removed=[k for k,v in list(mappings.items()) if str(v)==bid]
            for k in removed: mappings.pop(k,None)
            self.save_config(silent=True); self._restart_midi_listener(); render_mappings(); self.info_var.set("MIDI mapping cleared." if removed else "No MIDI mapping for that button.")
        md_btns=tk.Frame(md_box,bg=c["bg"]); md_btns.pack(fill=tk.X,padx=6,pady=(0,6))
        ttk.Button(md_btns,text="Assign to button",command=assign_midi).pack(side=tk.LEFT,fill=tk.X,expand=True,padx=(0,4))
        ttk.Button(md_btns,text="Clear button MIDI",command=clear_midi_for_button).pack(side=tk.LEFT,fill=tk.X,expand=True)

        current_box = tk.LabelFrame(section, text="Selected button assignment", bg=c["bg"], fg=c["fg"], bd=1, relief="groove"); current_box.pack(fill=tk.X, pady=(0,8))
        current_shortcut_var = tk.StringVar(value="Shortcut: (none)")
        current_midi_var = tk.StringVar(value="MIDI: (none)")
        tk.Label(current_box, textvariable=current_shortcut_var, bg=c["bg"], fg=c["muted"], anchor="w", justify=tk.LEFT, font=("Segoe UI", 8), wraplength=240).pack(fill=tk.X, padx=6, pady=(6,2))
        tk.Label(current_box, textvariable=current_midi_var, bg=c["bg"], fg=c["muted"], anchor="w", justify=tk.LEFT, font=("Segoe UI", 8), wraplength=240).pack(fill=tk.X, padx=6, pady=(0,6))

        maps_box = tk.LabelFrame(section, text="Current mappings", bg=c["bg"], fg=c["fg"], bd=1, relief="groove"); maps_box.pack(fill=tk.BOTH, expand=True)
        maps_text = tk.Text(maps_box, height=10, bg=c["panel2"], fg=c["fg"], relief="flat", wrap="word"); maps_text.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        def refresh_selected_assignment(*_args):
            bid = current_button_id()
            if not bid:
                current_shortcut_var.set("Shortcut: (select a button)")
                current_midi_var.set("MIDI: (select a button)")
                return
            sc = self._get_shortcut_for_button(bid)
            md = self._get_midi_for_button(bid)
            current_shortcut_var.set(f"Shortcut: {sc or '(none)'}")
            current_midi_var.set(f"MIDI: {md or '(none)'}")
            if not sh_var.get().strip() and sc:
                sh_var.set(sc)
            if not md_var.get().strip() and md:
                md_var.set(md)

        def render_mappings():
            maps_text.configure(state="normal"); maps_text.delete("1.0", tk.END)
            shortcuts = self.cfg.get("shortcuts", {}) if isinstance(self.cfg.get("shortcuts", {}), dict) else {}
            midi_maps = self.cfg.get("midi_mappings", {}) if isinstance(self.cfg.get("midi_mappings", {}), dict) else {}
            lines=[]
            if shortcuts:
                lines.append("[Shortcuts]")
                for k,v in shortcuts.items():
                    b=self._get_button_by_id(str(v)); lines.append(f" {k} -> {(self._button_label(b) if b else v)}")
            if midi_maps:
                if lines: lines.append("")
                lines.append("[MIDI]")
                for k,v in midi_maps.items():
                    b=self._get_button_by_id(str(v)); lines.append(f" {k} -> {(self._button_label(b) if b else v)}")
            if not lines: lines=["No mappings yet."]
            maps_text.insert("1.0", "\n".join(lines)); maps_text.configure(state="disabled")
            refresh_selected_assignment()

        btn_combo.bind("<<ComboboxSelected>>", refresh_selected_assignment)
        refresh_devices(); render_mappings(); refresh_selected_assignment()

    def _render_buttons(self) -> None:
        for w in self.tiles_frame.winfo_children():
            w.destroy()
        self.button_widgets.clear()
        self.category_content_frames.clear()
        self.category_button_ids.clear()

        c = self.colors
        if not self.categories:
            self.categories = [{"name": "default", "expanded": True}]
        names = [str(cat.get("name") or "default") for cat in self.categories]
        special = {STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID, FONTS_TAB_ID, MIDI_TAB_ID, LOG_TAB_ID}
        if self.selected_category not in names and self.selected_category not in special:
            self.selected_category = names[0]
        self._render_category_tabs()

        if self.selected_category == STYLES_TAB_ID:
            self._render_styles_panel()
            return
        if self.selected_category in (TEXT_TAB_ID, CHARACTER_TAB_ID):
            self._render_character_panel()
            return
        if self.selected_category == PARAGRAPH_TAB_ID:
            self._render_paragraph_panel()
            return
        if self.selected_category == TRANSFORM_TAB_ID:
            self._render_transform_panel()
            return
        if self.selected_category == FONTS_TAB_ID:
            self._render_fonts_panel()
            return
        if self.selected_category == MIDI_TAB_ID:
            self._render_midi_panel()
            return
        if self.selected_category == LOG_TAB_ID:
            self._render_log_panel()
            return

        cat_name = self.selected_category
        section = tk.Frame(self.tiles_frame, bg=c["surface"])
        section.grid(row=0, column=0, sticky="ew")
        section.grid_columnconfigure(0, weight=1)
        section.bind("<Button-3>", lambda e, name=cat_name: self._on_background_right_click(e, name))

        header = tk.Frame(section, bg=c["panel"], padx=8, pady=4,
                          highlightbackground=c["border"], highlightthickness=1)
        header.grid(row=0, column=0, sticky="ew")

        tk.Label(header, text=cat_name, bg=c["panel"], fg=c["fg"],
                 font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT, padx=(0, 4))
        count = sum(1 for b in self.buttons_data if (b.get("category") or "default") == cat_name)
        tk.Label(header, text=f"({count})", bg=c["panel"], fg=c["muted"],
                 font=("Segoe UI", 9)).pack(side=tk.LEFT)

        delete_cat = make_button(
            header, text="\u00d7",
            command=lambda name=cat_name: self.delete_category(name),
            bg=c["panel2"], fg=c["danger"], activebackground=c["border"],
            activeforeground="white", relief="flat", bd=0, padx=6, pady=2,
            font=("Segoe UI", 11, "bold"), cursor="hand2"
        )
        delete_cat.pack(side=tk.RIGHT)
        ToolTip(delete_cat, f"Delete category '{cat_name}'", c)

        add_cat = make_button(
            header, text="+", command=self.add_category,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"],
            activeforeground="white", relief="flat", bd=0, padx=6, pady=2,
            font=("Segoe UI", 11, "bold"), cursor="hand2"
        )
        add_cat.pack(side=tk.RIGHT, padx=(0, 4))
        ToolTip(add_cat, "Add a new category", c)

        content = tk.Frame(section, bg=c["surface"])
        content.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        content.grid_columnconfigure(0, weight=1)
        content.bind("<Button-3>", lambda e, name=cat_name: self._on_background_right_click(e, name))
        self.category_content_frames[cat_name] = content

        ids: list[str] = []
        for btn in self.buttons_data:
            if (btn.get("category") or "default") != cat_name:
                continue
            self._create_button_widget(btn, len(ids), content)
            ids.append(btn["id"])
        self.category_button_ids[cat_name] = ids

        if not ids:
            hint = tk.Label(
                content, text="Right-click to add a button to this category.",
                bg=c["surface"], fg=c["muted"], font=("Segoe UI", 9),
                anchor="w", justify=tk.LEFT
            )
            hint.grid(row=0, column=0, padx=12, pady=12, sticky="w")
            hint.bind("<Button-3>", lambda e, name=cat_name: self._on_background_right_click(e, name))

        self._relayout_tiles()

    def _render_styles_panel(self) -> None:
        c = self.colors
        section = tk.Frame(self.tiles_frame, bg=c["surface"])
        section.grid(row=0, column=0, sticky="nsew")
        section.grid_columnconfigure(0, weight=1)
        self.tiles_frame.grid_columnconfigure(0, weight=1)

        header = tk.Frame(section, bg=c["panel"], padx=6, pady=4,
                          highlightbackground=c["border"], highlightthickness=1)
        header.grid(row=0, column=0, sticky="ew")
        tk.Label(header, text="Affinity styles", bg=c["panel"], fg=c["fg"],
                 font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
        refresh = make_button(
            header, text="?", command=lambda: self.fetch_affinity_styles_async(force=True),
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=6, pady=1, font=("Segoe UI Symbol", 10), cursor="hand2"
        )
        refresh.pack(side=tk.RIGHT)
        ToolTip(refresh, "Refresh styles from Affinity", c)

        body = tk.Frame(section, bg=c["surface"])
        body.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        body.grid_columnconfigure(0, weight=1)

        note = ("Note: Affinity scripting can detect only styles used in text. "
                "Include a text frame with the styles you want, then Refresh.")
        tk.Label(body, text=note, bg=c["surface"], fg=c["muted"], font=("Segoe UI", 7),
                 justify=tk.LEFT, wraplength=180, anchor="w").grid(
            row=0, column=0, sticky="w", padx=4, pady=(0, 6)
        )

        if self.client is None:
            tk.Label(body, text="Connect to Affinity, then open this tab to load styles.",
                     bg=c["surface"], fg=c["muted"], font=("Segoe UI", 8), justify=tk.LEFT,
                     wraplength=180, anchor="w").grid(row=1, column=0, sticky="w", padx=4, pady=4)
            return

        if self.styles_loading:
            tk.Label(body, text="Loading styles...",
                     bg=c["surface"], fg=c["muted"], font=("Segoe UI", 9), anchor="w").grid(row=1, column=0, sticky="w", padx=4, pady=4)
            return

        data = self.affinity_styles or {}
        if not data.get("fetched_at"):
            tk.Label(body, text="No styles loaded yet.",
                     bg=c["surface"], fg=c["muted"], font=("Segoe UI", 9), anchor="w").grid(row=1, column=0, sticky="w", padx=4, pady=4)
            btn = make_button(body, text="Load styles", command=self.fetch_affinity_styles_async,
                            bg=c["accent"], fg="white", activebackground=c["accent2"], activeforeground="white",
                            relief="flat", bd=0, padx=8, pady=4, cursor="hand2")
            btn.grid(row=2, column=0, sticky="w", padx=4, pady=(4, 2))
            return

        row = 1
        fetched = data.get("fetched_at")
        tk.Label(body, text=f"Updated {fetched}", bg=c["surface"], fg=c["muted"],
                 font=("Segoe UI", 7), anchor="w").grid(row=row, column=0, sticky="w", padx=4, pady=(0, 4))
        row += 1

        groups = [
            ("paragraph", "Paragraph", data.get("paragraph") or []),
            ("character", "Character", data.get("character") or []),
            ("group", "Group/Other", data.get("group") or []),
        ]
        any_style = False
        for kind, title, names in groups:
            any_style = any_style or bool(names)
            tk.Label(body, text=title, bg=c["surface"], fg=c["fg"],
                     font=("Segoe UI", 8, "bold"), anchor="w").grid(row=row, column=0, sticky="ew", padx=2, pady=(4, 2))
            row += 1
            if not names:
                tk.Label(body, text="(none)", bg=c["surface"], fg=c["muted"],
                         font=("Segoe UI", 8), anchor="w").grid(row=row, column=0, sticky="w", padx=8, pady=(0, 2))
                row += 1
                continue
            for style_name in names:
                b = make_button(
                    body, text=style_name, anchor="w", justify=tk.LEFT,
                    command=lambda k=kind, n=style_name: self.apply_affinity_style_async(k, n),
                    bg=c["panel2"], fg=c["fg"], activebackground=c["accent2"], activeforeground="white",
                    relief="flat", bd=0, padx=6, pady=3, cursor="hand2", font=("Segoe UI", 8)
                )
                b.grid(row=row, column=0, sticky="ew", padx=2, pady=1)
                ToolTip(b, f"Apply {kind} style '{style_name}'", c)
                row += 1

        if not any_style:
            tk.Label(body, text="No named styles found in the active document.",
                     bg=c["surface"], fg=c["muted"], font=("Segoe UI", 8), justify=tk.LEFT,
                     wraplength=180, anchor="w").grid(row=row, column=0, sticky="w", padx=4, pady=6)

    def _relayout_tiles(self) -> None:
        mode = getattr(self, "button_size", "small")
        width = max(120, self.canvas.winfo_width() - 10)
        tile_w = self._tile_size + 20  # padding
        cols = 1 if mode == "small_rows" else max(1, width // tile_w)
        sticky = "ew" if mode == "small_rows" else "n"
        pad_x = 6 if mode == "smaller" else 10
        pad_y = 4 if mode in ("smaller", "small_rows") else 10

        for cat_name, content in self.category_content_frames.items():
            ids = self.category_button_ids.get(cat_name, [])
            for idx, bid in enumerate(ids):
                w = self.button_widgets.get(bid)
                if not w:
                    continue
                w.grid(row=idx // cols, column=idx % cols,
                       padx=pad_x, pady=pad_y, sticky=sticky)
            for col in range(cols + 2):
                try:
                    content.grid_columnconfigure(
                        col, weight=1 if mode == "small_rows" and col == 0 else 0
                    )
                except Exception:
                    pass

    def _load_icon(self, path: str, size: int) -> tk.PhotoImage | None:
        if not path:
            return None
        p = normalize_path(path)
        if not p or not Path(p).exists():
            return None
        key = ("file:" + p.lower(), size)
        if key in self.icon_cache:
            return self.icon_cache[key]
        img = self._photoimage_from_path(p, size)
        if img is not None:
            self.icon_cache[key] = img
        return img

    def _photoimage_from_path(self, path: str, size: int) -> tk.PhotoImage | None:
        img = None
        try:
            img = tk.PhotoImage(file=path)
        except Exception:
            try:
                from PIL import Image, ImageTk  # type: ignore
                pil = Image.open(path).convert("RGBA")
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                pil.thumbnail((size, size), resample)
                return ImageTk.PhotoImage(pil)
            except Exception:
                return None
        try:
            w, h = img.width(), img.height()
            if w > 0 and h > 0:
                factor = max(1, int(max(w / size, h / size)))
                if factor > 1:
                    img = img.subsample(factor, factor)
        except Exception:
            pass
        return img

    def _photoimage_from_bytes(self, raw: bytes, size: int, ext: str = "") -> tk.PhotoImage | None:
        if not raw:
            return None
        # Try PIL first for broad format support.
        try:
            from PIL import Image, ImageTk  # type: ignore
            pil = Image.open(io.BytesIO(raw)).convert("RGBA")
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
            pil.thumbnail((size, size), resample)
            return ImageTk.PhotoImage(pil)
        except Exception:
            pass
        # Tk fallback (PNG/GIF etc. depending on tk build)
        try:
            img = tk.PhotoImage(data=base64.b64encode(raw).decode("ascii"))
            w, h = img.width(), img.height()
            if w > 0 and h > 0:
                factor = max(1, int(max(w / size, h / size)))
                if factor > 1:
                    img = img.subsample(factor, factor)
            return img
        except Exception:
            pass
        # Last resort: write to a temp file and let Tk/PIL load by filename (handles .ico on Windows).
        tmp = None
        try:
            suffix = "." + ("".join(ch for ch in (ext or "").lower() if ch.isalnum())[:10] or "img")
            fd, tmp = tempfile.mkstemp(prefix="asl_icon_", suffix=suffix)
            os.write(fd, raw)
            os.close(fd)
            fd = None
            return self._photoimage_from_path(tmp, size)
        except Exception:
            try:
                if 'fd' in locals() and fd is not None:
                    os.close(fd)
            except Exception:
                pass
            return None
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except Exception:
                    pass

    def _get_button_icon_image(self, btn: dict, size: int) -> tk.PhotoImage | None:
        # Prefer embedded icon data (portable/self-contained). Fall back to legacy path.
        data = str(btn.get("icon_data") or "").strip()
        if data:
            key = ("b64:" + str(hash(data)), size)
            if key in self.icon_cache:
                return self.icon_cache[key]
            raw, _ext = decode_file_b64(data)
            img = self._photoimage_from_bytes(raw, size, _ext)
            if img is not None:
                self.icon_cache[key] = img
                return img
        path = str(btn.get("icon") or "").strip()
        return self._load_icon(path, size)

    def _empty_icon(self, size: int) -> tk.PhotoImage | None:
        """Built-in icon for empty buttons, so every button has an icon."""
        if size in self._empty_icon_cache:
            return self._empty_icon_cache[size]
        try:
            from PIL import Image, ImageDraw, ImageTk  # type: ignore
            img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            draw.rounded_rectangle(
                [2, 2, size - 3, size - 3],
                radius=12,
                fill=(58, 61, 74, 255),
                outline=(90, 95, 115, 255),
                width=2,
            )
            mid = size // 2
            draw.line([(mid - 13, mid), (mid + 13, mid)], fill=(167, 171, 183, 255), width=3)
            draw.line([(mid, mid - 13), (mid, mid + 13)], fill=(167, 171, 183, 255), width=3)
            photo = ImageTk.PhotoImage(img)
        except Exception:
            try:
                photo = tk.PhotoImage(width=size, height=size)
                photo.put("#3a3d4a", to=(0, 0, size - 1, size - 1))
                mid = size // 2
                for y in range(mid - 12, mid + 13):
                    for x in range(mid - 2, mid + 3):
                        photo.put("#a7abb7", to=(x, y))
                for x in range(mid - 12, mid + 13):
                    for y in range(mid - 2, mid + 3):
                        photo.put("#a7abb7", to=(x, y))
            except Exception:
                return None
        self._empty_icon_cache[size] = photo
        return photo

    def _create_button_widget(self, btn: dict, index: int, parent: tk.Widget | None = None) -> None:
        c = self.colors
        bid = btn["id"]
        size = self._tile_size
        frame = tk.Frame(parent or self.tiles_frame, bg=c["surface"])
        self.button_widgets[bid] = frame

        icon = self._get_button_icon_image(btn, size) or self._empty_icon(size)

        # Button is a label/canvas-like button for full control
        # (command handled on release so drag-and-drop can distinguish click vs drag)
        btn_widget = make_button(
            frame,
            width=size,
            height=size,
            bg=c["panel2"],
            activebackground=c["accent2"],
            relief="flat",
            bd=0,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=c["border"],
            highlightcolor=c["accent"],
        )
        compact = getattr(self, "button_size", "small") == "small_rows"
        btn_widget.pack(side=tk.LEFT if compact else tk.TOP)

        if icon is not None:
            btn_widget.configure(image=icon, text="")
            btn_widget.image = icon  # keep ref
            # Make it fill as much as tkinter allows (image dictates size in pixels)
            btn_widget.configure(width=size, height=size)
        else:
            # Fallback if even the built-in icon could not be created.
            btn_widget.configure(text="empty", fg=c["fg"], font=("Segoe UI Semibold", 16))

        name = btn.get("label") or ((Path(btn.get("script") or "").stem) if btn.get("script") else "empty")
        if compact:
            name_lbl = tk.Label(frame, text=name, bg=c["surface"], fg=c["muted"],
                                font=("Segoe UI", 10), anchor="w", justify=tk.LEFT,
                                wraplength=420)
            name_lbl.pack(side=tk.LEFT, padx=(8, 0), fill=tk.X, expand=True)
        else:
            name_lbl = tk.Label(frame, text=name, bg=c["surface"], fg=c["muted"],
                                font=("Segoe UI", 9), wraplength=size + 16, justify=tk.CENTER)
            name_lbl.pack(side=tk.TOP, pady=(6, 0))

        # Bind right-click menu
        for w in (frame, btn_widget, name_lbl):
            w.bind("<Button-3>", lambda e, b=btn: self._show_button_menu(e, b))
        # Drag & drop reorder (left mouse)
        for w in (frame, btn_widget, name_lbl):
            w.bind("<ButtonPress-1>", lambda e, bid=bid: self._on_button_press(e, bid))
            w.bind("<B1-Motion>", lambda e, bid=bid: self._on_button_drag(e, bid))
            w.bind("<ButtonRelease-1>", lambda e, bid=bid: self._on_button_release(e, bid))
        # Tooltip-ish via status
        for w in (btn_widget, name_lbl):
            w.bind("<Enter>", lambda e, b=btn: self.info_var.set("Drag to reorder. Right-click for setup." if (b.get("source") or b.get("script")) else "Empty: click to set up. Drag to reorder."))
            w.bind("<Leave>", lambda e: self.info_var.set("Ready"))

    def _on_background_right_click(self, event, category: str | None = None) -> None:
        # Show menu to add a button to the category that was clicked.
        cat = category or self.selected_category or (self.categories[0]["name"] if self.categories else "default")
        if cat in (STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID):
            cat = self.categories[0]["name"] if self.categories else "default"
        menu = tk.Menu(self.root, tearoff=0, bg=self.colors["panel2"], fg=self.colors["fg"],
                       activebackground=self.colors["accent"], activeforeground="white")
        menu.add_command(label=f"Add button to '{cat}'",
                         command=lambda: self.add_button(cat))
        if self.buttons_data:
            menu.add_separator()
            menu.add_command(label="Save configuration as...", command=self.save_config_as)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # ---------------- Drag & drop reorder ----------------
    def _on_button_press(self, event, btn_id: str) -> None:
        # Only allow reorder inside normal category views (not Styles/Character/Paragraph/Transform panels).
        if self.selected_category in (STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID):
            self._drag_btn_id = None
            return
        self._drag_btn_id = btn_id
        self._drag_start_root = (int(event.x_root), int(event.y_root))
        self._drag_active = False
        self._drag_moved = False
        self._drag_hover_btn_id = None

    def _on_button_drag(self, event, btn_id: str) -> None:
        if self._drag_btn_id != btn_id or self._drag_start_root is None:
            return
        dx = abs(int(event.x_root) - self._drag_start_root[0])
        dy = abs(int(event.y_root) - self._drag_start_root[1])
        if not self._drag_active:
            if dx < 6 and dy < 6:
                return
            self._drag_active = True
            self._drag_moved = True
            w = self.button_widgets.get(btn_id)
            if w is not None:
                try:
                    w.configure(highlightbackground=self.colors["accent"], highlightthickness=2)
                except Exception:
                    pass
            self.info_var.set("Drop to reorder button...")
        # Highlight drop target
        target = self._button_at_root(int(event.x_root), int(event.y_root), exclude_id=btn_id)
        if target != self._drag_hover_btn_id:
            self._clear_drag_hover()
            self._drag_hover_btn_id = target
            if target:
                tw = self.button_widgets.get(target)
                if tw is not None:
                    try:
                        tw.configure(highlightbackground=self.colors["accent2"], highlightthickness=2)
                    except Exception:
                        pass

    def _button_at_root(self, x_root: int, y_root: int, exclude_id: str | None = None) -> str | None:
        for bid, w in self.button_widgets.items():
            if bid == exclude_id:
                continue
            try:
                if not w.winfo_ismapped():
                    continue
                x1 = w.winfo_rootx(); y1 = w.winfo_rooty()
                x2 = x1 + w.winfo_width(); y2 = y1 + w.winfo_height()
            except Exception:
                continue
            if x1 <= x_root <= x2 and y1 <= y_root <= y2:
                return bid
        return None

    def _clear_drag_hover(self) -> None:
        if not self._drag_hover_btn_id:
            return
        w = self.button_widgets.get(self._drag_hover_btn_id)
        if w is not None:
            try:
                w.configure(highlightbackground=self.colors["border"], highlightthickness=1)
            except Exception:
                pass
        self._drag_hover_btn_id = None

    def _on_button_release(self, event, btn_id: str) -> None:
        if self._drag_btn_id != btn_id:
            return
        was_drag = self._drag_active
        moved = self._drag_moved
        target = self._button_at_root(int(event.x_root), int(event.y_root), exclude_id=btn_id) if moved else None
        # reset visuals
        self._clear_drag_hover()
        w = self.button_widgets.get(btn_id)
        if w is not None:
            try:
                w.configure(highlightbackground=self.colors["border"], highlightthickness=1)
            except Exception:
                pass
        self._drag_btn_id = None
        self._drag_start_root = None
        self._drag_active = False
        self._drag_moved = False

        if was_drag and target and target != btn_id:
            self._reorder_button(btn_id, target)
            return
        if not was_drag:
            # Treat as click (manual, so we can distinguish from drag)
            btn = next((b for b in self.buttons_data if b.get("id") == btn_id), None)
            if btn is not None:
                self.run_script_for_button(btn)

    def _reorder_button(self, src_id: str, target_id: str) -> None:
        ids = [str(b.get("id")) for b in self.buttons_data]
        if src_id not in ids or target_id not in ids:
            return
        src = next((b for b in self.buttons_data if b.get("id") == src_id), None)
        if src is None:
            return
        # Move within the same category (selected category) by placing before target.
        # Keep category membership unchanged.
        src_cat = str(src.get("category") or "default")
        target = next((b for b in self.buttons_data if b.get("id") == target_id), None)
        if target is None:
            return
        target_cat = str(target.get("category") or "default")
        # If dragged across categories, adopt target's category.
        if src_cat != target_cat:
            src["category"] = target_cat
        # Rebuild list with src removed then inserted before target.
        remaining = [b for b in self.buttons_data if b.get("id") != src_id]
        new_list = []
        inserted = False
        for b in remaining:
            if not inserted and b.get("id") == target_id:
                new_list.append(src)
                inserted = True
            new_list.append(b)
        if not inserted:
            new_list.append(src)
        self.buttons_data = new_list
        self._render_buttons()
        self._auto_save()
        self.info_var.set("Button order updated.")

    def _show_button_menu(self, event, btn: dict) -> None:
        c = self.colors
        menu = tk.Menu(self.root, tearoff=0, bg=c["panel2"], fg=c["fg"],
                       activebackground=c["accent"], activeforeground="white")
        menu.add_command(label="Run", command=lambda b=btn: self.run_script_for_button(b))
        menu.add_separator()
        menu.add_command(label="Set up...", command=lambda b=btn: self.open_button_setup(b["id"]))
        menu.add_command(label="Duplicate", command=lambda b=btn: self.duplicate_button(b["id"]))

        cat_var = tk.StringVar(value=btn.get("category") or "default")
        cat_menu = tk.Menu(menu, tearoff=0, bg=c["panel2"], fg=c["fg"],
                           activebackground=c["accent"], activeforeground="white")
        for cat in self.categories:
            name = str(cat.get("name") or "default")
            cat_menu.add_radiobutton(
                label=name, variable=cat_var, value=name,
                command=lambda n=name, b=btn: self.move_button_to_category(b["id"], n)
            )
        menu.add_cascade(label="Move to category", menu=cat_menu)

        menu.add_separator()
        menu.add_command(label="Remove", command=lambda b=btn: self.remove_button(b["id"]))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # ---------------- Categories ----------------
    def ensure_category(self, name: str, expanded: bool = True) -> str:
        name = (name or "").strip() or "default"
        for cat in self.categories:
            if cat.get("name") == name:
                if expanded:
                    cat["expanded"] = True
                return name
        self.categories.append({"name": name, "expanded": expanded})
        return name

    def toggle_category(self, name: str) -> None:
        # Categories are now shown as tabs; keep this method for compatibility.
        self.select_category(name)

    def add_category(self) -> None:
        name = simpledialog.askstring(
            "New category", "Category name:", parent=self.root
        )
        if name is None:
            return
        name = name.strip()
        if not name:
            return
        if any(cat.get("name") == name for cat in self.categories):
            messagebox.showinfo("New category", f"Category '{name}' already exists.", parent=self.root)
            return
        self.ensure_category(name, expanded=True)
        self._ensure_empty_button(name)
        self.selected_category = name
        self._render_buttons()
        self._auto_save()
        self.info_var.set(f"Added category: {name}")

    def delete_category(self, name: str) -> None:
        if len(self.categories) <= 1:
            messagebox.showinfo("Delete category", "At least one category must remain.", parent=self.root)
            return
        if not messagebox.askyesno(
            "Delete category",
            f"Delete category '{name}'?\n\nIts buttons will be moved to the first remaining category.",
            parent=self.root,
        ):
            return
        remaining = [cat for cat in self.categories if cat.get("name") != name]
        if not remaining:
            remaining = [{"name": "default", "expanded": True}]
        target = str(remaining[0].get("name") or "default")
        for btn in self.buttons_data:
            if (btn.get("category") or "default") == name:
                btn["category"] = target
        self.categories = remaining
        if self.selected_category == name:
            self.selected_category = str(remaining[0].get("name") or "default")
        self._render_buttons()
        self._auto_save()
        self.info_var.set(f"Deleted category: {name}")

    def move_button_to_category(self, btn_id: str, category: str) -> None:
        btn = next((b for b in self.buttons_data if b["id"] == btn_id), None)
        if not btn:
            return
        cat = self.ensure_category(category, expanded=True)
        btn["category"] = cat
        self.selected_category = cat
        self._render_buttons()
        self._auto_save()
        self.info_var.set(f"Moved button to: {cat}")

    def add_button(self, category: str | None = None) -> None:
        chosen = category or self.selected_category
        if chosen in (STYLES_TAB_ID, TEXT_TAB_ID, CHARACTER_TAB_ID, PARAGRAPH_TAB_ID, TRANSFORM_TAB_ID):
            chosen = self.categories[0]["name"] if self.categories else "default"
        cat = self.ensure_category(chosen or (self.categories[0]["name"] if self.categories else "default"))
        # Reuse existing empty placeholder if present; otherwise create one.
        btn = next((b for b in self.buttons_data if (b.get("category") or "default") == cat and self._is_empty_button(b)), None)
        if btn is None:
            btn = {"id": uuid.uuid4().hex[:10], "label": "empty", "script": "", "source": "", "icon": "", "icon_data": "", "category": cat}
            self.buttons_data.append(btn)
        self.selected_category = cat
        self._ensure_empty_button(cat)
        self._render_buttons()
        self.open_button_setup(btn["id"])

    def duplicate_button(self, btn_id: str) -> None:
        for i, b in enumerate(self.buttons_data):
            if b["id"] == btn_id:
                nb = dict(b)
                nb["id"] = uuid.uuid4().hex[:10]
                nb["label"] = (b.get("label") or "Script") + " copy"
                self.buttons_data.insert(i + 1, nb)
                self._render_buttons()
                return

    def remove_button(self, btn_id: str) -> None:
        btn = next((b for b in self.buttons_data if b["id"] == btn_id), None)
        if not btn:
            return
        name = btn.get("label") or Path(btn.get("script") or "button").stem
        if not messagebox.askyesno("Remove button", f"Remove '{name}' from the launcher?", parent=self.root):
            return
        self.buttons_data = [b for b in self.buttons_data if b["id"] != btn_id]
        # Keep an empty placeholder available.
        self._ensure_empty_button(btn.get("category") or (self.categories[0].get("name") if self.categories else "default"))
        self._render_buttons()
        self._auto_save()

    def run_script_for_button(self, btn: dict) -> None:
        script = (btn.get("script") or "").strip()
        source = (btn.get("source") or "")
        label = btn.get("label") or (Path(script).stem if script else "button")
        if not source.strip():
            # Backward compat: old configs stored only a file path.
            if script:
                p = Path(script)
                if p.exists():
                    try:
                        source = p.read_text(encoding="utf-8")
                    except Exception:
                        source = p.read_text(encoding="utf-8", errors="replace")
                else:
                    messagebox.showerror("Run script", f"No embedded code and script file not found:\n{script}", parent=self.root)
                    return
            else:
                bid = btn.get("id")
                if bid:
                    self.open_button_setup(str(bid))
                return
        self.run_source_async(source, label=label)

    # ---------------- Button setup window ----------------
    def open_button_setup(self, btn_id: str) -> None:
        btn = next((b for b in self.buttons_data if b["id"] == btn_id), None)
        if not btn:
            return
        ButtonSetupWindow(self, btn)

    # ---------------- Auto-save & close ----------------
    def _auto_save(self) -> None:
        # Auto-save to current config path (best effort).
        try:
            self._save_config_file(self.config_path, silent=True)
        except Exception:
            pass

    def _apply_startup_geometry(self) -> None:
        try:
            data = load_json(self.config_path) if self.config_path.exists() else {}
            geom = data.get("geometry") if isinstance(data, dict) else None
            if geom:
                self._apply_geometry(str(geom))
        except Exception:
            pass
        # Allow a moment for geometry to settle before tracking/saving.
        self.root.after(200, lambda: setattr(self, "_startup_complete", True))

    def on_close(self) -> None:
        self._on_close()

    def _safe_geometry(self) -> str:
        try:
            st = str(self.root.state())
            if st in ("withdrawn", "iconic"):
                return getattr(self, "_last_good_geometry", "") or ""
            self.root.update_idletasks()
            g = self.root.geometry()
            import re
            m = re.match(r"^(\d+)x(\d+)([+-]-?\d+)?([+-]-?\d+)?$", str(g).strip())
            if not m:
                return getattr(self, "_last_good_geometry", "") or ""
            w, h = int(m.group(1)), int(m.group(2))
            if w < 100 or h < 100:
                return getattr(self, "_last_good_geometry", "") or ""
            # Only remember normal-window geometry (maximized/zoomed handled less reliably).
            if st == "normal":
                self._last_good_geometry = g
                return g
            return getattr(self, "_last_good_geometry", "") or g
        except Exception:
            return getattr(self, "_last_good_geometry", "") or ""

    def _apply_geometry(self, geom: str) -> None:
        try:
            if not geom or not isinstance(geom, str):
                return
            import re
            m = re.match(r"^(\d+)x(\d+)([+-]-?\d+)?([+-]-?\d+)?$", geom.strip())
            if not m:
                return
            w = max(260, int(m.group(1)))
            h = max(160, int(m.group(2)))
            x = m.group(3) or ""
            y = m.group(4) or ""
            g = f"{w}x{h}{x}{y}"
            self.root.geometry(g)
            self._last_good_geometry = g
        except Exception:
            pass

    def _on_root_configure(self, event=None) -> None:
        if event is not None and getattr(event, "widget", None) is not self.root:
            return
        # Track last good normal geometry as early as possible.
        try:
            if str(self.root.state()) == "normal":
                g = self.root.geometry()
                import re
                m = re.match(r"^(\d+)x(\d+)([+-]-?\d+)?([+-]-?\d+)?$", str(g).strip())
                if m and int(m.group(1)) >= 100 and int(m.group(2)) >= 100:
                    self._last_good_geometry = g
        except Exception:
            pass
        if not getattr(self, "_startup_complete", False):
            return
        try:
            if getattr(self, "_geom_save_after", None):
                self.root.after_cancel(self._geom_save_after)
        except Exception:
            pass
        try:
            self._geom_save_after = self.root.after(500, self._save_geometry_only)
        except Exception:
            self._geom_save_after = None

    def _save_geometry_only(self) -> None:
        self._geom_save_after = None
        try:
            # Only persist when we have a sane normal geometry.
            geom = self._safe_geometry()
            if not geom:
                return
            self._save_config_file(self.config_path)
        except Exception:
            pass

    def _on_close(self) -> None:
        try:
            if getattr(self, "_geom_save_after", None):
                self.root.after_cancel(self._geom_save_after)
        except Exception:
            pass
        try:
            if getattr(self, "_midi_stop", None):
                self._midi_stop.set()
        except Exception:
            pass
        try:
            self._save_config_file(self.config_path)
        except Exception:
            pass
        self.disconnect()
        try:
            self.root.destroy()
        except Exception:
            pass
        # Fallback: ensure process exits even if a MIDI backend thread lingers.
        try:
            import os, threading
            t = threading.Timer(0.25, lambda: os._exit(0))
            t.daemon = True
            t.start()
        except Exception:
            pass
class ButtonSetupWindow:
    def __init__(self, app: LauncherApp, btn: dict):
        self.app = app
        self.btn = btn
        self.result = None
        self.icon_preview_img = None
        self.editor_dirty = False
        self._suspend_modified = False
        # Internal/portable data (saved into config on Save Action)
        self.icon_data = str(btn.get("icon_data") or "")
        self._icon_data_cleared = False
        # Legacy migration: if old config had only an external icon path, import it internally for preview/save.
        if not self.icon_data:
            legacy_icon = str(btn.get("icon") or "").strip()
            if legacy_icon and Path(legacy_icon).exists():
                data = encode_file_b64(legacy_icon)
                if data:
                    self.icon_data = data

        c = app.colors
        self.win = tk.Toplevel(app.root)
        self.win.title("Button setup")
        # Fit the setup window to the visible screen so action buttons remain visible.
        screen_w = self.win.winfo_screenwidth()
        screen_h = self.win.winfo_screenheight()
        width = max(680, min(940, screen_w - 40))
        height = max(560, min(760, screen_h - 100))
        self.win.geometry(f"{width}x{height}")
        self.win.minsize(640, 520)
        self.win.update_idletasks()
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 2)
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.win.configure(bg=c["bg"])
        self.win.transient(app.root)
        if app.always_on_top:
            try:
                self.win.attributes("-topmost", True)
            except tk.TclError:
                pass
        self.win.grab_set()

        # Vars
        self.name_var = tk.StringVar(value=btn.get("label") or "")
        self.category_var = tk.StringVar(value=btn.get("category") or "default")

        # Layout
        outer = tk.Frame(self.win, bg=c["bg"], padx=14, pady=14)
        outer.pack(fill=tk.BOTH, expand=True)

        tk.Label(outer, text="Button setup", bg=c["bg"], fg=c["fg"], font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(outer, text="Set name, icon, and script code. Everything is saved inside the button action.", bg=c["bg"], fg=c["muted"],
                 font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 12))

        form = tk.Frame(outer, bg=c["panel"], padx=12, pady=12, highlightbackground=c["border"], highlightthickness=1)
        form.pack(fill=tk.X)

        def label(row, text):
            tk.Label(form, text=text, bg=c["panel"], fg=c["muted"], font=("Segoe UI", 9)).grid(row=row, column=0, sticky="w", pady=6)

        def entry(row, var, width=50):
            e = tk.Entry(form, textvariable=var, bg=c["panel2"], fg=c["fg"], insertbackground=c["fg"],
                         relief="flat", highlightthickness=1, highlightbackground=c["border"], highlightcolor=c["accent"])
            e.grid(row=row, column=1, sticky="we", pady=6, padx=(10, 8))
            return e

        label(0, "Button name")
        entry(0, self.name_var)

        label(1, "Category")
        category_combo = ttk.Combobox(
            form, textvariable=self.category_var,
            values=[str(cat.get("name") or "default") for cat in app.categories],
            width=48
        )
        category_combo.grid(row=1, column=1, sticky="we", pady=6, padx=(10, 8))

        label(2, "Icon")
        icon_row = tk.Frame(form, bg=c["panel"])
        icon_row.grid(row=2, column=1, columnspan=2, sticky="w", pady=6, padx=(10, 0))
        make_button(icon_row, text="Browse...", command=self.browse_icon, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.LEFT)
        make_button(icon_row, text="Clear", command=self.clear_icon, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(6,0))
        self.icon_state_label = tk.Label(icon_row, text="", bg=c["panel"], fg=c["muted"], font=("Segoe UI", 8))
        self.icon_state_label.pack(side=tk.LEFT, padx=(10, 0))

        # Icon preview
        preview_row = tk.Frame(form, bg=c["panel"])
        preview_row.grid(row=3, column=1, sticky="w", pady=(2, 0), padx=(10, 0))
        tk.Label(preview_row, text="Preview:", bg=c["panel"], fg=c["muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.preview_label = tk.Label(preview_row, text="(no icon)", bg=c["panel2"], fg=c["muted"], width=6, height=3,
                                      relief="flat", highlightthickness=1, highlightbackground=c["border"])
        self.preview_label.pack(side=tk.LEFT, padx=(8, 0))

        # Shortcut / MIDI assignment (shown in setup)
        label(4, "Shortcut")
        sh_row = tk.Frame(form, bg=c["panel"])
        sh_row.grid(row=4, column=1, columnspan=2, sticky="we", pady=6, padx=(10, 0))
        self.shortcut_var = tk.StringVar(value=self.app._get_shortcut_for_button(self.btn.get("id")))
        self.shortcut_entry = tk.Entry(sh_row, textvariable=self.shortcut_var, bg=c["panel2"], fg=c["fg"], insertbackground=c["fg"],
                                       relief="flat", highlightthickness=1, highlightbackground=c["border"], highlightcolor=c["accent"], width=28)
        self.shortcut_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        make_button(sh_row, text="Capture", command=self.capture_shortcut_for_button, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(6,0))
        make_button(sh_row, text="Clear", command=lambda: self.shortcut_var.set(""), bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(6,0))

        label(5, "MIDI")
        md_row = tk.Frame(form, bg=c["panel"])
        md_row.grid(row=5, column=1, columnspan=2, sticky="we", pady=6, padx=(10, 0))
        self.midi_var = tk.StringVar(value=self.app._get_midi_for_button(self.btn.get("id")))
        self.midi_entry = tk.Entry(md_row, textvariable=self.midi_var, bg=c["panel2"], fg=c["fg"], insertbackground=c["fg"],
                                   relief="flat", highlightthickness=1, highlightbackground=c["border"], highlightcolor=c["accent"], width=28)
        self.midi_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        make_button(md_row, text="Capture", command=self.capture_midi_for_button, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(6,0))
        make_button(md_row, text="Clear", command=lambda: self.midi_var.set(""), bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=8, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(6,0))

        self.mapping_hint = tk.Label(form, text="Assigned shortcut/MIDI triggers this button. Save Action applies mapping changes.", bg=c["panel"], fg=c["muted"], font=("Segoe UI", 8), justify=tk.LEFT, wraplength=520)
        self.mapping_hint.grid(row=6, column=1, sticky="w", pady=(0, 2), padx=(10, 0))

        form.columnconfigure(1, weight=1)

        # Bottom actions (pack first so Save Action is always visible)
        bottom = tk.Frame(outer, bg=c["bg"])
        bottom.pack(side=tk.BOTTOM, fill=tk.X, pady=(12, 0))
        make_button(bottom, text="Cancel", command=self.cancel, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=14, pady=6, cursor="hand2").pack(side=tk.RIGHT)
        self.save_action_button = make_button(bottom, text="Save Action", command=self.ok, bg=c["accent"], fg="white",
                  activebackground=c["accent2"], activeforeground="white", relief="flat", padx=16, pady=6, cursor="hand2")
        self.save_action_button.pack(side=tk.RIGHT, padx=(0, 8))

        # Editor area
        editor_wrap = tk.Frame(outer, bg=c["bg"])
        editor_wrap.pack(fill=tk.BOTH, expand=True, pady=(12, 0))

        editor_bar = tk.Frame(editor_wrap, bg=c["bg"])
        editor_bar.pack(fill=tk.X, pady=(0, 6))
        tk.Label(editor_bar, text="Script code", bg=c["bg"], fg=c["fg"], font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT)
        self.editor_status = tk.Label(editor_bar, text="", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 9))
        self.editor_status.pack(side=tk.LEFT, padx=(10, 0))

        make_button(editor_bar, text="Load from file...", command=self.browse_script, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.RIGHT)
        make_button(editor_bar, text="Paste", command=self.paste_code, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.RIGHT, padx=(0, 6))

        editor_frame = tk.Frame(editor_wrap, bg=c["surface"], highlightbackground=c["border"], highlightthickness=1)
        editor_frame.pack(fill=tk.BOTH, expand=True)

        self.editor = tk.Text(editor_frame, wrap=tk.NONE, undo=True, height=14,
                              bg="#14151a", fg="#e6e6e6",
                              insertbackground="#ffffff", selectbackground="#3a6fd6",
                              relief="flat", padx=8, pady=8, font=("Consolas", 10))
        yscroll = ttk.Scrollbar(editor_frame, orient=tk.VERTICAL, command=self.editor.yview)
        xscroll = ttk.Scrollbar(editor_frame, orient=tk.HORIZONTAL, command=self.editor.xview)
        self.editor.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        self.editor.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        xscroll.grid(row=1, column=0, sticky="ew")
        editor_frame.rowconfigure(0, weight=1)
        editor_frame.columnconfigure(0, weight=1)

        # Bindings
        self.editor.bind("<<Modified>>", self._on_modified)
        self.win.protocol("WM_DELETE_WINDOW", self.cancel)

        # Initial load
        self.update_icon_preview()
        self.load_code_from_script()

    def _on_modified(self, _event=None):
        if self._suspend_modified:
            try:
                self.editor.edit_modified(False)
            except Exception:
                pass
            return
        if self.editor.edit_modified():
            self.editor_dirty = True
            self._update_editor_status()
            try:
                self.editor.edit_modified(False)
            except Exception:
                pass

    def _update_editor_status(self):
        star = " *unsaved" if self.editor_dirty else ""
        self.editor_status.configure(text=f"Embedded code (saved with the action){star}")

    def _set_editor_text(self, text: str, mark_clean: bool = True):
        self._suspend_modified = True
        try:
            self.editor.delete("1.0", tk.END)
            self.editor.insert("1.0", text)
            self.editor.edit_modified(False)
        finally:
            self._suspend_modified = False
        self.editor_dirty = not mark_clean
        self._update_editor_status()

    def browse_script(self):
        path = filedialog.askopenfilename(title="Load script file", filetypes=SCRIPT_EXTENSIONS)
        if not path:
            return
        if self.editor.get("1.0", "end-1c").strip() and self.editor_dirty:
            if not messagebox.askyesno("Replace code", "Replace the current editor code with the selected file?", parent=self.win):
                return
        elif self.editor.get("1.0", "end-1c").strip():
            # Even if not "dirty" flag, confirm replacement to avoid accidental overwrite.
            if not messagebox.askyesno("Replace code", "Replace the current editor code with the selected file?", parent=self.win):
                return
        path = normalize_path(path)
        if not self.name_var.get().strip():
            self.name_var.set(Path(path).stem)
        self.load_code_from_file(path)

    def paste_code(self):
        try:
            text = self.win.clipboard_get()
        except Exception:
            text = ""
        if not text:
            messagebox.showinfo("Paste", "Clipboard is empty or does not contain text.", parent=self.win)
            return
        try:
            # Replace selection if any; otherwise insert at cursor.
            try:
                self.editor.delete("sel.first", "sel.last")
            except Exception:
                pass
            self.editor.insert("insert", text)
        except Exception:
            self._set_editor_text(text, mark_clean=False)
            return
        self.editor_dirty = True
        self._update_editor_status()

    def capture_shortcut_for_button(self):
        try:
            try:
                self.win.grab_release()
            except Exception:
                pass
            self.win.update_idletasks()
            v = self.app._capture_shortcut(parent=self.win)
        except Exception as e:
            try:
                self.win.grab_set()
            except Exception:
                pass
            messagebox.showerror("Shortcut", f"Could not capture shortcut:\n{e}", parent=self.win)
            return
        finally:
            try:
                self.win.grab_set()
                self.win.lift()
                self.win.focus_force()
            except Exception:
                pass
        if v:
            self.shortcut_var.set(v)

    def capture_midi_for_button(self):
        try:
            try:
                self.app.info_var.set("Listening for MIDI capture... (press a Note/CC)")
            except Exception:
                pass
            # Release modal grab so the capture dialog can take focus/show reliably.
            try:
                self.win.grab_release()
            except Exception:
                pass
            self.win.update_idletasks()
            v = self.app._capture_midi(parent=self.win)
        except Exception as e:
            try:
                self.win.grab_set()
            except Exception:
                pass
            messagebox.showerror("MIDI", f"Could not capture MIDI:\n{e}", parent=self.win)
            return
        finally:
            try:
                self.win.grab_set()
                self.win.lift()
                self.win.focus_force()
            except Exception:
                pass
        if v:
            self.midi_var.set(v)
            try:
                self.app.info_var.set(f"MIDI captured: {v}")
            except Exception:
                pass
        else:
            try:
                self.app.info_var.set("MIDI capture cancelled/no message.")
            except Exception:
                pass

    def browse_icon(self):
        path = filedialog.askopenfilename(title="Select icon", filetypes=ICON_EXTENSIONS)
        if not path:
            return
        path = normalize_path(path)
        data = encode_file_b64(path)
        if not data:
            messagebox.showerror("Icon", f"Could not read icon file:\n{path}", parent=self.win)
            return
        self.icon_data = data
        self._icon_data_cleared = False
        self.update_icon_preview()

    def clear_icon(self):
        self.icon_data = ""
        self._icon_data_cleared = True
        self.update_icon_preview()

    def update_icon_preview(self):
        img = None
        if self.icon_data:
            raw, _ext = decode_file_b64(self.icon_data)
            img = self.app._photoimage_from_bytes(raw, 64, _ext)
            if hasattr(self, "icon_state_label"):
                self.icon_state_label.configure(text="(embedded)")
        else:
            if hasattr(self, "icon_state_label"):
                self.icon_state_label.configure(text="")
        if img is None:
            self.preview_label.configure(image="", text="(no icon)", width=6, height=3)
            self.preview_label.image = None
            return
        self.preview_label.configure(image=img, text="", width=img.width(), height=img.height())
        self.preview_label.image = img

    def load_code_from_file(self, path: str):
        p = Path(path)
        if not p.exists():
            messagebox.showerror("Load script", f"Script file not found:\n{path}", parent=self.win)
            return
        try:
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = p.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            messagebox.showerror("Load script", f"Could not read file:\n{e}", parent=self.win)
            return
        # Load code only; no file reference is stored.
        self._set_editor_text(text, mark_clean=False)
        self._update_editor_status()

    def load_code_from_script(self):
        # Load initial code from embedded source; fallback to legacy external path for old configs.
        source = str(self.btn.get("source") or "")
        if source.strip():
            self._set_editor_text(source, mark_clean=True)
            return
        legacy_path = str(self.btn.get("script") or "").strip()
        if legacy_path and Path(legacy_path).exists():
            try:
                text = Path(legacy_path).read_text(encoding="utf-8")
            except Exception:
                try:
                    text = Path(legacy_path).read_text(encoding="utf-8", errors="replace")
                except Exception:
                    text = ""
            # Imported for editing; user must Save Action to embed.
            self._set_editor_text(text, mark_clean=False)
            return
        self._set_editor_text("", mark_clean=True)

    def confirm_discard_if_dirty(self) -> bool:
        if not self.editor_dirty:
            return True
        return messagebox.askyesno("Unsaved code", "Discard unsaved code changes?", parent=self.win)

    def ok(self):
        # Save action: embed code + icon data into the button config (no external dependency required).
        source = self.editor.get("1.0", "end-1c")
        name = self.name_var.get().strip() or "empty"
        self.btn["label"] = name
        self.btn["category"] = self.app.ensure_category(
            self.category_var.get().strip() or "default", expanded=True
        )
        # No external references.
        self.btn["script"] = ""
        self.btn["source"] = source
        # Embed icon
        if self._icon_data_cleared or not self.icon_data:
            self.btn["icon_data"] = ""
            self.btn["icon"] = ""
        else:
            self.btn["icon_data"] = self.icon_data
            self.btn["icon"] = ""

        # clear embedded icon cache entries
        for k in list(self.app.icon_cache.keys()):
            if isinstance(k, tuple) and len(k) == 2 and isinstance(k[0], str) and k[0].startswith("b64:"):
                del self.app.icon_cache[k]

        # Save shortcut/MIDI mappings from setup fields
        bid = str(self.btn.get("id"))
        if hasattr(self, "shortcut_var"):
            self.app._set_button_shortcut(bid, self.shortcut_var.get().strip())
        if hasattr(self, "midi_var"):
            self.app._set_button_midi_mapping(bid, self.midi_var.get().strip())
        self.app._bind_shortcuts()
        # Don't force-restart listener (can race/release port). Mappings are read live.
        self.app._restart_midi_listener(force=False)
        try:
            nmap = len(self.app.cfg.get("midi_mappings", {}) or {}) if isinstance(self.app.cfg.get("midi_mappings", {}), dict) else 0
            dev = str(self.app.cfg.get("midi_device", "") or "")
            self.app.info_var.set(f"Saved. MIDI mappings: {nmap}. Device: {dev or '(none)'}")
            if hasattr(self.app, "midi_status_label"):
                self.app.midi_status_label.configure(text=f"Mappings saved ({nmap}). Listening: {dev or '(no device)'}", fg=self.app.colors["muted"])
        except Exception:
            pass

        # Always keep an empty placeholder button below for adding the next action.
        self.app._ensure_empty_button(self.btn.get("category") or "default")
        self.app._render_buttons()
        self.app._auto_save()
        self.win.destroy()

    def cancel(self):
        if not self.confirm_discard_if_dirty():
            return
        self.win.destroy()


def main() -> int:
    root = tk.Tk()
    try:
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
    except Exception:
        pass
    app = LauncherApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

