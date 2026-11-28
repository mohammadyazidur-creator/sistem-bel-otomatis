# Bel Sekolah Pro

Aplikasi desktop bel sekolah otomatis untuk Windows berbasis Python (`CustomTkinter` + `pygame` + `ttk.Treeview`).

## Struktur File Projek

- `bel_sekolah_pro.py` — kode utama aplikasi desktop.
- `requirements.txt` — daftar paket Python yang dibutuhkan (`customtkinter>=5.2`, `pygame>=2.5`).
- `build_exe.bat` — skrip untuk mem-build aplikasi menjadi file `.exe` mandiri memakai PyInstaller.
- `%USERPROFILE%\.bel_sekolah_pro\` — folder data lokal yang dibuat otomatis saat aplikasi dijalankan:
  - `data.json` — penyimpanan jadwal (Senin–Minggu), status hari aktif, folder audio, suara tombol, dan status Auto Start.
  - `bell.wav` & `siren.wav` — suara bel dan sirine bawaan (dibuat otomatis).
  - `log.txt` — catatan putaran pemutaran audio dan log error jika terjadi kendala.

---

## 1. Cara Menjalankan di PC Baru (Lewat Python)

1. **Instal Python 3.12** (Windows):
   - Unduh dari [python.org](https://www.python.org/downloads/) atau lewat `winget`:
     ```powershell
     winget install --id Python.Python.3.12 -e --source winget --scope user
     ```
   - Jika memasang lewat installer `.exe`, pastikan mencentang **Add Python to PATH**.
   - Tutup lalu buka ulang terminal/IDE setelah instalasi agar `python` terbaca.

2. **Pasang dependensi:**
   Buka terminal di folder projek (`D:\projek`), lalu jalankan:
   ```powershell
   pip install -r requirements.txt
   ```

3. **Jalankan aplikasi:**
   ```powershell
   python bel_sekolah_pro.py
   ```
   *(Jika perintah `python` masih mengarah ke pintasan Microsoft Store, jalankan dengan jalur lengkap:)*
   ```powershell
   & "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" bel_sekolah_pro.py
   ```

---

## 2. Cara Membuat File `.exe` (Tanpa Perlu Instal Python di PC Target)

1. Pastikan Python dan koneksi internet tersedia untuk memasang PyInstaller.
2. Jalankan `build_exe.bat` (klik 2x atau lewat terminal):
   ```bat
   build_exe.bat
   ```
3. Hasilnya berada di `dist\BelSekolahPro.exe`.
4. Untuk memindahkan ke PC lain, cukup salin `BelSekolahPro.exe` bersama folder audio dan file `.json` jadwal Anda.

---

## 3. Cara Pindah ke PC Lain (Migrasi Data & Audio)

1. **Salin data jadwal** dengan salah satu cara:
   - Di aplikasi lama klik **Export Data** → simpan file `.json`, lalu di aplikasi PC baru klik **Import Data**; **atau**
   - Salin langsung file `%USERPROFILE%\.bel_sekolah_pro\data.json` ke folder user yang sama di PC baru.
2. **Salin folder file audio** (`.mp3`/`.wav`) Anda ke PC baru.
3. **Di PC baru, buka aplikasi lalu lakukan penyesuaian ini:**
   - Klik **Pilih Folder** untuk mengarahkan ulang ke folder audio di PC baru, lalu klik **Refresh List**.
   - Jika memakai **Atur Suara** dengan file di luar folder audio, pilih ulang file tersebut di dialog **Atur Suara**.
   - Matikan lalu nyalakan ulang saklar **Auto Start PC** agar Windows Registry di PC baru mendaftarkan lokasi aplikasi yang baru.
   - Uji memakai **TEST PLAY** dan **DARURAT** untuk memastikan suara keluar di speaker PC baru.

---

## 4. Panduan Pemakaian Singkat

1. **Atur Folder Audio:** Klik **Pilih Folder** → pilih folder berisi file `.mp3`/`.wav` → klik **Refresh List**.
2. **Tambah / Edit Jadwal:**
   - Pilih tab hari (`Senin`–`Minggu`) dan pastikan saklar hari di bawah nama hari dalam posisi **ON**.
   - Isi **Waktu (HH:MM)**, **Keterangan**, dan pilih **File Audio** (atau `(Bunyi bawaan)`).
   - Centang **Ulangi?** dan isi angka `1–9` (atau biarkan tidak dicentang untuk 1 kali bunyi), lalu klik **SIMPAN JADWAL**.
   - Gunakan **Set Semua Waktu (\<Hari\>)** di kanan bawah tabel jika ingin menyalin seluruh jadwal hari yang sedang dibuka ke semua hari (Senin–Minggu).
3. **Putar Manual & Darurat:**
   - Tombol **Masuk**, **Istirahat**, **Pulang** memutar audio instan (dapat disesuaikan lewat **Atur Suara**).
   - Tombol **DARURAT** memutar suara darurat 3 kali; tekan **DARURAT** lagi untuk menghentikan semua suara yang sedang berjalan.
4. **Kunci Editor & Auto Start:**
   - Klik **KUNCI** agar jadwal tidak terubah secara tidak sengaja.
   - Aktifkan **Auto Start PC** agar aplikasi otomatis menyala setiap kali Windows login (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`).

---

## 5. Pemecahan Masalah Umum

- **Aplikasi tidak membuka jendela baru saat diklik lagi:** Aplikasi memakai proteksi *single-instance*; hanya 1 proses yang boleh berjalan agar bel tidak berbunyi ganda. Jika sudah aktif, membuka ulang akan menampilkan jendela yang sedang berjalan.
- **Error `Python was not found` di terminal IDE:** Tutup lalu buka ulang IDE setelah instalasi Python, atau jalankan lewat `"$env:LOCALAPPDATA\Programs\Python\Python312\python.exe" bel_sekolah_pro.py`.
- **Cek riwayat bunyi atau error:** Buka `%USERPROFILE%\.bel_sekolah_pro\log.txt`.
