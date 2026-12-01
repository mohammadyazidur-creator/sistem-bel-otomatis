"""Bel Sekolah Pro - aplikasi desktop (Python, CustomTkinter, pygame)."""
from collections import deque
import datetime
import json
import math
import os
import struct
import sys
import threading
import time
import traceback
import wave
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

import customtkinter as ctk

try:
    import pygame
except Exception:
    pygame = None
HAS_AUDIO = False

APP_NAME = "BelSekolahPro"
DATA_DIR = Path.home() / ".bel_sekolah_pro"
DATA_FILE = DATA_DIR / "data.json"
LOG_FILE = DATA_DIR / "log.txt"
BELL_WAV = DATA_DIR / "bell.wav"
BREAK_WAV = DATA_DIR / "break.wav"
RETURN_WAV = DATA_DIR / "return.wav"
SIREN_WAV = DATA_DIR / "siren.wav"
DATA_VERSION = 2
SOUND_KEYS = ("Masuk", "Istirahat", "MBG", "Pulang", "Darurat")
LEGACY_SEED = {
    ("07:00", "Bel Masuk", "Masuk"),
    ("09:30", "Istirahat", "Istirahat"),
    ("10:00", "Masuk Kembali", "Masuk"),
    ("12:30", "Bel Pulang", "Pulang"),
}
DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
AUDIO_EXT = (".mp3", ".wav", ".ogg", ".flac", ".m4a")
PRESETS = {
    "Senin (Upacara)": [
        ("07:00", "Upacara Bendera"),
        ("07:45", "Jam Pelajaran 1"),
        ("09:15", "Istirahat 1"),
        ("09:30", "Masuk Kembali"),
        ("11:45", "Istirahat 2"),
        ("12:15", "Masuk Kembali"),
        ("14:00", "Bel Pulang"),
    ],
    "Selasa-Kamis (Normal)": [
        ("07:00", "Bel Masuk"),
        ("09:30", "Istirahat 1"),
        ("09:45", "Masuk Kembali"),
        ("12:00", "Istirahat 2"),
        ("12:30", "Masuk Kembali"),
        ("14:00", "Bel Pulang"),
    ],
    "Jumat (Pendek)": [
        ("07:00", "Bel Masuk"),
        ("09:00", "Istirahat"),
        ("09:15", "Masuk Kembali"),
        ("11:30", "Bel Pulang"),
    ],
    "Sabtu (Ekskul)": [
        ("07:00", "Bel Masuk"),
        ("09:00", "Istirahat"),
        ("09:15", "Masuk Kembali"),
        ("12:00", "Bel Pulang"),
    ],
}


C = dict(bg="#f0f4f8", panel="#ffffff", panel2="#e8f0fe", line="#d0e0f0",
         tab="#e8f0fe", tab_on="#3b82f6", cyan="#3b82f6", amber="#f59e0b",
         pink="#ec4899", red="#ef4444", green="#10b981", text="#1e293b",
         mute="#64748b")


def _write_wav(path, samples, rate=22050):
    """Write 16-bit mono PCM samples to a WAV file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))


def ensure_default_wavs():
    """Create default bell.wav, break.wav, return.wav and siren.wav if missing."""
    rate = 22050
    if not BELL_WAV.exists() or BELL_WAV.stat().st_size == 0:
        samples = []
        for freq, dur in ((880, 0.35), (660, 0.35), (880, 0.55)):
            n = int(rate * dur)
            for i in range(n):
                t = i / rate
                env = min(1.0, t / 0.015) * math.exp(-3.5 * t)
                val = 0.55 * env * math.sin(2 * math.pi * freq * t)
                samples.append(max(-32767, min(32767, int(val * 32767))))
        _write_wav(BELL_WAV, samples, rate)
    if not BREAK_WAV.exists() or BREAK_WAV.stat().st_size == 0:
        samples = []
        for freq, dur in ((600, 0.4), (500, 0.4), (600, 0.6)):
            n = int(rate * dur)
            for i in range(n):
                t = i / rate
                env = min(1.0, t / 0.015) * math.exp(-3.0 * t)
                val = 0.5 * env * math.sin(2 * math.pi * freq * t)
                samples.append(max(-32767, min(32767, int(val * 32767))))
        _write_wav(BREAK_WAV, samples, rate)
    if not RETURN_WAV.exists() or RETURN_WAV.stat().st_size == 0:
        samples = []
        for freq, dur in ((1000, 0.25), (1200, 0.25), (1000, 0.4)):
            n = int(rate * dur)
            for i in range(n):
                t = i / rate
                env = min(1.0, t / 0.015) * math.exp(-3.5 * t)
                val = 0.5 * env * math.sin(2 * math.pi * freq * t)
                samples.append(max(-32767, min(32767, int(val * 32767))))
        _write_wav(RETURN_WAV, samples, rate)
    if not SIREN_WAV.exists() or SIREN_WAV.stat().st_size == 0:
        dur = 1.2
        n = int(rate * dur)
        samples = []
        phase = 0.0
        for i in range(n):
            t = i / rate
            freq = 880.0 + 340.0 * math.sin(2 * math.pi * 2.5 * t)
            phase += 2 * math.pi * freq / rate
            env = min(1.0, t / 0.03, (dur - t) / 0.03)
            val = 0.65 * env * math.sin(phase)
            samples.append(max(-32767, min(32767, int(val * 32767))))
        _write_wav(SIREN_WAV, samples, rate)


def set_keep_awake(active):
    """Prevent Windows from sleeping while the bell scheduler runs."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if active else 0x80000000)
    except Exception:
        pass


_INSTANCE_MUTEX = None
_AUDIO_INIT_LOCK = threading.Lock()
_AUDIO_RETRY_INTERVAL = 15.0
_AUDIO_NEXT_RETRY = 0.0
_AUDIO_FAILED_ONCE = False


def _append_log_file(text):
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass


def _log_audio_event(level, message):
    now = datetime.datetime.now()
    line = f"[{now:%Y-%m-%d %H:%M:%S}] [{level}][audio] {message}\n"
    _append_log_file(line)
    if level == "ERROR" and sys.stderr:
        print(line, file=sys.stderr, end="", flush=True)


def _init_audio(force=False):
    """Initialize pygame.mixer safely with lock and retry throttling."""
    global HAS_AUDIO, _AUDIO_NEXT_RETRY, _AUDIO_FAILED_ONCE
    if pygame is None:
        HAS_AUDIO = False
        return False
    if not force and time.monotonic() < _AUDIO_NEXT_RETRY:
        return False
    with _AUDIO_INIT_LOCK:
        try:
            if pygame.mixer.get_init():
                HAS_AUDIO = True
                _AUDIO_NEXT_RETRY = 0.0
                if _AUDIO_FAILED_ONCE:
                    _AUDIO_FAILED_ONCE = False
                    _log_audio_event("INFO", "Audio auto-recovery berhasil: pygame.mixer siap digunakan")
                return True
        except Exception:
            pass
        now_m = time.monotonic()
        if not force and now_m < _AUDIO_NEXT_RETRY:
            return False
        _AUDIO_NEXT_RETRY = now_m + _AUDIO_RETRY_INTERVAL
        try:
            pygame.mixer.init()
            HAS_AUDIO = True
            _AUDIO_NEXT_RETRY = 0.0
            if _AUDIO_FAILED_ONCE:
                _AUDIO_FAILED_ONCE = False
                _log_audio_event("INFO", "Audio auto-recovery berhasil: pygame.mixer siap digunakan")
            return True
        except Exception as e:
            HAS_AUDIO = False
            _AUDIO_FAILED_ONCE = True
            _log_audio_event("ERROR", f"Gagal inisialisasi pygame.mixer: {type(e).__name__}: {e}")
            return False


def acquire_single_instance():
    """Ensure only one Bel Sekolah Pro process runs at a time on Windows."""
    global _INSTANCE_MUTEX
    if _INSTANCE_MUTEX is not None:
        return True
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = k32.CreateMutexW(None, False, "Local\\BelSekolahPro_SingleInstance_Mutex")
        err = ctypes.get_last_error()
        if not handle:
            return True
        if err == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(handle)
            return False
        _INSTANCE_MUTEX = handle
    except Exception:
        pass
    return True


def _focus_existing_window():
    """Bring an already-running Bel Sekolah Pro window to the foreground on Windows."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        u32.FindWindowW.restype = ctypes.c_void_p
        u32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        u32.GetForegroundWindow.restype = ctypes.c_void_p
        u32.GetWindowThreadProcessId.restype = ctypes.c_uint32
        u32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        u32.IsIconic.argtypes = [ctypes.c_void_p]
        u32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        u32.BringWindowToTop.argtypes = [ctypes.c_void_p]
        u32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        u32.AttachThreadInput.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_bool]
        k32.GetCurrentThreadId.restype = ctypes.c_uint32

        hwnd = u32.FindWindowW(None, "Bel Sekolah Professional | bahyudinnor.myr.id")
        if not hwnd:
            return
        u32.ShowWindow(hwnd, 9 if u32.IsIconic(hwnd) else 5)
        fg = u32.GetForegroundWindow()
        fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
        cur_tid = k32.GetCurrentThreadId()
        attached = bool(fg_tid and fg_tid != cur_tid and u32.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            u32.BringWindowToTop(hwnd)
            u32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                u32.AttachThreadInput(cur_tid, fg_tid, False)
    except Exception:
        pass


def release_single_instance():
    """Release the single-instance Windows mutex handle if held."""
    global _INSTANCE_MUTEX
    if _INSTANCE_MUTEX is not None and sys.platform == "win32":
        try:
            import ctypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CloseHandle.argtypes = [ctypes.c_void_p]
            k32.CloseHandle(_INSTANCE_MUTEX)
        except Exception:
            pass
        _INSTANCE_MUTEX = None


def default_sounds():
    return {k: "" for k in SOUND_KEYS}


def default_data():
    return {"version": DATA_VERSION, "enabled": [1] * 7, "items": [[] for _ in range(7)],
            "folder": "", "auto": False, "sounds": default_sounds()}


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("light")
        self.title("Bel Sekolah Pro")
        self.geometry("1200x750")
        self.minsize(1100, 650)
        self.configure(fg_color=C["bg"])
        _init_audio(force=True)
        ensure_default_wavs()
        set_keep_awake(True)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.files = {}
        now = datetime.datetime.now()
        self.sel_day = now.weekday()
        self.sel_idx = None
        self.last_min = now.strftime("%H:%M")
        self.played_date = now.date()
        self.played_today = set()
        self.stop_flag = False
        self.play_stop = threading.Event()
        self.play_thread = None
        self.play_queue = deque()
        self.queue_lock = threading.Lock()
        self.audio_lock = threading.Lock()
        self.darurat_active = False
        self.editor_widgets = []
        self.data = default_data()
        self.data = self.load()
        for it in self.data["items"][self.played_date.weekday()]:
            if it.get("t") == self.last_min:
                self.played_today.add((it.get("t"), it.get("n")))
        if sys.stdout:
            print("Startup items:", self.data["items"], flush=True)
        self.build_ui()
        self.scan_folder()
        self.refresh_days()
        self.refresh_table()
        if self.data.get("auto") and sys.platform == "win32":
            self._sync_autostart(True)
        self.tick()

    # ---------- data ----------
    def _normalize_items(self, day):
        if not isinstance(day, list):
            return []
        return [
            {"t": str(it["t"]), "n": str(it["n"]),
             "a": str(it.get("a", "")), "r": max(1, int(it.get("r", 1)))}
            for it in day if isinstance(it, dict) and "t" in it and "n" in it
        ]

    def normalize_data(self, d):
        if not (isinstance(d, dict)
                and isinstance(d.get("items"), list) and len(d["items"]) == 7
                and isinstance(d.get("enabled"), list) and len(d["enabled"]) == 7):
            return None
        base = default_data()
        base.update(d)
        base["version"] = int(d.get("version", 1)) if isinstance(d.get("version", 1), int) else 1
        base["items"] = [self._normalize_items(day) for day in base["items"]]
        base["enabled"] = [1 if e else 0 for e in base["enabled"]]
        raw_sounds = d.get("sounds") if isinstance(d.get("sounds"), dict) else {}
        base["sounds"] = {k: str(raw_sounds.get(k, "") or "") for k in SOUND_KEYS}
        if isinstance(d.get("presets"), dict):
            base["presets"] = {
                str(k): self._normalize_items(v)
                for k, v in d["presets"].items() if isinstance(k, str) and k.strip()
            }
        return base

    def load(self):
        try:
            if DATA_FILE.exists():
                d = json.loads(DATA_FILE.read_text(encoding="utf-8"))
                norm = self.normalize_data(d)
                if norm is not None:
                    if norm["version"] < DATA_VERSION:
                        norm["items"] = [
                            [it for it in day if (it["t"], it["n"], it["a"]) not in LEGACY_SEED]
                            for day in norm["items"]
                        ]
                        norm["version"] = DATA_VERSION
                        self.data = norm
                        self.save()
                    return norm
                messagebox.showerror("Gagal memuat data", "Format data.json tidak valid. Menggunakan jadwal kosong.")
        except Exception as e:
            messagebox.showerror("Gagal memuat data", str(e))
        return default_data()

    def save(self):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            tmp = DATA_FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, DATA_FILE)
            return True
        except Exception as e:
            messagebox.showerror("Gagal menyimpan", str(e))
            return False

    # ---------- UI ----------
    def build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=0, column=0, sticky="nsew", padx=20, pady=20)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=0)
        self.build_left(body)
        self.build_center_and_editor(body)

    def mkbtn(self, parent, text, cmd, color, solid=False, height=32, **kw):
        if solid:
            return ctk.CTkButton(parent, text=text, command=cmd, corner_radius=8, height=height,
                                 fg_color=color, hover_color=color, text_color="white",
                                 font=("Segoe UI", 12, "bold"), **kw)
        return ctk.CTkButton(parent, text=text, command=cmd, corner_radius=8, height=height,
                             fg_color="transparent", hover_color=color, text_color=color,
                             border_width=1, border_color=color,
                             font=("Segoe UI", 12, "bold"), **kw)

    def group(self, parent, title):
        f = ctk.CTkFrame(parent, fg_color="transparent", border_width=1,
                         border_color=C["line"], corner_radius=3)
        f.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(f, text=title, font=("Segoe UI", 12), text_color="#b9aef0").pack(
            anchor="w", padx=10, pady=(6, 4))
        return f

    def build_left(self, body):
        col = ctk.CTkFrame(body, fg_color=C["panel"], width=240, corner_radius=12)
        col.grid(row=0, column=0, rowspan=2, sticky="ns", padx=(0, 14))
        col.grid_propagate(False)

        # Header with bell icon and title
        header = ctk.CTkFrame(col, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(20, 10))
        ctk.CTkLabel(header, text="🔔", font=("Segoe UI", 32)).pack(anchor="w")
        ctk.CTkLabel(header, text="Bel Sekolah Pro", font=("Segoe UI", 20, "bold"),
                     text_color=C["tab_on"]).pack(anchor="w", pady=(2, 0))
        ctk.CTkLabel(header, text="Otomatis • Praktis • Efisien", font=("Segoe UI", 10),
                     text_color=C["mute"]).pack(anchor="w", pady=(2, 0))

        # Section 1: Folder Audio
        g1 = ctk.CTkFrame(col, fg_color="transparent")
        g1.pack(fill="x", padx=16, pady=(20, 0))
        ctk.CTkLabel(g1, text="1. Folder Audio", font=("Segoe UI", 12, "bold"),
                     text_color=C["text"]).pack(anchor="w", pady=(0, 8))
        folder_row = ctk.CTkFrame(g1, fg_color=C["panel2"], corner_radius=8)
        folder_row.pack(fill="x", pady=(0, 8))
        self.folder_lbl = ctk.CTkLabel(folder_row, text="", fg_color="transparent",
                                       height=32, anchor="w", font=("Segoe UI", 11),
                                       text_color=C["text"])
        self.folder_lbl.pack(side="left", fill="x", expand=True, padx=12)
        ctk.CTkButton(folder_row, text="⋯", width=40, command=self.pick_folder,
                      fg_color=C["tab_on"], hover_color="#2563eb", corner_radius=8,
                      text_color="white", font=("Segoe UI", 14, "bold")).pack(side="right", padx=(8, 12), pady=8)
        btn_row = ctk.CTkFrame(g1, fg_color="transparent")
        btn_row.pack(fill="x")
        self.b_pick = ctk.CTkButton(btn_row, text="Pilih Folder", command=self.pick_folder,
                                    fg_color=C["tab_on"], hover_color="#2563eb", corner_radius=8,
                                    text_color="white", height=32)
        self.b_pick.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.b_refresh = ctk.CTkButton(btn_row, text="↻", command=self.scan_folder,
                                       fg_color=C["mute"], hover_color="#475569", corner_radius=8,
                                       text_color="white", width=40, height=32, font=("Segoe UI", 14, "bold"))
        self.b_refresh.pack(side="right")

        # Section 2: Auto
        g2 = ctk.CTkFrame(col, fg_color="transparent")
        g2.pack(fill="x", padx=16, pady=(20, 0))
        ctk.CTkLabel(g2, text="Auto", font=("Segoe UI", 12, "bold"),
                     text_color=C["text"]).pack(anchor="w", pady=(0, 8))
        auto_row = ctk.CTkFrame(g2, fg_color="transparent")
        auto_row.pack(fill="x")
        self.auto_sw = ctk.CTkSwitch(auto_row, text="", width=50, command=self.toggle_auto)
        self.auto_sw.pack(side="left", padx=(0, 8))
        if self.data.get("auto"):
            self.auto_sw.select()
        self.b_sounds = ctk.CTkButton(auto_row, text="⚙ Pengaturan Suara", command=self.open_sound_dialog,
                                     fg_color=C["mute"], hover_color="#475569", corner_radius=8,
                                     text_color="white", height=32)
        self.b_sounds.pack(side="left", fill="x", expand=True)

        # Emergency Bell Button
        self.mkbtn(col, "🔔 BEL DARURAT", self.toggle_darurat, C["red"], solid=True, height=42).pack(
            side="bottom", fill="x", padx=16, pady=(20, 20))

    def build_center_and_editor(self, body):
        # Center column with schedule table
        col = ctk.CTkFrame(body, fg_color="transparent")
        col.grid(row=0, column=1, sticky="nsew")
        col.grid_columnconfigure(0, weight=1)
        col.grid_rowconfigure(1, weight=1)

        # Top bar with schedule info and date
        top_bar = ctk.CTkFrame(col, fg_color="transparent")
        top_bar.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        info_row = ctk.CTkFrame(top_bar, fg_color="transparent")
        info_row.pack(fill="x")
        ctk.CTkLabel(info_row, text="🕐", font=("Segoe UI", 16)).pack(side="left", padx=(0, 6))
        self.summary_lbl = ctk.CTkLabel(info_row, text="Jadwal hari ini | Berikutnya: -",
                                        font=("Segoe UI", 12, "bold"), text_color=C["tab_on"])
        self.summary_lbl.pack(side="left")
        btn_row = ctk.CTkFrame(info_row, fg_color="transparent")
        btn_row.pack(side="right")
        self.b_preset = self.mkbtn(btn_row, f"Preset ({DAYS[self.sel_day]})",
                                   self.open_preset_dialog, C["tab_on"], solid=True, height=32, width=100)
        self.b_preset.pack(side="left", padx=(0, 6))
        self.b_apply_all = self.mkbtn(btn_row, f"Set Semua",
                                      self.apply_day_to_all, C["amber"], solid=True, height=32, width=100)
        self.b_apply_all.pack(side="left")
        date_row = ctk.CTkFrame(top_bar, fg_color="transparent")
        date_row.pack(fill="x", pady=(6, 0))
        ctk.CTkLabel(date_row, text="📅", font=("Segoe UI", 16)).pack(side="left", padx=(0, 6))
        self.date_lbl = ctk.CTkLabel(date_row, text="", font=("Segoe UI", 12),
                                     text_color=C["text"])
        self.date_lbl.pack(side="left")

        # Day selection with toggles
        days_frame = ctk.CTkFrame(col, fg_color="transparent")
        days_frame.grid(row=1, column=0, sticky="nsew", pady=(0, 12))
        days_frame.grid_columnconfigure(0, weight=1)
        days_frame.grid_rowconfigure(1, weight=1)

        # Day buttons row
        day_btn_row = ctk.CTkFrame(days_frame, fg_color="transparent")
        day_btn_row.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.day_btns, self.day_sw = [], []
        for i, name in enumerate(DAYS):
            day_btn_row.grid_columnconfigure(i, weight=1, uniform="d")
            day_col = ctk.CTkFrame(day_btn_row, fg_color="transparent")
            day_col.grid(row=0, column=i, sticky="ew", padx=2)
            b = ctk.CTkButton(day_col, text=name, corner_radius=8, fg_color=C["tab"],
                              hover_color=C["tab_on"], height=36,
                              command=lambda i=i: self.select_day(i),
                              font=("Segoe UI", 11, "bold"))
            b.pack(fill="x", pady=(0, 4))
            s = ctk.CTkSwitch(day_col, text="", width=40, command=lambda i=i: self.toggle_day(i))
            s.pack()
            self.day_btns.append(b)
            self.day_sw.append(s)

        # Schedule table
        wrap = ctk.CTkFrame(days_frame, fg_color=C["panel"], corner_radius=12)
        wrap.grid(row=1, column=0, sticky="nsew")
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("Treeview", background=C["panel"], fieldbackground=C["panel"],
                     foreground=C["text"], rowheight=40, borderwidth=0, font=("Segoe UI", 11))
        st.configure("Treeview.Heading", background=C["panel2"], foreground=C["text"],
                     relief="flat", font=("Segoe UI", 11, "bold"))
        st.map("Treeview", background=[("selected", C["tab_on"])], foreground=[("selected", "white")])
        st.map("Treeview.Heading", background=[("active", C["tab_on"])])
        self.tree = ttk.Treeview(wrap, columns=("no", "t", "n", "a", "r"), show="headings",
                                 selectmode="browse")
        for c, txt, w in (("no", "No", 50), ("t", "Waktu", 80), ("n", "Keterangan", 250),
                          ("a", "Audio", 140), ("r", "Ulangi", 70)):
            self.tree.heading(c, text=txt, anchor="w")
            self.tree.column(c, width=w, anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew", padx=12, pady=12)
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns", padx=(0, 12), pady=12)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)

        # Editor section below
        editor_col = ctk.CTkFrame(body, fg_color=C["panel"], corner_radius=12)
        editor_col.grid(row=1, column=1, sticky="ew", padx=(0, 14), pady=(12, 0))
        editor_col.grid_columnconfigure(1, weight=1)

        # Editor header
        header = ctk.CTkFrame(editor_col, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=5, sticky="ew", padx=16, pady=(12, 8))
        ctk.CTkLabel(header, text="✏️ Editor Jadwal", font=("Segoe UI", 13, "bold"),
                     text_color=C["text"]).pack(anchor="w")

        # Time input
        ctk.CTkLabel(editor_col, text="Waktu", font=("Segoe UI", 10, "bold"),
                     text_color=C["text"]).grid(row=1, column=0, sticky="w", padx=16, pady=(0, 4))
        time_row = ctk.CTkFrame(editor_col, fg_color="transparent")
        time_row.grid(row=2, column=0, padx=16, pady=(0, 8))
        self.e_hh = ctk.CTkEntry(time_row, width=50, placeholder_text="07", justify="center",
                                 fg_color=C["panel2"], corner_radius=6, height=32)
        self.e_hh.pack(side="left")
        ctk.CTkLabel(time_row, text=":", font=("Segoe UI", 12, "bold")).pack(side="left", padx=4)
        self.e_mm = ctk.CTkEntry(time_row, width=50, placeholder_text="00", justify="center",
                                 fg_color=C["panel2"], corner_radius=6, height=32)
        self.e_mm.pack(side="left")

        # Description
        ctk.CTkLabel(editor_col, text="Keterangan", font=("Segoe UI", 10, "bold"),
                     text_color=C["text"]).grid(row=1, column=1, sticky="w", padx=16, pady=(0, 4))
        self.e_note = ctk.CTkEntry(editor_col, fg_color=C["panel2"], corner_radius=6, height=32)
        self.e_note.grid(row=2, column=1, padx=16, pady=(0, 8), sticky="ew")

        # Audio dropdown
        ctk.CTkLabel(editor_col, text="Audio", font=("Segoe UI", 10, "bold"),
                     text_color=C["text"]).grid(row=1, column=2, sticky="w", padx=16, pady=(0, 4))
        self.e_audio = ctk.CTkComboBox(editor_col, values=["Bel.mp3"], fg_color=C["panel2"],
                                       corner_radius=6, height=32, state="readonly")
        self.e_audio.grid(row=2, column=2, padx=16, pady=(0, 8), sticky="ew")

        # Repeat checkbox
        ctk.CTkLabel(editor_col, text="Ulangi", font=("Segoe UI", 10, "bold"),
                     text_color=C["text"]).grid(row=1, column=3, sticky="w", padx=16, pady=(0, 4))
        rep_row = ctk.CTkFrame(editor_col, fg_color="transparent")
        rep_row.grid(row=2, column=3, padx=16, pady=(0, 8))
        self.c_rep = ctk.CTkCheckBox(rep_row, text="", corner_radius=6, width=30)
        self.c_rep.pack(side="left")
        self.e_rep = ctk.CTkEntry(rep_row, width=40, justify="center", fg_color=C["panel2"],
                                  corner_radius=6, height=32)
        self.e_rep.insert(0, "2")
        self.e_rep.pack(side="left", padx=(4, 0))

        # Action buttons
        btn_row = ctk.CTkFrame(editor_col, fg_color="transparent")
        btn_row.grid(row=2, column=4, padx=16, pady=(0, 8))
        self.b_save = ctk.CTkButton(btn_row, text="💾", command=self.save_item,
                                    fg_color=C["tab_on"], hover_color="#2563eb", corner_radius=6,
                                    text_color="white", width=40, height=32, font=("Segoe UI", 12))
        self.b_save.pack(side="left", padx=(0, 4))
        self.b_del = ctk.CTkButton(btn_row, text="🗑️", command=self.delete_item,
                                   fg_color=C["red"], hover_color="#dc2626", corner_radius=6,
                                   text_color="white", width=40, height=32, font=("Segoe UI", 12))
        self.b_del.pack(side="left", padx=(0, 4))
        self.b_new = ctk.CTkButton(btn_row, text="+", command=self.clear_form,
                                   fg_color="#93c5fd", hover_color="#60a5fa", corner_radius=6,
                                   text_color="white", width=40, height=32, font=("Segoe UI", 12))
        self.b_new.pack(side="left", padx=(0, 4))
        self.mkbtn(btn_row, "▶️", self.test_play, C["green"], solid=True, width=40, height=32).pack(side="left")

        # Bottom action buttons
        ctk.CTkLabel(editor_col, text="Aksi Jadwal", font=("Segoe UI", 10, "bold"),
                     text_color=C["text"]).grid(row=3, column=0, columnspan=5, sticky="w", padx=16, pady=(4, 4))
        bottom_row = ctk.CTkFrame(editor_col, fg_color="transparent")
        bottom_row.grid(row=4, column=0, columnspan=5, sticky="ew", padx=16, pady=(0, 12))
        self.b_import = ctk.CTkButton(bottom_row, text="📤 Import", command=self.import_,
                                      fg_color=C["mute"], hover_color="#475569", corner_radius=6,
                                      text_color="white", height=28, font=("Segoe UI", 10))
        self.b_import.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.mkbtn(bottom_row, "📥 Export", self.export, C["mute"], solid=True, height=28).pack(
            side="left", fill="x", expand=True, padx=(6, 6))
        self.b_reset = ctk.CTkButton(bottom_row, text="🔄 Reset", command=self.reset_data,
                                     fg_color=C["mute"], hover_color="#475569", corner_radius=6,
                                     text_color="white", height=28, font=("Segoe UI", 10))
        self.b_reset.pack(side="left", fill="x", expand=True, padx=(6, 0))

        self.editor_widgets = [self.e_hh, self.e_mm, self.e_note, self.e_audio, self.c_rep,
                               self.e_rep, self.b_save, self.b_del, self.b_new, self.b_import,
                               self.b_reset, self.b_pick, self.b_refresh, self.b_sounds,
                               self.b_apply_all, self.b_preset, self.auto_sw]



    def refresh_days(self):
        today = datetime.datetime.now().weekday()
        for i, (b, s) in enumerate(zip(self.day_btns, self.day_sw)):
            b.configure(fg_color=C["tab_on"] if i == self.sel_day else C["tab"],
                        text_color="white" if i == self.sel_day else C["text"])
            s.select() if self.data["enabled"][i] else s.deselect()
        self.b_apply_all.configure(text=f"Set Semua")
        self.b_preset.configure(text=f"Preset ({DAYS[self.sel_day]})")
        self.update_summary()

    def select_day(self, i):
        self.sel_day, self.sel_idx = i, None
        self.refresh_days()
        self.refresh_table()
        self.clear_form()

    def toggle_day(self, i):
        prev = self.data["enabled"][i]
        self.data["enabled"][i] = 1 if self.day_sw[i].get() else 0
        if not self.save():
            self.data["enabled"][i] = prev
            self.refresh_days()
            return
        self.update_summary()

    def update_summary(self, now=None):
        now = now or datetime.datetime.now()
        today = now.weekday()
        hm = now.strftime("%H:%M")
        day_items = self.data["items"][self.sel_day]
        today_items = sorted(self.data["items"][today], key=lambda x: x.get("t", ""))
        if not self.data["enabled"][today]:
            nxt = "(Hari ini nonaktif)"
        else:
            nxt_item = next((it for it in today_items if it.get("t", "") > hm), None)
            nxt = f"{nxt_item['t']}" if nxt_item else "-"
        self.summary_lbl.configure(text=f"Jadwal hari ini | Berikutnya: {nxt}")
        date_str = now.strftime("%A, %d %B %Y")
        month_map = {"January": "Januari", "February": "Februari", "March": "Maret", "April": "April",
                     "May": "Mei", "June": "Juni", "July": "Juli", "August": "Agustus",
                     "September": "September", "October": "Oktober", "November": "November",
                     "December": "Desember", "Monday": "Senin", "Tuesday": "Selasa", "Wednesday": "Rabu",
                     "Thursday": "Kamis", "Friday": "Jumat", "Saturday": "Sabtu", "Sunday": "Minggu"}
        for en, id in month_map.items():
            date_str = date_str.replace(en, id)
        self.date_lbl.configure(text=date_str)

    def refresh_table(self):
        self.tree.delete(*self.tree.get_children())
        items = self.data["items"][self.sel_day]
        order = sorted(range(len(items)), key=lambda k: items[k]["t"])
        for idx, k in enumerate(order, 1):
            it = items[k]
            repeat_txt = "Ya" if it["r"] > 1 else "Tidak"
            self.tree.insert("", "end", iid=str(k), values=(
                idx, it["t"], it["n"], it.get("a") or "Bel.mp3", repeat_txt))
        self.update_summary()

    def on_select(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        self.sel_idx = int(sel[0])
        it = self.data["items"][self.sel_day][self.sel_idx]
        h, m = it["t"].split(":")
        self.set_entry(self.e_hh, h)
        self.set_entry(self.e_mm, m)
        self.set_entry(self.e_note, it["n"])
        self.e_audio.set(it.get("a") or "Bel.mp3")
        if it["r"] > 1:
            self.c_rep.select()
        else:
            self.c_rep.deselect()
        self.set_entry(self.e_rep, str(max(1, it["r"])))

    def set_entry(self, e, val):
        was = str(e.cget("state"))
        e.configure(state="normal")
        e.delete(0, "end")
        e.insert(0, val)
        e.configure(state=was)

    def clear_form(self):
        self.sel_idx = None
        for e in (self.e_hh, self.e_mm, self.e_note):
            self.set_entry(e, "")
        self.e_audio.set("Bel.mp3")
        self.c_rep.deselect()
        if self.tree.selection():
            self.tree.selection_remove(self.tree.selection())

    def _get_repeat(self):
        if not self.c_rep.get():
            return 1
        try:
            return max(1, min(9, int(self.e_rep.get())))
        except ValueError:
            return 1

    # ---------- editor actions ----------
    def save_item(self):
        try:
            h, m = int(self.e_hh.get()), int(self.e_mm.get())
            assert 0 <= h < 24 and 0 <= m < 60
        except Exception:
            return messagebox.showwarning("Waktu tidak valid", "Isi jam (0-23) dan menit (0-59).")
        note = self.e_note.get().strip()
        if not note:
            return messagebox.showwarning("Keterangan kosong", "Isi keterangan jadwal.")
        a = self.e_audio.get()
        a = "" if a == "Bel.mp3" else a
        r = self._get_repeat()
        it = {"t": "%02d:%02d" % (h, m), "n": note, "a": a, "r": r}
        items = self.data["items"][self.sel_day]
        prev_items = [dict(x) for x in items]
        try:
            if self.sel_idx is not None and self.sel_idx < len(items):
                items[self.sel_idx] = it
            else:
                items.append(it)
            if not self.save():
                items[:] = prev_items
                self.refresh_table()
                return
            self.refresh_table()
            self.clear_form()
        except Exception as e:
            items[:] = prev_items
            self.refresh_table()
            messagebox.showerror("Gagal menyimpan", str(e))

    def delete_item(self):
        items = self.data["items"][self.sel_day]
        if self.sel_idx is None or self.sel_idx >= len(items):
            return messagebox.showinfo("Hapus", "Pilih baris jadwal dulu.")
        if messagebox.askyesno("Hapus jadwal", "Hapus jadwal terpilih?"):
            prev_items = [dict(x) for x in items]
            try:
                items.pop(self.sel_idx)
                if not self.save():
                    items[:] = prev_items
                    self.refresh_table()
                    return
                self.refresh_table()
                self.clear_form()
            except Exception as e:
                items[:] = prev_items
                self.refresh_table()
                messagebox.showerror("Gagal menghapus", str(e))

    def _all_presets(self):
        all_p = {k: [{"t": t, "n": n, "a": "", "r": 1} for t, n in v] for k, v in PRESETS.items()}
        for k, v in self.data.get("presets", {}).items():
            all_p[k] = [dict(it) for it in v]
        return all_p

    def apply_preset(self, preset_name, target_days, audio_name="", replace=True):
        presets = self._all_presets()
        if preset_name not in presets:
            messagebox.showwarning("Preset", "Preset tidak ditemukan.")
            return False
        if not target_days:
            messagebox.showwarning("Preset", "Pilih minimal satu hari tujuan.")
            return False
        src = presets[preset_name]
        audio = "" if audio_name in ("", "(Sesuai preset / bawaan)") else audio_name
        prev_items = [[dict(x) for x in day] for day in self.data["items"]]
        try:
            for d in target_days:
                built = [{"t": it["t"], "n": it["n"], "a": audio or it.get("a", ""), "r": max(1, int(it.get("r", 1)))}
                         for it in src]
                if replace:
                    self.data["items"][d] = built
                else:
                    existing = {(x["t"], x["n"]) for x in self.data["items"][d]}
                    for it in built:
                        if (it["t"], it["n"]) not in existing:
                            self.data["items"][d].append(it)
                            existing.add((it["t"], it["n"]))
                    self.data["items"][d].sort(key=lambda x: x["t"])
            if not self.save():
                self.data["items"] = prev_items
                self.refresh_table()
                return False
            self.refresh_table()
            self.clear_form()
            return True
        except Exception as e:
            self.data["items"] = prev_items
            self.refresh_table()
            messagebox.showerror("Gagal menerapkan preset", str(e))
            return False

    def save_custom_preset(self, name, items=None):
        name = (name or "").strip()
        if not name:
            return False
        if items is None:
            src = [dict(x) for x in self.data["items"][self.sel_day]]
            if not src:
                messagebox.showinfo("Preset", f"Jadwal hari {DAYS[self.sel_day]} masih kosong.")
                return False
        else:
            src = self._normalize_items(items)
        prev_presets = {k: [dict(x) for x in v] for k, v in self.data.get("presets", {}).items()}
        self.data.setdefault("presets", {})[name] = src
        if not self.save():
            self.data["presets"] = prev_presets
            return False
        return True

    def upsert_preset_item(self, preset_name, hh, mm, note, audio="", repeat=1, sel_idx=None):
        try:
            h, m = int(hh), int(mm)
            assert 0 <= h < 24 and 0 <= m < 60
        except Exception:
            messagebox.showwarning("Waktu tidak valid", "Isi jam (0-23) dan menit (0-59).")
            return False
        note = (note or "").strip()
        if not note:
            messagebox.showwarning("Keterangan kosong", "Isi keterangan jadwal preset.")
            return False
        a = "" if audio in ("", "Bel.mp3") else str(audio)
        try:
            r = max(1, min(9, int(repeat)))
        except ValueError:
            r = 1
        items = [dict(x) for x in self._all_presets().get(preset_name, [])]
        it = {"t": "%02d:%02d" % (h, m), "n": note, "a": a, "r": r}
        if sel_idx is not None and 0 <= sel_idx < len(items):
            items[sel_idx] = it
        else:
            items.append(it)
        items.sort(key=lambda x: x["t"])
        return self.save_custom_preset(preset_name, items)

    def delete_preset_item(self, preset_name, idx):
        items = [dict(x) for x in self._all_presets().get(preset_name, [])]
        if idx is None or not (0 <= idx < len(items)):
            return False
        items.pop(idx)
        return self.save_custom_preset(preset_name, items)

    def delete_custom_preset(self, name):
        custom = self.data.get("presets", {})
        if name not in custom:
            messagebox.showinfo("Preset", "Preset bawaan belum diubah dan tidak dapat dihapus.")
            return False
        prev_presets = {k: [dict(x) for x in v] for k, v in custom.items()}
        del custom[name]
        if not self.save():
            self.data["presets"] = prev_presets
            return False
        return True

    def open_preset_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Preset Jadwal Hari")
        dlg.geometry("640x565")
        dlg.resizable(False, False)
        dlg.configure(fg_color=C["bg"])
        dlg.transient(self)
        dlg.grab_set()

        default_map = {0: "Senin (Upacara)", 4: "Jumat (Pendek)", 5: "Sabtu (Ekskul)", 6: "Sabtu (Ekskul)"}
        init_preset = default_map.get(self.sel_day, "Selasa-Kamis (Normal)")
        names = list(self._all_presets())
        if init_preset not in names:
            init_preset = names[0]

        sel_row = {"idx": None}

        top = ctk.CTkFrame(dlg, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(12, 6))
        ctk.CTkLabel(top, text="Pilih Preset:", width=95, anchor="w", font=("Segoe UI", 12, "bold")).pack(side="left")
        cb_preset = ctk.CTkComboBox(top, values=names, width=250, fg_color=C["panel2"], state="readonly")
        cb_preset.set(init_preset)
        cb_preset.pack(side="left", padx=(4, 6))

        tbl_wrap = ctk.CTkFrame(dlg, fg_color=C["panel"], height=160)
        tbl_wrap.pack(fill="x", padx=16, pady=4)
        tbl_wrap.pack_propagate(False)
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("Treeview", background=C["panel"], fieldbackground=C["panel"],
                     foreground=C["text"], rowheight=30, borderwidth=0, font=("Segoe UI", 11))
        st.configure("Treeview.Heading", background=C["panel2"], foreground=C["text"],
                     relief="flat", font=("Segoe UI", 11, "bold"))
        st.map("Treeview", background=[("selected", C["tab_on"])], foreground=[("selected", "white")])
        st.map("Treeview.Heading", background=[("active", C["tab_on"])])
        ptree = ttk.Treeview(tbl_wrap, columns=("t", "n", "a", "r"), show="headings", selectmode="browse")
        for c, txt, w in (("t", "Jam", 70), ("n", "Keterangan", 220), ("a", "File Audio", 180), ("r", "Ulang", 60)):
            ptree.heading(c, text=txt, anchor="w")
            ptree.column(c, width=w, anchor="w")
        ptree.pack(side="left", fill="both", expand=True)
        psb = ttk.Scrollbar(tbl_wrap, orient="vertical", command=ptree.yview)
        psb.pack(side="right", fill="y")
        ptree.configure(yscrollcommand=psb.set)

        ed = ctk.CTkFrame(dlg, fg_color=C["panel2"], corner_radius=8)
        ed.pack(fill="x", padx=16, pady=4)
        p_hh = ctk.CTkEntry(ed, width=42, placeholder_text="07", justify="center", fg_color=C["panel"], corner_radius=6)
        p_hh.pack(side="left", padx=(8, 2), pady=6)
        ctk.CTkLabel(ed, text=":").pack(side="left")
        p_mm = ctk.CTkEntry(ed, width=42, placeholder_text="00", justify="center", fg_color=C["panel"], corner_radius=6)
        p_mm.pack(side="left", padx=(2, 6), pady=6)
        p_note = ctk.CTkEntry(ed, width=140, placeholder_text="Keterangan", fg_color=C["panel"], corner_radius=6)
        p_note.pack(side="left", padx=(0, 6), pady=6)
        p_aud = ctk.CTkComboBox(ed, values=["Bel.mp3"] + list(self.files), width=135, fg_color=C["panel"], state="readonly", corner_radius=6)
        p_aud.set("Bel.mp3")
        p_aud.pack(side="left", padx=(0, 6), pady=6)
        p_rep = ctk.CTkEntry(ed, width=36, justify="center", fg_color=C["panel"], corner_radius=6)
        p_rep.insert(0, "1")
        p_rep.pack(side="left", padx=(0, 6), pady=6)

        def clear_item_form():
            sel_row["idx"] = None
            for e in (p_hh, p_mm, p_note):
                e.delete(0, "end")
            p_aud.set("Bel.mp3")
            p_rep.delete(0, "end")
            p_rep.insert(0, "1")
            if ptree.selection():
                ptree.selection_remove(ptree.selection())

        def refresh_ptree(_val=None):
            ptree.delete(*ptree.get_children())
            items = self._all_presets().get(cb_preset.get(), [])
            for k, it in enumerate(items):
                ptree.insert("", "end", iid=str(k), values=(
                    it["t"], it["n"], it.get("a") or "Bel.mp3", "x%d" % it.get("r", 1)))
            clear_item_form()

        def on_ptree_select(_e=None):
            sel = ptree.selection()
            if not sel:
                return
            idx = int(sel[0])
            items = self._all_presets().get(cb_preset.get(), [])
            if idx >= len(items):
                return
            sel_row["idx"] = idx
            it = items[idx]
            hh, mm = it["t"].split(":")
            p_hh.delete(0, "end"); p_hh.insert(0, hh)
            p_mm.delete(0, "end"); p_mm.insert(0, mm)
            p_note.delete(0, "end"); p_note.insert(0, it["n"])
            p_aud.set(it.get("a") or "Bel.mp3")
            p_rep.delete(0, "end"); p_rep.insert(0, str(max(1, it.get("r", 1))))

        ptree.bind("<<TreeviewSelect>>", on_ptree_select)
        cb_preset.configure(command=refresh_ptree)
        refresh_ptree()

        def on_save_row():
            if self.upsert_preset_item(cb_preset.get(), p_hh.get(), p_mm.get(), p_note.get(),
                                       p_aud.get(), p_rep.get(), sel_row["idx"]):
                refresh_ptree()

        def on_del_row():
            if sel_row["idx"] is None:
                return messagebox.showinfo("Preset", "Pilih baris jadwal preset dulu.", parent=dlg)
            if self.delete_preset_item(cb_preset.get(), sel_row["idx"]):
                refresh_ptree()

        ed_btns = ctk.CTkFrame(dlg, fg_color="transparent")
        ed_btns.pack(fill="x", padx=16, pady=(0, 6))
        self.mkbtn(ed_btns, "Tambah / Simpan Jadwal Preset", on_save_row, C["green"], solid=True, height=28, width=210).pack(side="left")
        self.mkbtn(ed_btns, "Hapus Baris", on_del_row, C["red"], solid=True, height=28, width=100).pack(side="left", padx=6)
        self.mkbtn(ed_btns, "Baru", clear_item_form, C["mute"], solid=True, height=28, width=70).pack(side="left")

        def on_new_preset():
            pname = simpledialog.askstring("Preset Baru", "Nama preset baru:", parent=dlg)
            if pname and self.save_custom_preset(pname, []):
                new_names = list(self._all_presets())
                cb_preset.configure(values=new_names)
                cb_preset.set(pname.strip())
                refresh_ptree()

        def on_del_preset():
            cur = cb_preset.get()
            if cur not in self.data.get("presets", {}):
                return messagebox.showinfo("Preset", "Preset bawaan belum diubah dan tidak dapat dihapus.", parent=dlg)
            msg = f"Kembalikan '{cur}' ke bawaan?" if cur in PRESETS else f"Hapus preset '{cur}'?"
            if not messagebox.askyesno("Preset", msg, parent=dlg):
                return
            if self.delete_custom_preset(cur):
                new_names = list(self._all_presets())
                cb_preset.configure(values=new_names)
                cb_preset.set(cur if cur in new_names else new_names[0])
                refresh_ptree()

        self.mkbtn(top, "+ Baru", on_new_preset, C["cyan"], solid=True, height=28, width=70).pack(side="left", padx=(0, 6))
        self.mkbtn(top, "Hapus / Reset", on_del_preset, C["red"], solid=True, height=28, width=105).pack(side="left")

        aud_row = ctk.CTkFrame(dlg, fg_color="transparent")
        aud_row.pack(fill="x", padx=16, pady=(4, 4))
        ctk.CTkLabel(aud_row, text="Timpa Audio:", width=95, anchor="w", font=("Segoe UI", 12, "bold")).pack(side="left")
        cb_aud = ctk.CTkComboBox(aud_row, values=["(Sesuai preset / bawaan)"] + list(self.files),
                                 width=360, fg_color=C["panel2"], state="readonly")
        cb_aud.set("(Sesuai preset / bawaan)")
        cb_aud.pack(side="left", padx=4)

        days_box = ctk.CTkFrame(dlg, fg_color=C["panel"], corner_radius=8)
        days_box.pack(fill="x", padx=16, pady=4)
        ctk.CTkLabel(days_box, text="Terapkan ke Hari:", font=("Segoe UI", 12, "bold")).pack(anchor="w", padx=10, pady=(4, 2))
        day_grid = ctk.CTkFrame(days_box, fg_color="transparent")
        day_grid.pack(fill="x", padx=10, pady=(0, 6))
        day_vars = []
        for i, dname in enumerate(DAYS):
            var = ctk.BooleanVar(value=(i == self.sel_day))
            ctk.CTkCheckBox(day_grid, text=dname, variable=var, width=90, corner_radius=6).grid(
                row=i // 4, column=i % 4, sticky="w", padx=4, pady=2)
            day_vars.append(var)

        replace_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(dlg, text="Ganti jadwal hari terpilih (hapus centang untuk menggabung)",
                        variable=replace_var).pack(anchor="w", padx=16, pady=(2, 6))

        btns = ctk.CTkFrame(dlg, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=(4, 12))

        def on_save_custom():
            if not self.data["items"][self.sel_day]:
                return messagebox.showinfo("Preset", f"Jadwal hari {DAYS[self.sel_day]} masih kosong.", parent=dlg)
            pname = simpledialog.askstring("Simpan Preset", f"Nama preset dari jadwal {DAYS[self.sel_day]}:", parent=dlg)
            if pname and self.save_custom_preset(pname):
                new_names = list(self._all_presets())
                cb_preset.configure(values=new_names)
                cb_preset.set(pname.strip())
                refresh_ptree()

        def on_apply():
            targets = [i for i, v in enumerate(day_vars) if v.get()]
            if not targets:
                return messagebox.showwarning("Preset", "Pilih minimal satu hari tujuan.", parent=dlg)
            pname = cb_preset.get()
            if replace_var.get():
                hari_txt = ", ".join(DAYS[i] for i in targets)
                if not messagebox.askyesno("Terapkan Preset",
                                           f"Terapkan preset '{pname}' ke hari: {hari_txt}?\nJadwal lama pada hari tersebut akan diganti.",
                                           parent=dlg):
                    return
            if self.apply_preset(pname, targets, cb_aud.get(), replace=replace_var.get()):
                dlg.destroy()

        self.mkbtn(btns, f"Simpan {DAYS[self.sel_day]} jadi Preset", on_save_custom, C["amber"], solid=True, width=190).pack(side="left")
        self.mkbtn(btns, "Tutup", dlg.destroy, C["red"], solid=True, width=86).pack(side="right", padx=(6, 0))
        self.mkbtn(btns, "Terapkan", on_apply, C["green"], solid=True, width=100).pack(side="right")

    def apply_day_to_all(self):
        src = [dict(x) for x in self.data["items"][self.sel_day]]
        day_name = DAYS[self.sel_day]
        if not src:
            return messagebox.showinfo("Set Semua Waktu", f"Jadwal hari {day_name} masih kosong.")
        if not messagebox.askyesno(
            "Set Semua Waktu",
            f"Terapkan jadwal hari {day_name} ({len(src)} waktu) ke semua hari (Senin–Minggu)?\n"
            "Jadwal hari lain akan diganti."
        ):
            return
        prev_items = [[dict(x) for x in day] for day in self.data["items"]]
        try:
            self.data["items"] = [[dict(x) for x in src] for _ in range(7)]
            if not self.save():
                self.data["items"] = prev_items
                self.refresh_table()
                return
            self.refresh_table()
            self.clear_form()
            messagebox.showinfo("Set Semua Waktu", f"Jadwal hari {day_name} diterapkan ke semua hari.")
        except Exception as e:
            self.data["items"] = prev_items
            self.refresh_table()
            messagebox.showerror("Gagal menerapkan", str(e))

    def reset_data(self):
        if not messagebox.askyesno("Reset Data", "Kosongkan semua jadwal dan hapus data.json?"):
            return
        try:
            if DATA_FILE.exists():
                DATA_FILE.unlink()
            self.data = default_data()
            self.sel_idx = None
            self.played_today.clear()
            self.scan_folder()
            self.refresh_days()
            self.refresh_table()
            self.clear_form()
            self.auto_sw.deselect()
            messagebox.showinfo("Reset Data", "Semua jadwal telah dikosongkan dan data.json dihapus.")
        except Exception as e:
            self.refresh_days()
            self.refresh_table()
            messagebox.showerror("Gagal Reset Data", str(e))

    # ---------- folder / audio ----------
    def pick_folder(self):
        d = filedialog.askdirectory(title="Pilih folder audio")
        if d:
            self.data["folder"] = d
            self.save()
            self.scan_folder()

    def scan_folder(self):
        self.files = {}
        folder = self.data.get("folder", "")
        if folder and os.path.isdir(folder):
            for f in sorted(os.listdir(folder)):
                if f.lower().endswith(AUDIO_EXT):
                    self.files[f] = os.path.join(folder, f)
        self.folder_lbl.configure(
            text=(" " + os.path.basename(folder) + " (%d)" % len(self.files)) if folder else " (belum dipilih)")
        self.e_audio.configure(values=["Bel.mp3"] + list(self.files))

    def find_file(self, name, allow_partial=False):
        if not name or name == "Bel.mp3":
            return None
        if name in self.files:
            return self.files[name]
        if os.path.isfile(name):
            return name
        if allow_partial:
            low = name.lower()
            for f, p in self.files.items():
                if low in f.lower():
                    return p
        return None

    def _is_playback_active(self):
        with self.queue_lock:
            return bool(self.play_thread and self.play_thread.is_alive())

    def _append_log(self, text):
        _append_log_file(text)

    def _write_log(self, idx, total, filepath, start_dt, end_dt):
        line = (f"[{end_dt:%Y-%m-%d %H:%M:%S}] Putaran {idx}/{total} | "
                f"File: {os.path.basename(str(filepath))} | "
                f"Mulai: {start_dt:%H:%M:%S}.{start_dt.microsecond // 1000:03d} | "
                f"Selesai: {end_dt:%H:%M:%S}.{end_dt.microsecond // 1000:03d}\n")
        self._append_log(line)

    def _log_tick_error(self, err):
        now = datetime.datetime.now()
        tb = traceback.format_exc().rstrip()
        msg = f"[{now:%Y-%m-%d %H:%M:%S}] [ERROR][scheduler/tick] {type(err).__name__}: {err}\n{tb}\n"
        self._append_log(msg)
        if sys.stderr:
            print(msg, file=sys.stderr, flush=True)

    def _recover_audio(self, force=False):
        return _init_audio(force=force)

    def _play_single_round(self, target, stop_evt):
        """Play one round of target via Sound (or mixer.music fallback). Returns True if played."""
        global HAS_AUDIO
        if not HAS_AUDIO:
            return False
        try:
            snd = pygame.mixer.Sound(str(target))
            dur = snd.get_length()
            t0 = time.monotonic()
            ch = snd.play()
            while ch is not None and ch.get_busy() and (dur <= 0 or (time.monotonic() - t0) < dur):
                if stop_evt.wait(0.05) or self.stop_flag:
                    ch.stop()
                    return True
            if ch is not None and ch.get_busy():
                ch.stop()
            return True
        except Exception:
            pass
        try:
            pygame.mixer.music.load(str(target))
            pygame.mixer.music.play()
            if stop_evt.wait(0.5) or self.stop_flag:
                pygame.mixer.music.stop()
                return True
            while pygame.mixer.music.get_busy():
                if stop_evt.wait(0.05) or self.stop_flag:
                    pygame.mixer.music.stop()
                    return True
            return True
        except Exception:
            try:
                if pygame is not None and not pygame.mixer.get_init():
                    HAS_AUDIO = False
            except Exception:
                HAS_AUDIO = False
            return False

    def _start_playback_worker(self, stop_evt):
        def run():
            try:
                with self.audio_lock:
                    ensure_default_wavs()
                    if not HAS_AUDIO or (pygame is not None and not pygame.mixer.get_init()):
                        self._recover_audio(force=True)
                    while True:
                        with self.queue_lock:
                            if stop_evt.is_set() or self.stop_flag or not self.play_queue:
                                if self.play_thread is threading.current_thread():
                                    self.play_thread = None
                                return
                            j_name, j_rep, j_part, j_fb, j_dar = self.play_queue.popleft()
                            self.darurat_active = j_dar
                        j_path = self.find_file(j_name, allow_partial=j_part) if j_name else None
                        for i in range(j_rep):
                            if stop_evt.is_set() or self.stop_flag:
                                return
                            start_dt = datetime.datetime.now()
                            used_path = j_path or j_fb
                            played_ok = False
                            if j_path:
                                played_ok = self._play_single_round(j_path, stop_evt)
                            if not played_ok and not (stop_evt.is_set() or self.stop_flag):
                                used_path = j_fb
                                played_ok = self._play_single_round(j_fb, stop_evt)
                            if not played_ok and not (stop_evt.is_set() or self.stop_flag):
                                if stop_evt.wait(0.5):
                                    return
                            end_dt = datetime.datetime.now()
                            self._write_log(i + 1, j_rep, used_path, start_dt, end_dt)
                            if stop_evt.is_set() or self.stop_flag:
                                return
                            if i < j_rep - 1:
                                if stop_evt.wait(0.8) or self.stop_flag:
                                    return
                        with self.queue_lock:
                            has_more = bool(self.play_queue) and not (stop_evt.is_set() or self.stop_flag)
                        if has_more:
                            if stop_evt.wait(0.8) or self.stop_flag:
                                return
            finally:
                with self.queue_lock:
                    if self.play_stop is stop_evt:
                        self.darurat_active = False
                    if self.play_thread is threading.current_thread():
                        self.play_thread = None

        t = threading.Thread(target=run, daemon=True)
        self.play_thread = t
        t.start()

    def play(self, name, repeat=1, allow_partial=False, fallback_wav=None, is_darurat=False, queue=False):
        default_wav = str(fallback_wav or BELL_WAV)
        job = (name, max(1, int(repeat)), bool(allow_partial), default_wav, bool(is_darurat))
        if not queue:
            self.stop_all()
            with self.queue_lock:
                self.stop_flag = False
                self.darurat_active = is_darurat
                stop_evt = threading.Event()
                self.play_stop = stop_evt
                self.play_queue.append(job)
                self._start_playback_worker(stop_evt)
            return

        with self.queue_lock:
            if self.play_thread is not None and self.play_thread.is_alive() and not self.play_stop.is_set():
                self.play_queue.append(job)
                return
            self.stop_flag = False
            self.darurat_active = is_darurat
            stop_evt = threading.Event()
            self.play_stop = stop_evt
            self.play_queue.append(job)
            self._start_playback_worker(stop_evt)

    def play_instant(self, kind):
        custom = self.data.get("sounds", {}).get(kind, "")
        if kind == "Istirahat":
            fallback = BREAK_WAV
        elif kind == "MBG":
            fallback = RETURN_WAV
        else:
            fallback = BELL_WAV
        if custom:
            self.play(custom, repeat=1, allow_partial=False, fallback_wav=fallback)
        else:
            self.play(kind, repeat=1, allow_partial=True, fallback_wav=fallback)

    def test_play(self):
        a = self.e_audio.get()
        r = self._get_repeat()
        self.play("" if a == "Bel.mp3" else a, repeat=r, allow_partial=False, fallback_wav=BELL_WAV)

    def toggle_darurat(self):
        if self.darurat_active and self._is_playback_active():
            self.stop_all()
            return
        custom = self.data.get("sounds", {}).get("Darurat", "")
        self.play(custom, repeat=3, allow_partial=False, fallback_wav=SIREN_WAV, is_darurat=True)

    def stop_all(self):
        with self.queue_lock:
            self.stop_flag = True
            self.darurat_active = False
            self.play_queue.clear()
            self.play_stop.set()
        if HAS_AUDIO:
            for fn in (pygame.mixer.stop, pygame.mixer.music.stop):
                try:
                    fn()
                except Exception:
                    pass

    def open_sound_dialog(self):
        dlg = ctk.CTkToplevel(self)
        dlg.title("Atur Suara Tombol")
        dlg.geometry("560x260")
        dlg.resizable(False, False)
        dlg.configure(fg_color=C["bg"])
        dlg.transient(self)
        dlg.grab_set()
        combos = {}
        base_vals = ["Bel.mp3"] + list(self.files)
        for idx, k in enumerate(SOUND_KEYS):
            row = ctk.CTkFrame(dlg, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=(10 if idx == 0 else 6, 0))
            ctk.CTkLabel(row, text=k, width=85, anchor="w", font=("Segoe UI", 12, "bold"), text_color=C["text"]).pack(side="left")
            saved = self.data.get("sounds", {}).get(k, "")
            vals = list(base_vals)
            if saved and saved not in vals:
                vals.append(saved)
            cb = ctk.CTkComboBox(row, values=vals, width=290, fg_color=C["panel2"], state="readonly", corner_radius=8)
            cb.set(saved or "Bel.mp3")
            cb.pack(side="left", padx=(4, 6))
            combos[k] = cb

            def pick(c=cb):
                p = filedialog.askopenfilename(
                    parent=dlg, title="Pilih File Audio",
                    filetypes=[("Audio", "*.mp3 *.wav *.ogg *.flac *.m4a"), ("Semua file", "*.*")])
                if p:
                    cur = list(c.cget("values"))
                    if p not in cur:
                        cur.append(p)
                        c.configure(values=cur)
                    c.set(p)

            def test(key=k, c=cb):
                v = c.get()
                self.play("" if v == "Bel.mp3" else v, repeat=1, allow_partial=False,
                          fallback_wav=SIREN_WAV if key == "Darurat" else BELL_WAV)

            self.mkbtn(row, "...", pick, C["mute"], solid=True, height=32, width=38).pack(side="left", padx=(0, 6))
            self.mkbtn(row, "Uji", test, C["cyan"], solid=True, height=32, width=54).pack(side="left")

        btns = ctk.CTkFrame(dlg, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=18)

        def save_sounds():
            self.data["sounds"] = {
                k: ("" if cb.get() == "Bel.mp3" else cb.get())
                for k, cb in combos.items()
            }
            if self.save():
                dlg.destroy()

        self.mkbtn(btns, "Simpan", save_sounds, C["green"], solid=True, width=100, height=36).pack(side="right", padx=(6, 0))
        self.mkbtn(btns, "Batal", dlg.destroy, C["red"], solid=True, width=100, height=36).pack(side="right")

    # ---------- system ----------
    def _sync_autostart(self, on):
        if sys.platform != "win32":
            return False
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                             winreg.KEY_SET_VALUE)
        try:
            if on:
                if getattr(sys, "frozen", False):
                    cmd = '"%s" --auto' % sys.executable
                else:
                    pyw = Path(sys.executable).with_name("pythonw.exe")
                    py = str(pyw) if pyw.exists() else sys.executable
                    cmd = '"%s" "%s" --auto' % (py, os.path.abspath(__file__))
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        finally:
            winreg.CloseKey(key)
        return True

    def toggle_auto(self):
        on = bool(self.auto_sw.get())
        if sys.platform != "win32":
            messagebox.showinfo("Auto Start", "Auto Start PC hanya tersedia di Windows.")
            self.auto_sw.deselect()
            return
        self._sync_autostart(on)
        self.data["auto"] = on
        self.save()

    def export(self):
        p = filedialog.asksaveasfilename(defaultextension=".json", initialfile="jadwal-bel.json",
                                         filetypes=[("JSON", "*.json")])
        if p:
            Path(p).write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")

    def import_(self):
        p = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if not p:
            return
        try:
            d = json.loads(Path(p).read_text(encoding="utf-8"))
            norm = self.normalize_data(d)
            if norm is None:
                raise ValueError("Invalid structure")
        except Exception:
            return messagebox.showerror("Import gagal", "File jadwal tidak valid.")
        prev_data = self.data
        norm["version"] = DATA_VERSION
        self.data = norm
        if not self.save():
            self.data = prev_data
            self.refresh_days()
            self.refresh_table()
            return
        self.scan_folder()
        self.refresh_days()
        self.refresh_table()
        self.clear_form()

    def show_info(self):
        messagebox.showinfo("Info", "Bel Sekolah Pro\nbahyudinnor.myr.id\n\n"
                            "Jadwal disimpan di:\n%s\n\n"
                            "Biarkan aplikasi tetap berjalan agar bel berbunyi." % DATA_FILE)

    # ---------- scheduler ----------
    def is_in_table(self, idx, item):
        iid = str(idx)
        if not self.tree.exists(iid):
            return False
        vals = self.tree.item(iid, "values")
        return bool(vals) and vals[0] == item.get("t") and vals[1] == item.get("n")

    def on_close(self):
        if messagebox.askyesno("Konfirmasi Keluar", "Tutup Bel Sekolah Pro?\nBel otomatis tidak akan berbunyi jika aplikasi ditutup."):
            self.stop_all()
            set_keep_awake(False)
            self.destroy()

    def tick(self):
        try:
            if not HAS_AUDIO:
                self._recover_audio()
            now = datetime.datetime.now()
            today_date = now.date()
            if today_date != self.played_date:
                self.played_date = today_date
                self.played_today.clear()
            hm = now.strftime("%H:%M")
            if hm != self.last_min:
                self.last_min = hm
                self.update_summary(now)
            wd = now.weekday()
            if self.data["enabled"][wd]:
                for idx, it in enumerate(self.data["items"][wd]):
                    key = (it.get("t"), it.get("n"))
                    if it.get("t") == hm and key not in self.played_today:
                        if wd != self.sel_day or self.is_in_table(idx, it):
                            note = it.get("n", "").lower()
                            if "istirahat" in note:
                                fallback = BREAK_WAV
                            elif "mbg" in note:
                                fallback = RETURN_WAV
                            else:
                                fallback = BELL_WAV
                            self.play(it.get("a", ""), it.get("r", 1), allow_partial=False, fallback_wav=fallback, queue=True)
                            self.played_today.add(key)
        except Exception as e:
            self._log_tick_error(e)
        finally:
            try:
                self.after(1000, self.tick)
            except Exception:
                pass


if __name__ == "__main__":
    if not acquire_single_instance():
        _focus_existing_window()
        if sys.stdout:
            print("Bel Sekolah Pro sudah berjalan.", flush=True)
        sys.exit(0)
    try:
        App().mainloop()
    finally:
        release_single_instance()
