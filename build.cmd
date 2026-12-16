@echo off
rem Builds dist\POE2-Map-Reveal.exe
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name POE2-Map-Reveal --icon "%~dp0icon.ico" --add-data "%~dp0poe2mapreveal\ui;poe2mapreveal\ui" --specpath build run.py
