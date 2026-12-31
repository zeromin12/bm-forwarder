@echo off
cd /d "%~dp0"
py -m pip install -r requirements.txt uvicorn pyinstaller || goto gagal
py -m PyInstaller --onefile --name BMForwarder --add-data "index.html;." --collect-data tzdata --collect-submodules uvicorn desktop.py || goto gagal
copy .env.example dist\.env.example
echo Selesai: dist\BMForwarder.exe
pause
exit /b
:gagal
echo Gagal. Pastikan Python 3.12 sudah terpasang.
pause
