@echo off
chcp 65001 >nul
title Tracker Telemetry API
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python nao encontrado neste computador.
  echo Instale em https://www.python.org/downloads/ marcando a opcao "Add python.exe to PATH" e rode este arquivo de novo.
  pause
  exit /b 1
)
if not exist .venv (
  echo Primeira vez: preparando o ambiente, pode levar um minuto...
  python -m venv .venv
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r requirements.txt
)
echo.
echo Tracker Telemetry API no ar em http://127.0.0.1:5000
echo O navegador vai abrir sozinho. Para encerrar, feche esta janela.
start "" http://127.0.0.1:5000
.venv\Scripts\python -m flask --app app run
pause
