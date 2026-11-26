@echo off
rem Instala o Gravador de Tela Local (atalhos na Área de Trabalho e no Menu Iniciar).
rem Precisa de Python 3.12+ e FFmpeg instalados (veja o README.md).
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\build.ps1"
if errorlevel 1 (
    echo.
    echo A instalação falhou. Leia a mensagem acima.
) else (
    echo.
    echo Pronto! Abra o "Gravador de Tela Local" pela Área de Trabalho ou pelo Menu Iniciar.
)
pause
