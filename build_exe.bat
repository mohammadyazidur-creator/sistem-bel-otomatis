@echo off
pip install -r requirements.txt pyinstaller
pyinstaller --noconsole --onefile --collect-all customtkinter --name BelSekolahPro bel_sekolah_pro.py
echo Selesai. Hasil: dist\BelSekolahPro.exe
pause
