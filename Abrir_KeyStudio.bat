@echo off
setlocal
cd /d "%~dp0"
title KeyStudio
where py >nul 2>&1
if not errorlevel 1 (
    py -3 -c "import tkinter" >nul 2>&1
    if not errorlevel 1 (
        py -3 KeyStudio.py
        if errorlevel 1 pause
        exit /b
    )
)
where python >nul 2>&1
if not errorlevel 1 (
    python -c "import tkinter" >nul 2>&1
    if not errorlevel 1 (
        python KeyStudio.py
        if errorlevel 1 pause
        exit /b
    )
)
echo Python 3 con Tkinter no se encuentra disponible.
echo Si ya tienes Python de RLBot, abre este archivo desde su entorno.
echo Puedes instalar Python desde https://www.python.org/downloads/ con Tcl/Tk.
pause
