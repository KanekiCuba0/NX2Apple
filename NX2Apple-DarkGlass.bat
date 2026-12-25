@echo off
cd /d "%~dp0frontend-qt"
py -3 -m pip install --quiet PySide6 lz4 capstone fonttools zbic pillow
start "" pyw -3 -m nspb_qt
