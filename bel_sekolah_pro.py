"""Bel Sekolah Pro - aplikasi desktop (Python, CustomTkinter, pygame)."""
import datetime
import json
import math
import os
import struct
import sys
import threading
import time
import wave
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import customtkinter as ctk

try:
    import pygame
    pygame.mixer.init()
    HAS_AUDIO = True
except Exception:
    HAS_AUDIO = False

APP_NAME = "BelSekolahPro"
DATA_DIR = Path.home() / ".bel_sekolah_pro"
DATA_FILE = DATA_DIR / "data.json"
LOG_FILE = DATA_DIR / "log.txt"
BELL_WAV = DATA_DIR / "bell.wav"
SIREN_WAV = DATA_DIR / "siren.wav"
DATA_VERSION = 2
SOUND_KEYS = ("Masuk", "Istirahat", "Pulang", "Darurat")
LEGACY_SEED = {
    ("07:00", "Bel Masuk", "Masuk"),
    ("09:30", "Istirahat", "Istirahat"),
    ("10:00", "Masuk Kembali", "Masuk"),
    ("12:30", "Bel Pulang", "Pulang"),
}
DAYS = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
AUDIO_EXT = (".mp3", ".wav", ".ogg", ".flac", ".m4a")


C = dict(bg="#150a33", panel="#1d1046", panel2="#241457", line="#3b2a85",
         tab="#4d34a3", tab_on="#7a55d8", cyan="#4fd3f7", amber="#ffb81f",
         pink="#ff4fd1", red="#f2655a", green="#2fe38a", text="#e9e4ff",
         mute="#8c80c4")


def _write_wav(path, samples, rate=22050):
    """Write 16-bit mono PCM samples to a WAV file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(struct.pack("<" + "h" * len(samples), *samples))


def ensure_default_wavs():
    """Create default bell.wav and siren.wav if missing."""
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


def default_sounds():
    return {k: "" for k in SOUND_KEYS}


def default_data():
    return {"version": DATA_VERSION, "enabled": [1] * 7, "items": [[] for _ in range(7)],
            "folder": "", "auto": False, "sounds": default_sounds()}


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        self.title("Bel Sekolah Professional | bahyudinnor.myr.id")
        self.geometry("1100x680")
        self.minsize(980, 600)
        self.configure(fg_color=C["bg"])
        ensure_default_wavs()
        set_keep_awake(True)
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.files = {}
        self.locked = False
        now = datetime.datetime.now()
        self.sel_day = now.weekday()
        self.sel_idx = None
        self.last_min = now.strftime("%H:%M")
        self.played_date = now.date()
        self.played_today = set()
        self.stop_flag = False
        self.play_stop = threading.Event()
        self.play_thread = None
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
        self.apply_lock()
        if self.data.get("auto") and sys.platform == "win32":
            self._sync_autostart(True)
        if "--auto" in sys.argv:
            self.after(50, self.iconify)
        self.tick()

    # ---------- data ----------
    def normalize_data(self, d):
        if not (isinstance(d, dict)
                and isinstance(d.get("items"), list) and len(d["items"]) == 7
                and isinstance(d.get("enabled"), list) and len(d["enabled"]) == 7):
            return None
        base = default_data()
        base.update(d)
        base["version"] = int(d.get("version", 1)) if isinstance(d.get("version", 1), int) else 1
        base["items"] = [
            [
                {"t": str(it["t"]), "n": str(it["n"]),
                 "a": str(it.get("a", "")), "r": max(1, int(it.get("r", 1)))}
                for it in day if isinstance(it, dict) and "t" in it and "n" in it
            ]
            if isinstance(day, list) else []
            for day in base["items"]
        ]
        base["enabled"] = [1 if e else 0 for e in base["enabled"]]
        raw_sounds = d.get("sounds") if isinstance(d.get("sounds"), dict) else {}
        base["sounds"] = {k: str(raw_sounds.get(k, "") or "") for k in SOUND_KEYS}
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
        self.grid_rowconfigure(1, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=20, pady=(14, 8))
        head.grid_columnconfigure(1, weight=1)
        left = ctk.CTkFrame(head, fg_color="transparent")
        left.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(left, text="BEL SEKOLAH PRO", font=("Segoe UI", 30, "bold"),
                     text_color=C["cyan"]).pack(anchor="w")
        self.status = ctk.CTkLabel(left, text="", font=("Segoe UI", 12, "bold"))
        self.status.pack(anchor="w")
        mid = ctk.CTkFrame(head, fg_color="transparent")
        mid.grid(row=0, column=1)
        self.clock = ctk.CTkLabel(mid, text="--:--:--", font=("Consolas", 44, "bold"),
                                  text_color=C["cyan"])
        self.clock.pack()
        self.dayname = ctk.CTkLabel(mid, text="", font=("Segoe UI", 15, "bold"),
                                    text_color=C["amber"])
        self.dayname.pack()
        right = ctk.CTkFrame(head, fg_color="transparent")
        right.grid(row=0, column=2, sticky="e")
        self.mkbtn(right, "INFO", self.show_info, C["cyan"]).pack(side="left", padx=3)
        self.lock_btn = self.mkbtn(right, "BUKA KUNCI", self.toggle_lock, C["red"])
        self.lock_btn.pack(side="left", padx=3)

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=20)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.build_left(body)
        self.build_center(body)
        self.build_editor(body)

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.grid(row=2, column=0, sticky="ew", padx=20, pady=6)
        ctk.CTkLabel(foot, text="© 2026 Bahyudin Nor, S.Pd.I | Professional School Bell System",
                     font=("Segoe UI", 10), text_color=C["mute"]).pack(side="left")
        ctk.CTkLabel(foot, text="Support Developer", font=("Segoe UI", 10, "bold"),
                     text_color=C["cyan"]).pack(side="right")

    def mkbtn(self, parent, text, cmd, color, solid=False, height=32, **kw):
        return ctk.CTkButton(parent, text=text, command=cmd, corner_radius=3, height=height,
                             fg_color=color if solid else "transparent",
                             hover_color="#3a2a80" if not solid else color,
                             text_color="white" if solid else color,
                             border_width=0 if solid else 1, border_color=color,
                             font=("Segoe UI", 12, "bold" if solid else "normal"), **kw)

    def group(self, parent, title):
        f = ctk.CTkFrame(parent, fg_color="transparent", border_width=1,
                         border_color=C["line"], corner_radius=3)
        f.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(f, text=title, font=("Segoe UI", 12), text_color="#b9aef0").pack(
            anchor="w", padx=10, pady=(6, 4))
        return f

    def build_left(self, body):
        col = ctk.CTkFrame(body, fg_color="transparent", width=190)
        col.grid(row=0, column=0, sticky="ns", padx=(0, 14))
        g1 = self.group(col, "1. Folder Audio")
        self.folder_lbl = ctk.CTkLabel(g1, text="", fg_color=C["tab_on"], corner_radius=2,
                                       height=26, anchor="w", font=("Segoe UI", 11))
        self.folder_lbl.pack(fill="x", padx=10, pady=(0, 6))
        self.b_pick = ctk.CTkButton(g1, text="Pilih Folder", command=self.pick_folder,
                                    fg_color=C["panel2"], border_width=1, border_color=C["line"],
                                    corner_radius=3, text_color="#a79bdc")
        self.b_pick.pack(fill="x", padx=10, pady=(0, 6))
        self.b_refresh = ctk.CTkButton(g1, text="Refresh List", command=self.scan_folder,
                                       fg_color=C["panel2"], border_width=1, border_color=C["line"],
                                       corner_radius=3, text_color="#a79bdc")
        self.b_refresh.pack(fill="x", padx=10, pady=(0, 10))
        g2 = self.group(col, "2. Sistem")
        self.auto_sw = ctk.CTkSwitch(g2, text="Auto Start PC", command=self.toggle_auto,
                                     progress_color="#1b8f5a", text_color=C["mute"])
        self.auto_sw.pack(anchor="w", padx=10, pady=(0, 10))
        if self.data.get("auto"):
            self.auto_sw.select()
        g3 = self.group(col, "3. Putar Instan")
        ctk.CTkLabel(g3, text="Putar Instan:", font=("Segoe UI", 11)).pack(anchor="w", padx=10)
        for k in ("Masuk", "Istirahat", "Pulang"):
            self.mkbtn(g3, "🔔  " + k, lambda k=k: self.play_instant(k), C["cyan"]).pack(
                fill="x", padx=10, pady=(4, 0))
        self.b_sounds = self.mkbtn(g3, "Atur Suara", self.open_sound_dialog, C["amber"])
        self.b_sounds.pack(fill="x", padx=10, pady=(8, 10))
        self.mkbtn(col, "🔔  DARURAT", self.toggle_darurat, C["red"], solid=True, height=38).pack(
            side="bottom", fill="x")

    def build_center(self, body):
        col = ctk.CTkFrame(body, fg_color="transparent")
        col.grid(row=0, column=1, sticky="nsew")
        col.grid_columnconfigure(0, weight=1)
        col.grid_rowconfigure(1, weight=1)
        tabs = ctk.CTkFrame(col, fg_color=C["tab"], corner_radius=0)
        tabs.grid(row=0, column=0, sticky="ew")
        self.day_btns, self.day_sw = [], []
        for i, name in enumerate(DAYS):
            tabs.grid_columnconfigure(i, weight=1, uniform="d")
            b = ctk.CTkButton(tabs, text=name, corner_radius=0, fg_color=C["tab"],
                              hover_color=C["tab_on"], height=30,
                              command=lambda i=i: self.select_day(i))
            b.grid(row=0, column=i, sticky="ew")
            s = ctk.CTkSwitch(tabs, text="", width=44, progress_color="#1b8f5a",
                              command=lambda i=i: self.toggle_day(i))
            s.grid(row=1, column=i, pady=(2, 6))
            self.day_btns.append(b)
            self.day_sw.append(s)
        wrap = ctk.CTkFrame(col, fg_color=C["panel"], corner_radius=0)
        wrap.grid(row=1, column=0, sticky="nsew")
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)
        st = ttk.Style()
        st.theme_use("clam")
        st.configure("Treeview", background=C["panel"], fieldbackground=C["panel"],
                     foreground=C["text"], rowheight=30, borderwidth=0, font=("Segoe UI", 11))
        st.configure("Treeview.Heading", background=C["panel"], foreground="#b9aef0",
                     relief="flat", font=("Segoe UI", 11))
        st.map("Treeview", background=[("selected", "#3a2790")], foreground=[("selected", "white")])
        st.map("Treeview.Heading", background=[("active", C["panel"])])
        self.tree = ttk.Treeview(wrap, columns=("t", "n", "a", "r"), show="headings",
                                 selectmode="browse")
        for c, txt, w in (("t", "Jam", 80), ("n", "Keterangan", 260), ("a", "File Audio", 220),
                          ("r", "Ulang", 70)):
            self.tree.heading(c, text=txt, anchor="w")
            self.tree.column(c, width=w, anchor="w")
        self.tree.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        bar = ctk.CTkFrame(col, fg_color=C["panel2"], corner_radius=0)
        bar.grid(row=2, column=0, sticky="ew")
        self.summary_lbl = ctk.CTkLabel(bar, text="Jadwal hari ini: 0 waktu | Berikutnya: -",
                                        font=("Segoe UI", 11), text_color=C["cyan"], anchor="w")
        self.summary_lbl.pack(side="left", fill="x", expand=True, padx=10, pady=4)
        self.b_apply_all = self.mkbtn(bar, f"Set Semua Waktu ({DAYS[self.sel_day]})",
                                      self.apply_day_to_all, C["amber"], height=26)
        self.b_apply_all.pack(side="right", padx=(0, 8), pady=4)

    def build_editor(self, body):
        col = ctk.CTkFrame(body, fg_color="transparent", border_width=1,
                           border_color=C["line"], corner_radius=3, width=240)
        col.grid(row=0, column=2, sticky="ns", padx=(14, 0))
        ctk.CTkLabel(col, text="4. Editor Jadwal", font=("Segoe UI", 12),
                     text_color="#b9aef0").pack(anchor="w", padx=10, pady=(8, 4))
        lab = lambda t: ctk.CTkLabel(col, text=t, font=("Segoe UI", 12, "bold")).pack(
            anchor="w", padx=10, pady=(4, 2))
        lab("Waktu (HH:MM)")
        row = ctk.CTkFrame(col, fg_color="transparent")
        row.pack(fill="x", padx=10)
        self.e_hh = ctk.CTkEntry(row, width=70, placeholder_text="07", justify="center",
                                 fg_color=C["panel2"])
        self.e_hh.pack(side="left")
        ctk.CTkLabel(row, text=" : ").pack(side="left")
        self.e_mm = ctk.CTkEntry(row, width=70, placeholder_text="00", justify="center",
                                 fg_color=C["panel2"])
        self.e_mm.pack(side="left")
        lab("Keterangan")
        self.e_note = ctk.CTkEntry(col, fg_color=C["panel2"])
        self.e_note.pack(fill="x", padx=10)
        lab("File Audio")
        self.e_audio = ctk.CTkComboBox(col, values=["(Bunyi bawaan)"], fg_color=C["panel2"],
                                       state="readonly")
        self.e_audio.pack(fill="x", padx=10)
        rep = ctk.CTkFrame(col, fg_color="transparent")
        rep.pack(fill="x", padx=10, pady=8)
        self.c_rep = ctk.CTkCheckBox(rep, text="Ulangi?", width=80)
        self.c_rep.pack(side="left")
        self.e_rep = ctk.CTkEntry(rep, width=50, justify="center", fg_color=C["panel2"])
        self.e_rep.insert(0, "2")
        self.e_rep.pack(side="right")
        self.b_save = self.mkbtn(col, "SIMPAN JADWAL", self.save_item, C["green"])
        self.b_save.pack(fill="x", padx=10, pady=3)
        self.b_del = self.mkbtn(col, "HAPUS TERPILIH", self.delete_item, C["red"])
        self.b_del.pack(fill="x", padx=10, pady=3)
        self.b_new = self.mkbtn(col, "BARU / KOSONGKAN", self.clear_form, C["mute"])
        self.b_new.pack(fill="x", padx=10, pady=3)
        self.mkbtn(col, "TEST PLAY", self.test_play, C["cyan"]).pack(fill="x", padx=10, pady=(8, 3))
        self.mkbtn(col, "Export Data", self.export, C["pink"], solid=True).pack(
            fill="x", padx=10, pady=3)
        self.b_import = self.mkbtn(col, "Import Data", self.import_, C["mute"])
        self.b_import.pack(fill="x", padx=10, pady=3)
        self.b_reset = self.mkbtn(col, "Reset Data", self.reset_data, C["red"])
        self.b_reset.pack(fill="x", padx=10, pady=3)
        self.editor_widgets = [self.e_hh, self.e_mm, self.e_note, self.e_audio, self.c_rep,
                               self.e_rep, self.b_save, self.b_del, self.b_new, self.b_import,
                               self.b_reset, self.b_pick, self.b_refresh, self.b_sounds,
                               self.b_apply_all, self.auto_sw]

    # ---------- state ----------
    def toggle_lock(self):
        self.locked = not self.locked
        self.apply_lock()

    def apply_lock(self):
        st = "disabled" if self.locked else "normal"
        for w in self.editor_widgets + self.day_sw:
            try:
                w.configure(state=st)
            except Exception:
                pass
        if not self.locked:
            self.e_audio.configure(state="readonly")
        self.lock_btn.configure(text="BUKA KUNCI" if self.locked else "KUNCI")
        self.status.configure(text="Status: TERKUNCI" if self.locked else "Status: AKTIF",
                              text_color=C["red"] if self.locked else C["green"])

    def refresh_days(self):
        today = datetime.datetime.now().weekday()
        for i, (b, s) in enumerate(zip(self.day_btns, self.day_sw)):
            b.configure(fg_color=C["tab_on"] if i == self.sel_day else C["tab"],
                        text_color=C["amber"] if i == today else "white")
            s.select() if self.data["enabled"][i] else s.deselect()
        self.b_apply_all.configure(text=f"Set Semua Waktu ({DAYS[self.sel_day]})")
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
            nxt = f"{nxt_item['t']} {nxt_item['n']}" if nxt_item else "-"
        prefix = "Jadwal hari ini" if self.sel_day == today else f"Jadwal {DAYS[self.sel_day]}"
        self.summary_lbl.configure(text=f"{prefix}: {len(day_items)} waktu | Berikutnya: {nxt}")

    def refresh_table(self):
        self.tree.delete(*self.tree.get_children())
        items = self.data["items"][self.sel_day]
        order = sorted(range(len(items)), key=lambda k: items[k]["t"])
        for k in order:
            it = items[k]
            self.tree.insert("", "end", iid=str(k), values=(
                it["t"], it["n"], it.get("a") or "(Bunyi bawaan)",
                "x%d" % it["r"] if it["r"] > 1 else "-"))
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
        self.e_audio.set(it.get("a") or "(Bunyi bawaan)")
        if it["r"] > 1:
            self.c_rep.select()
        else:
            self.c_rep.deselect()
        self.set_entry(self.e_rep, str(max(it["r"], 2)))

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
        self.e_audio.set("(Bunyi bawaan)")
        self.c_rep.deselect()
        if self.tree.selection():
            self.tree.selection_remove(self.tree.selection())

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
        a = "" if a == "(Bunyi bawaan)" else a
        r = 1
        if self.c_rep.get():
            try:
                r = max(2, min(9, int(self.e_rep.get())))
            except ValueError:
                r = 2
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
        self.e_audio.configure(values=["(Bunyi bawaan)"] + list(self.files))

    def find_file(self, name, allow_partial=False):
        if not name or name == "(Bunyi bawaan)":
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
        return bool(self.play_thread and self.play_thread.is_alive())

    def _write_log(self, idx, total, filepath, start_dt, end_dt):
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            line = (f"[{end_dt:%Y-%m-%d %H:%M:%S}] Putaran {idx}/{total} | "
                    f"File: {os.path.basename(str(filepath))} | "
                    f"Mulai: {start_dt:%H:%M:%S}.{start_dt.microsecond // 1000:03d} | "
                    f"Selesai: {end_dt:%H:%M:%S}.{end_dt.microsecond // 1000:03d}\n")
            with LOG_FILE.open("a", encoding="utf-8") as f:
                f.write(line)
        except Exception:
            pass

    def _play_single_round(self, target, stop_evt):
        """Play one round of target via Sound (or mixer.music fallback). Returns True if played."""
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
            return False

    def play(self, name, repeat=1, allow_partial=False, fallback_wav=None, is_darurat=False):
        self.stop_all()
        self.stop_flag = False
        self.darurat_active = is_darurat
        stop_evt = threading.Event()
        self.play_stop = stop_evt
        default_wav = str(fallback_wav or BELL_WAV)
        path = self.find_file(name, allow_partial=allow_partial) if name else None
        repeat = max(1, int(repeat))

        def run():
            try:
                with self.audio_lock:
                    ensure_default_wavs()
                    for i in range(repeat):
                        if stop_evt.is_set() or self.stop_flag:
                            return
                        start_dt = datetime.datetime.now()
                        used_path = path or default_wav
                        played_ok = False
                        if path:
                            played_ok = self._play_single_round(path, stop_evt)
                        if not played_ok and not (stop_evt.is_set() or self.stop_flag):
                            used_path = default_wav
                            played_ok = self._play_single_round(default_wav, stop_evt)
                        if not played_ok and not (stop_evt.is_set() or self.stop_flag):
                            if stop_evt.wait(0.5):
                                return
                        end_dt = datetime.datetime.now()
                        self._write_log(i + 1, repeat, used_path, start_dt, end_dt)
                        if stop_evt.is_set() or self.stop_flag:
                            return
                        if i < repeat - 1:
                            if stop_evt.wait(0.8) or self.stop_flag:
                                return
            finally:
                if self.play_stop is stop_evt:
                    self.darurat_active = False

        t = threading.Thread(target=run, daemon=True)
        self.play_thread = t
        t.start()

    def play_instant(self, kind):
        custom = self.data.get("sounds", {}).get(kind, "")
        if custom:
            self.play(custom, repeat=1, allow_partial=False, fallback_wav=BELL_WAV)
        else:
            self.play(kind, repeat=1, allow_partial=True, fallback_wav=BELL_WAV)

    def test_play(self):
        a = self.e_audio.get()
        r = 1
        if self.c_rep.get():
            try:
                r = max(2, min(9, int(self.e_rep.get())))
            except ValueError:
                r = 2
        self.play("" if a == "(Bunyi bawaan)" else a, repeat=r, allow_partial=False, fallback_wav=BELL_WAV)

    def toggle_darurat(self):
        if self.darurat_active and self._is_playback_active():
            self.stop_all()
            return
        custom = self.data.get("sounds", {}).get("Darurat", "")
        self.play(custom, repeat=3, allow_partial=False, fallback_wav=SIREN_WAV, is_darurat=True)

    def stop_all(self):
        self.stop_flag = True
        self.darurat_active = False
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
        base_vals = ["(Bunyi bawaan)"] + list(self.files)
        for idx, k in enumerate(SOUND_KEYS):
            row = ctk.CTkFrame(dlg, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=(10 if idx == 0 else 6, 0))
            ctk.CTkLabel(row, text=k, width=85, anchor="w", font=("Segoe UI", 12, "bold")).pack(side="left")
            saved = self.data.get("sounds", {}).get(k, "")
            vals = list(base_vals)
            if saved and saved not in vals:
                vals.append(saved)
            cb = ctk.CTkComboBox(row, values=vals, width=290, fg_color=C["panel2"], state="readonly")
            cb.set(saved or "(Bunyi bawaan)")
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
                self.play("" if v == "(Bunyi bawaan)" else v, repeat=1, allow_partial=False,
                          fallback_wav=SIREN_WAV if key == "Darurat" else BELL_WAV)

            self.mkbtn(row, "...", pick, C["mute"], height=28, width=38).pack(side="left", padx=(0, 6))
            self.mkbtn(row, "Uji", test, C["cyan"], height=28, width=54).pack(side="left")

        btns = ctk.CTkFrame(dlg, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=18)

        def save_sounds():
            self.data["sounds"] = {
                k: ("" if cb.get() == "(Bunyi bawaan)" else cb.get())
                for k, cb in combos.items()
            }
            if self.save():
                dlg.destroy()

        self.mkbtn(btns, "Simpan", save_sounds, C["green"], width=100).pack(side="right", padx=(6, 0))
        self.mkbtn(btns, "Batal", dlg.destroy, C["red"], width=100).pack(side="right")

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
        now = datetime.datetime.now()
        self.clock.configure(text=now.strftime("%H:%M:%S"))
        self.dayname.configure(text=DAYS[now.weekday()].upper())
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
                        self.played_today.add(key)
                        self.play(it.get("a", ""), it.get("r", 1), allow_partial=False, fallback_wav=BELL_WAV)
                        break
        self.after(1000, self.tick)


if __name__ == "__main__":
    App().mainloop()
