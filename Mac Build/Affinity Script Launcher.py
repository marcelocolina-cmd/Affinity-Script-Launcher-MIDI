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

import json
import os
import queue
import subprocess
import sys
import threading
import traceback
import uuid
from pathlib import Path
from typing import Any

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

HERE = Path(__file__).resolve().parent
IS_FROZEN = bool(getattr(sys, "frozen", False))
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", HERE)) if IS_FROZEN else HERE
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else HERE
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

APP_TITLE = "Affinity Script Launcher"
DEFAULT_CONFIG_NAME = "affinity_script_launcher_config.json"
EMPTY_BUTTON_COUNT = 8
BUTTON_SIZE_LABELS = {"big": "Big", "small": "Small", "small_rows": "Small rows"}
BUTTON_TILE_SIZES = {"big": 200, "small": 96, "small_rows": 64}
SCRIPT_EXTENSIONS = [("Script files", "*.js *.jsx *.mjs *.ts"), ("JavaScript", "*.js"), ("All files", "*.*")]
ICON_EXTENSIONS = [("Image files", "*.png *.ico *.gif *.bmp"), ("PNG", "*.png"), ("ICO", "*.ico"), ("All files", "*.*")]
ICON_CONNECT = "⚡"
ICON_SETTINGS = "⚙"
ICON_FLOAT = "📌"
ICON_SIZE = "▦"
ICON_SAVE = "💾"
ICON_LOAD = "📂"
ICON_FONT = ("Segoe UI Symbol", 13)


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
        self.icon_cache: dict[tuple[str, int], tk.PhotoImage] = {}
        self._empty_icon_cache: dict[int, tk.PhotoImage] = {}
        self.button_widgets: dict[str, tk.Widget] = {}
        self._tile_size = BUTTON_TILE_SIZES["small"]
        self.categories: list[dict] = [{"name": "default", "expanded": True}]
        self.category_content_frames: dict[str, tk.Frame] = {}
        self.category_button_ids: dict[str, list[str]] = {}
        self.button_size = "small"
        self.button_size_var = tk.StringVar(value="small")

        self.status_var = tk.StringVar(value="Disconnected")
        self.always_on_top = False

        self._apply_style()
        self._build_ui()
        self._load_config_file(self.config_path, silent=True)
        self._render_buttons()
        self.root.after(100, self._poll_worker_queue)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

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
        top = tk.Frame(self.root, bg=c["panel"], padx=10, pady=8)
        top.pack(fill=tk.X)

        # Icon-only toolbar buttons with hover tips keep the window narrow
        # enough for a single button per row.
        self.connect_btn = tk.Button(
            top, text=ICON_CONNECT, command=self.toggle_connect,
            bg=c["accent"], fg="white", activebackground=c["accent2"], activeforeground="white",
            relief="flat", bd=0, padx=7, pady=4, font=ICON_FONT, cursor="hand2"
        )
        self.connect_btn.pack(side=tk.LEFT)
        self.connect_tip = ToolTip(self.connect_btn, "Connect to Affinity", c)

        self.settings_btn = tk.Button(
            top, text=ICON_SETTINGS, command=self.open_connect_settings,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=7, pady=4, font=ICON_FONT, cursor="hand2"
        )
        self.settings_btn.pack(side=tk.LEFT, padx=(4, 4))
        ToolTip(self.settings_btn, "Settings", c)

        self.float_btn = tk.Button(
            top, text=ICON_FLOAT, command=self.toggle_float,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=7, pady=4, font=ICON_FONT, cursor="hand2"
        )
        self.float_btn.pack(side=tk.LEFT, padx=(0, 4))
        self.float_tip = ToolTip(self.float_btn, "Float above other windows", c)

        self.size_btn = tk.Menubutton(
            top, text=ICON_SIZE,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=7, pady=4, font=ICON_FONT, cursor="hand2"
        )
        self.size_menu = tk.Menu(
            self.size_btn, tearoff=0, bg=c["panel2"], fg=c["fg"],
            activebackground=c["accent"], activeforeground="white", selectcolor=c["accent2"]
        )
        for _text, _mode in (
            ("Big", "big"),
            ("Small", "small"),
            ("Small rows", "small_rows"),
        ):
            self.size_menu.add_radiobutton(
                label=_text, variable=self.button_size_var, value=_mode,
                command=lambda m=_mode: self.set_button_size(m)
            )
        self.size_btn.configure(menu=self.size_menu)
        self.size_btn.pack(side=tk.LEFT, padx=(0, 8))
        self.size_tip = ToolTip(self.size_btn, "Button size: Small", c)

        sep = tk.Frame(top, bg=c["border"], width=1)
        sep.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))

        self.save_btn = tk.Button(
            top, text=ICON_SAVE, command=self.save_config_as,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=7, pady=4, font=ICON_FONT, cursor="hand2"
        )
        self.save_btn.pack(side=tk.LEFT)
        ToolTip(self.save_btn, "Save configuration as...", c)

        self.load_btn = tk.Button(
            top, text=ICON_LOAD, command=self.load_config_dialog,
            bg=c["panel2"], fg=c["fg"], activebackground=c["border"], activeforeground="white",
            relief="flat", bd=0, padx=7, pady=4, font=ICON_FONT, cursor="hand2"
        )
        self.load_btn.pack(side=tk.LEFT, padx=(4, 0))
        ToolTip(self.load_btn, "Load configuration", c)

        # Main area
        body = tk.Frame(self.root, bg=c["bg"], padx=10, pady=10)
        body.pack(fill=tk.BOTH, expand=True)

        # Scrollable canvas for buttons
        canvas_wrap = tk.Frame(body, bg=c["surface"], highlightbackground=c["border"], highlightthickness=1)
        canvas_wrap.pack(fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(canvas_wrap, bg=c["surface"], highlightthickness=0, bd=0)
        self.vscroll = ttk.Scrollbar(canvas_wrap, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vscroll.set)
        self.vscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.tiles_frame = tk.Frame(self.canvas, bg=c["surface"])
        self.canvas_window = self.canvas.create_window((0, 0), window=self.tiles_frame, anchor="nw")

        self.tiles_frame.bind("<Configure>", self._on_tiles_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Button-3>", self._on_background_right_click)
        self.tiles_frame.bind("<Button-3>", self._on_background_right_click)

        # Hint label shown when empty
        self.hint_label = tk.Label(
            self.tiles_frame,
            text="Right-click here to add a script button.\nLeft-click a button to run it.",
            bg=c["surface"], fg=c["muted"], font=("Segoe UI", 11), justify=tk.CENTER, pady=40
        )

        # Bottom hint
        bottom = tk.Frame(self.root, bg=c["panel"], padx=10, pady=4)
        bottom.pack(fill=tk.X)
        self.info_var = tk.StringVar(value="Ready")
        tk.Label(bottom, textvariable=self.info_var, bg=c["panel"], fg=c["muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.status_dot = tk.Label(bottom, text="●", bg=c["panel"], fg=c["danger"], font=("Segoe UI", 11))
        self.status_dot.pack(side=tk.RIGHT)
        self.status_label = tk.Label(bottom, textvariable=self.status_var, bg=c["panel"], fg=c["muted"], font=("Segoe UI", 9))
        self.status_label.pack(side=tk.RIGHT, padx=(0, 6))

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
            self.root.minsize(260 if mode == "big" else 220, 240)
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
            self.status_dot.configure(fg=c["ok"])
            self.connect_btn.configure(bg=c["panel2"], fg=c["ok"],
                                       activebackground=c["border"], activeforeground=c["ok"])
            if hasattr(self, "connect_tip"):
                self.connect_tip.configure("Disconnect from Affinity")
        elif ok is False:
            self.status_dot.configure(fg=c["danger"])
            self.connect_btn.configure(bg=c["accent"], fg="white",
                                       activebackground=c["accent2"], activeforeground="white")
            if hasattr(self, "connect_tip"):
                self.connect_tip.configure("Connect to Affinity")
        else:
            # transitional
            self.status_dot.configure(fg="#e0c36a")
        self.info_var.set(msg)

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
                    "icon": "",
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
                "icon": str(b.get("icon") or ""),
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
                if name and name not in seen:
                    cats.append({"name": name, "expanded": expanded})
                    seen.add(name)
        for b in self.buttons_data:
            name = b.get("category") or "default"
            if name not in seen:
                cats.append({"name": name, "expanded": True})
                seen.add(name)
        if "default" not in seen:
            cats.insert(0, {"name": "default", "expanded": True})
            seen.add("default")
        cats.sort(key=lambda c: (c["name"] != "default", c["name"].lower()))
        self.categories = cats
        self.config_path = path
        if not silent:
            self.info_var.set(f"Loaded: {path.name}")
        self._render_buttons()

    def _save_config_file(self, path: Path) -> None:
        data = {
            "version": 1,
            "host": self.host,
            "port": int(self.port),
            "sse_path": self.sse_path,
            "always_on_top": bool(self.always_on_top),
            "button_size": self.button_size,
            "categories": self.categories,
            "buttons": self.buttons_data,
        }
        save_json(path, data)
        self.config_path = path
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

    def connect_async(self) -> None:
        if self.client is not None:
            self.set_status("Connected", True)
            return
        host, port, sse_path = self.host, int(self.port), self.sse_path
        self.set_status(f"Connecting to {host}:{port}{sse_path} ...", None)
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
            self.set_status(f"Connected: {name}", True)

            # Read preamble/docs in background (required by Affinity MCP before execute_script).
            def preamble_work():
                return self._read_preamble(client)

            def preamble_done(res2, err2):
                if err2:
                    self.info_var.set("Connected (preamble not confirmed; will retry on run)")
                else:
                    self.info_var.set("Connected (ready)")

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

        tk.Button(btns, text="Cancel", command=win.destroy, bg=self.colors["panel2"], fg=self.colors["fg"],
                  relief="flat", padx=12, pady=6).pack(side=tk.LEFT, padx=(0, 8))
        tk.Button(btns, text="Save", command=save, bg=self.colors["accent"], fg="white",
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
    def run_script_async(self, script_path: str, label: str = "") -> None:
        if self.client is None:
            messagebox.showwarning("Not connected", "Connect to Affinity first.", parent=self.root)
            return
        script_path = normalize_path(script_path)
        if not script_path or not Path(script_path).exists():
            messagebox.showerror("Run script", f"Script file not found:\n{script_path}", parent=self.root)
            return
        name = label or Path(script_path).name
        self.info_var.set(f"Running: {name} ...")

        def work():
            source = Path(script_path).read_text(encoding="utf-8")
            # pick tool
            tools_res = self.client.request("tools/list", {})
            tools = ((tools_res.get("result") or {}).get("tools") or []) if isinstance(tools_res, dict) else []
            tool = None
            for t in tools:
                if t.get("name") == "execute_script":
                    tool = t
                    break
            if tool is None:
                # fallback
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

            res = self.client.request("tools/call", {"name": tool["name"], "arguments": args}, timeout=300)

            # preamble gate retry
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
            preamble_note = None
            if is_preamble_error(res):
                preamble_note = self._read_preamble(self.client)
                res = self.client.request("tools/call", {"name": tool["name"], "arguments": args}, timeout=300)
            return tool["name"], preamble_note, res

        def done(result, err):
            if err:
                self.info_var.set(f"Error: {err}")
                messagebox.showerror("Run script", f"Could not run script:\n{err}", parent=self.root)
                return
            tool_name, preamble_note, res = result
            # Determine error
            is_error = False
            error_text = ""
            if isinstance(res, dict) and res.get("error"):
                is_error = True
                error_text = str(res.get("error"))
            result_obj = res.get("result") if isinstance(res, dict) else None
            if isinstance(result_obj, dict) and result_obj.get("isError"):
                is_error = True
            texts = []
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
            if is_error:
                msg = error_text or "Script reported an error."
                self.info_var.set(f"Error: {msg[:120]}")
                messagebox.showerror("Run script", f"{name}:\n\n{msg}\n\n{joined[:1500]}", parent=self.root)
            else:
                self.info_var.set(f"Ran: {name}")

        self.run_bg(work, done)

    # ---------------- Buttons rendering ----------------
    def _render_buttons(self) -> None:
        for w in self.tiles_frame.winfo_children():
            w.destroy()
        self.button_widgets.clear()
        self.category_content_frames.clear()
        self.category_button_ids.clear()

        c = self.colors
        if not self.categories:
            self.categories = [{"name": "default", "expanded": True}]

        for row_idx, cat in enumerate(self.categories):
            cat_name = str(cat.get("name") or "default")
            cat["name"] = cat_name
            expanded = bool(cat.get("expanded", True))

            section = tk.Frame(self.tiles_frame, bg=c["surface"])
            section.grid(row=row_idx, column=0, sticky="ew", pady=(0, 10))
            section.grid_columnconfigure(0, weight=1)
            section.bind(
                "<Button-3>",
                lambda e, name=cat_name: self._on_background_right_click(e, name),
            )

            header = tk.Frame(
                section, bg=c["panel"], padx=8, pady=4,
                highlightbackground=c["border"], highlightthickness=1
            )
            header.grid(row=0, column=0, sticky="ew")

            toggle = tk.Button(
                header, text=("\u25be" if expanded else "\u25b8"),
                command=lambda name=cat_name: self.toggle_category(name),
                bg=c["panel2"], fg=c["fg"], activebackground=c["border"],
                activeforeground="white", relief="flat", bd=0, padx=6, pady=2,
                font=("Segoe UI Symbol", 10), cursor="hand2", width=2
            )
            toggle.pack(side=tk.LEFT)
            ToolTip(toggle, "Collapse category" if expanded else "Expand category", c)

            tk.Label(header, text=cat_name, bg=c["panel"], fg=c["fg"],
                     font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT, padx=(6, 4))
            count = sum(1 for b in self.buttons_data
                        if (b.get("category") or "default") == cat_name)
            tk.Label(header, text=f"({count})", bg=c["panel"], fg=c["muted"],
                     font=("Segoe UI", 9)).pack(side=tk.LEFT)

            delete_cat = tk.Button(
                header, text="\u00d7",
                command=lambda name=cat_name: self.delete_category(name),
                bg=c["panel2"], fg=c["danger"], activebackground=c["border"],
                activeforeground="white", relief="flat", bd=0, padx=6, pady=2,
                font=("Segoe UI", 11, "bold"), cursor="hand2"
            )
            delete_cat.pack(side=tk.RIGHT)
            ToolTip(delete_cat, f"Delete category '{cat_name}'", c)

            add_cat = tk.Button(
                header, text="+", command=self.add_category,
                bg=c["panel2"], fg=c["fg"], activebackground=c["border"],
                activeforeground="white", relief="flat", bd=0, padx=6, pady=2,
                font=("Segoe UI", 11, "bold"), cursor="hand2"
            )
            add_cat.pack(side=tk.RIGHT, padx=(0, 4))
            ToolTip(add_cat, "Add a new category", c)

            for w in header.winfo_children():
                w.bind(
                    "<Button-3>",
                    lambda e, name=cat_name: self._on_background_right_click(e, name),
                )

            if not expanded:
                continue

            content = tk.Frame(section, bg=c["surface"])
            content.grid(row=1, column=0, sticky="ew", pady=(4, 0))
            content.grid_columnconfigure(0, weight=1)
            content.bind(
                "<Button-3>",
                lambda e, name=cat_name: self._on_background_right_click(e, name),
            )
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
                hint.bind(
                    "<Button-3>",
                    lambda e, name=cat_name: self._on_background_right_click(e, name),
                )

        self._relayout_tiles()

    def _relayout_tiles(self) -> None:
        mode = getattr(self, "button_size", "small")
        width = max(120, self.canvas.winfo_width() - 10)
        tile_w = self._tile_size + 20  # padding
        cols = 1 if mode == "small_rows" else max(1, width // tile_w)
        sticky = "ew" if mode == "small_rows" else "n"

        for cat_name, content in self.category_content_frames.items():
            ids = self.category_button_ids.get(cat_name, [])
            for idx, bid in enumerate(ids):
                w = self.button_widgets.get(bid)
                if not w:
                    continue
                w.grid(row=idx // cols, column=idx % cols,
                       padx=10, pady=(6 if mode == "small_rows" else 10), sticky=sticky)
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
        key = (p.lower(), size)
        if key in self.icon_cache:
            return self.icon_cache[key]
        img = None
        ext = Path(p).suffix.lower()
        try:
            img = tk.PhotoImage(file=p)
        except Exception:
            # try Pillow if present
            try:
                from PIL import Image, ImageTk  # type: ignore
                pil = Image.open(p).convert("RGBA")
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
                pil.thumbnail((size, size), resample)
                img = ImageTk.PhotoImage(pil)
                self.icon_cache[key] = img
                return img
            except Exception:
                return None
        # subsample to fit
        try:
            w, h = img.width(), img.height()
            if w > 0 and h > 0:
                factor = max(1, int(max(w / size, h / size)))
                if factor > 1:
                    img = img.subsample(factor, factor)
        except Exception:
            pass
        self.icon_cache[key] = img
        return img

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

        icon_path = btn.get("icon") or ""
        icon = self._load_icon(icon_path, size) or self._empty_icon(size)

        # Button is a label/canvas-like button for full control
        btn_widget = tk.Button(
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
            command=lambda b=btn: self.run_script_for_button(b),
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
        # Tooltip-ish via status
        for w in (btn_widget, name_lbl):
            w.bind("<Enter>", lambda e, b=btn: self.info_var.set(b.get("script") or "No script assigned"))
            w.bind("<Leave>", lambda e: self.info_var.set("Ready"))

    def _on_background_right_click(self, event, category: str | None = None) -> None:
        # Show menu to add a button to the category that was clicked.
        cat = category or (self.categories[0]["name"] if self.categories else "default")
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
        for cat in self.categories:
            if cat.get("name") == name:
                cat["expanded"] = not bool(cat.get("expanded", True))
                self._render_buttons()
                self._auto_save()
                return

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
        self._render_buttons()
        self._auto_save()
        self.info_var.set(f"Deleted category: {name}")

    def move_button_to_category(self, btn_id: str, category: str) -> None:
        btn = next((b for b in self.buttons_data if b["id"] == btn_id), None)
        if not btn:
            return
        cat = self.ensure_category(category, expanded=True)
        btn["category"] = cat
        self._render_buttons()
        self._auto_save()
        self.info_var.set(f"Moved button to: {cat}")

    def add_button(self, category: str | None = None) -> None:
        cat = self.ensure_category(category or (self.categories[0]["name"] if self.categories else "default"))
        btn = {"id": uuid.uuid4().hex[:10], "label": "empty", "script": "", "icon": "", "category": cat}
        self.buttons_data.append(btn)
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
        self._render_buttons()

    def run_script_for_button(self, btn: dict) -> None:
        script = btn.get("script") or ""
        if not script:
            # Empty button: open setup directly for convenience.
            bid = btn.get("id")
            if bid:
                self.open_button_setup(str(bid))
            return
        self.run_script_async(script, label=btn.get("label") or Path(script).stem)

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
            self._save_config_file(self.config_path)
        except Exception:
            pass

    def on_close(self) -> None:
        try:
            self._save_config_file(self.config_path)
        except Exception:
            pass
        self.disconnect()
        self.root.destroy()
class ButtonSetupWindow:
    def __init__(self, app: LauncherApp, btn: dict):
        self.app = app
        self.btn = btn
        self.result = None
        self.icon_preview_img = None
        self.editor_dirty = False
        self._suspend_modified = False

        c = app.colors
        self.win = tk.Toplevel(app.root)
        self.win.title("Button setup")
        # Fit the setup window to the visible screen so the action buttons are
        # never pushed below the desktop edge on first open.
        screen_w = self.win.winfo_screenwidth()
        screen_h = self.win.winfo_screenheight()
        width = max(560, min(900, screen_w - 40))
        height = max(420, min(640, screen_h - 120))
        self.win.geometry(f"{width}x{height}")
        self.win.minsize(min(700, width), min(520, height))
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
        self.script_var = tk.StringVar(value=btn.get("script") or "")
        self.icon_var = tk.StringVar(value=btn.get("icon") or "")

        # Layout
        outer = tk.Frame(self.win, bg=c["bg"], padx=14, pady=14)
        outer.pack(fill=tk.BOTH, expand=True)

        tk.Label(outer, text="Button setup", bg=c["bg"], fg=c["fg"], font=("Segoe UI", 13, "bold")).pack(anchor="w")
        tk.Label(outer, text="Choose the script, icon, and edit the script code.", bg=c["bg"], fg=c["muted"],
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

        def btn_small(row, text, cmd):
            b = tk.Button(form, text=text, command=cmd, bg=c["panel2"], fg=c["fg"],
                          activebackground=c["border"], activeforeground="white",
                          relief="flat", padx=10, pady=4, cursor="hand2")
            b.grid(row=row, column=2, sticky="w", pady=6, padx=(0, 4))
            return b

        label(0, "Button name")
        entry(0, self.name_var)

        label(1, "Category")
        category_combo = ttk.Combobox(
            form, textvariable=self.category_var,
            values=[str(cat.get("name") or "default") for cat in app.categories],
            width=48
        )
        category_combo.grid(row=1, column=1, sticky="we", pady=6, padx=(10, 8))

        label(2, "Script file")
        entry(2, self.script_var)
        script_btns = tk.Frame(form, bg=c["panel"])
        script_btns.grid(row=2, column=2, sticky="w")
        tk.Button(script_btns, text="Browse...", command=self.browse_script, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.LEFT)
        tk.Button(script_btns, text="New", command=self.new_script, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(6,0))

        label(3, "Icon (.png/.ico)")
        entry(3, self.icon_var)
        icon_btns = tk.Frame(form, bg=c["panel"])
        icon_btns.grid(row=3, column=2, sticky="w")
        tk.Button(icon_btns, text="Browse...", command=self.browse_icon, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.LEFT)
        tk.Button(icon_btns, text="Clear", command=self.clear_icon, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.LEFT, padx=(6,0))

        form.columnconfigure(1, weight=1)

        # Icon preview
        preview_row = tk.Frame(form, bg=c["panel"])
        preview_row.grid(row=4, column=1, sticky="w", pady=(4, 0), padx=(10, 0))
        tk.Label(preview_row, text="Preview:", bg=c["panel"], fg=c["muted"], font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.preview_label = tk.Label(preview_row, text="(no icon)", bg=c["panel2"], fg=c["muted"], width=6, height=3,
                                      relief="flat", highlightthickness=1, highlightbackground=c["border"])
        self.preview_label.pack(side=tk.LEFT, padx=(8, 0))

        # Editor area
        editor_wrap = tk.Frame(outer, bg=c["bg"])
        editor_wrap.pack(fill=tk.BOTH, expand=True, pady=(12, 0))

        editor_bar = tk.Frame(editor_wrap, bg=c["bg"])
        editor_bar.pack(fill=tk.X, pady=(0, 6))
        tk.Label(editor_bar, text="Script code", bg=c["bg"], fg=c["fg"], font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT)
        self.editor_status = tk.Label(editor_bar, text="", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 9))
        self.editor_status.pack(side=tk.LEFT, padx=(10, 0))

        tk.Button(editor_bar, text="Reload", command=self.reload_code, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.RIGHT)
        tk.Button(editor_bar, text="Save As...", command=self.save_code_as, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=10, pady=4, cursor="hand2").pack(side=tk.RIGHT, padx=(0, 6))
        tk.Button(editor_bar, text="Save Code", command=self.save_code, bg=c["panel2"], fg=c["fg"],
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

        # Bottom actions
        bottom = tk.Frame(outer, bg=c["bg"])
        bottom.pack(side=tk.BOTTOM, fill=tk.X, pady=(12, 0))
        tk.Button(bottom, text="Cancel", command=self.cancel, bg=c["panel2"], fg=c["fg"],
                  activebackground=c["border"], activeforeground="white", relief="flat", padx=14, pady=6, cursor="hand2").pack(side=tk.RIGHT)
        self.save_action_button = tk.Button(bottom, text="Save Action", command=self.ok, bg=c["accent"], fg="white",
                  activebackground=c["accent2"], activeforeground="white", relief="flat", padx=16, pady=6, cursor="hand2")
        self.save_action_button.pack(side=tk.RIGHT, padx=(0, 8))

        # Bindings
        self.editor.bind("<<Modified>>", self._on_modified)
        self.script_var.trace_add("write", lambda *_: self._on_script_changed())
        self.icon_var.trace_add("write", lambda *_: self.update_icon_preview())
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
        path = self.script_var.get().strip()
        name = Path(path).name if path else "(no file)"
        star = " *" if self.editor_dirty else ""
        self.editor_status.configure(text=f"{name}{star}")

    def _set_editor_text(self, text: str):
        self._suspend_modified = True
        try:
            self.editor.delete("1.0", tk.END)
            self.editor.insert("1.0", text)
            self.editor.edit_modified(False)
        finally:
            self._suspend_modified = False
        self.editor_dirty = False
        self._update_editor_status()

    def _on_script_changed(self):
        # Don't auto-load if dirty? just update status
        self._update_editor_status()

    def browse_script(self):
        path = filedialog.askopenfilename(title="Select script", filetypes=SCRIPT_EXTENSIONS)
        if not path:
            return
        self.script_var.set(normalize_path(path))
        if not self.name_var.get().strip():
            self.name_var.set(Path(path).stem)
        if self.confirm_discard_if_dirty():
            self.load_code_from_script()

    def new_script(self):
        path = filedialog.asksaveasfilename(title="Create new script", defaultextension=".js", filetypes=SCRIPT_EXTENSIONS)
        if not path:
            return
        path = normalize_path(path)
        if not Path(path).exists():
            Path(path).write_text("// New Affinity script\n", encoding="utf-8")
        self.script_var.set(path)
        if not self.name_var.get().strip():
            self.name_var.set(Path(path).stem)
        if self.confirm_discard_if_dirty():
            self.load_code_from_script()

    def browse_icon(self):
        path = filedialog.askopenfilename(title="Select icon", filetypes=ICON_EXTENSIONS)
        if not path:
            return
        self.icon_var.set(normalize_path(path))

    def clear_icon(self):
        self.icon_var.set("")

    def update_icon_preview(self):
        path = self.icon_var.get().strip()
        if not path or not Path(path).exists():
            self.preview_label.configure(image="", text="(no icon)", width=6, height=3)
            self.preview_label.image = None
            return
        img = self.app._load_icon(path, 64)
        if img is None:
            self.preview_label.configure(image="", text="(icon)", width=6, height=3)
            self.preview_label.image = None
            return
        self.preview_label.configure(image=img, text="", width=img.width(), height=img.height())
        self.preview_label.image = img

    def load_code_from_script(self):
        path = self.script_var.get().strip()
        if not path:
            self._set_editor_text("")
            self._update_editor_status()
            return
        p = Path(path)
        if not p.exists():
            self._set_editor_text(f"// Script file not found:\n// {path}\n")
            return
        try:
            try:
                text = p.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = p.read_text(encoding="utf-8", errors="replace")
        except Exception as e:
            self._set_editor_text(f"// Could not read file:\n// {e}\n")
            return
        self._set_editor_text(text)

    def reload_code(self):
        if self.editor_dirty and not messagebox.askyesno("Reload", "Discard unsaved code changes and reload from disk?", parent=self.win):
            return
        self.load_code_from_script()

    def confirm_discard_if_dirty(self) -> bool:
        if not self.editor_dirty:
            return True
        res = messagebox.askyesnocancel("Unsaved code", "Save code changes before continuing?", parent=self.win)
        if res is None:
            return False
        if res is True:
            return self.save_code()
        return True

    def save_code(self) -> bool:
        path = self.script_var.get().strip()
        if not path:
            return self.save_code_as()
        return self._write_code(Path(path))

    def save_code_as(self) -> bool:
        initial = self.script_var.get().strip() or str(DATA_DIR / "new-script.js")
        path = filedialog.asksaveasfilename(
            title="Save script as",
            initialdir=str(Path(initial).parent),
            initialfile=Path(initial).name,
            defaultextension=".js",
            filetypes=SCRIPT_EXTENSIONS,
        )
        if not path:
            return False
        path = normalize_path(path)
        ok = self._write_code(Path(path))
        if ok:
            self.script_var.set(path)
            if not self.name_var.get().strip():
                self.name_var.set(Path(path).stem)
        return ok

    def _write_code(self, path: Path) -> bool:
        try:
            text = self.editor.get("1.0", "end-1c")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except Exception as e:
            messagebox.showerror("Save", f"Could not save script:\n{e}", parent=self.win)
            return False
        self.editor_dirty = False
        self._update_editor_status()
        self.app.info_var.set(f"Saved: {path.name}")
        return True

    def ok(self):
        if self.editor_dirty:
            res = messagebox.askyesnocancel("Unsaved code", "Save code changes before closing?", parent=self.win)
            if res is None:
                return
            if res is True:
                if not self.save_code():
                    return
        # Apply to button
        self.btn["label"] = self.name_var.get().strip() or (Path(self.script_var.get().strip()).stem if self.script_var.get().strip() else "empty")
        self.btn["script"] = normalize_path(self.script_var.get().strip())
        self.btn["icon"] = normalize_path(self.icon_var.get().strip())
        self.btn["category"] = self.app.ensure_category(
            self.category_var.get().strip() or "default", expanded=True
        )
        # clear icon cache for this icon so preview refreshes
        icon = self.btn["icon"]
        if icon:
            for k in list(self.app.icon_cache.keys()):
                if k[0] == icon.lower():
                    del self.app.icon_cache[k]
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
