@echo off
setlocal
cd /d "%~dp0"
title KeyStudio - Diagnostico de solo lectura
where py >nul 2>&1
if not errorlevel 1 (
    py -3 scan.py "%~dp0KeyStudio_Diagnostico.json"
    if not errorlevel 1 goto listo
)
where python >nul 2>&1
if not errorlevel 1 (
    python scan.py "%~dp0KeyStudio_Diagnostico.json"
    if not errorlevel 1 goto listo
)
echo No se encontro Python o fallo el diagnostico.
pause
exit /b 1
:listo
echo.
echo Diagnostico guardado localmente. Revisa el contenido antes de compartirlo.
pause
