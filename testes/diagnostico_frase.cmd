@echo off
rem Diagnostico de uma frase com varios comandos. Uso:
rem   testes\diagnostico_frase.cmd
rem   testes\diagnostico_frase.cmd "abra o youtube e pesquise sobre gatos e abra o vscode"
rem   testes\diagnostico_frase.cmd --fake | --executar | --negar
setlocal
chcp 65001 >nul
set "RAIZ=%~dp0.."
set "PY=%USERPROFILE%\.platformio\penv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
set "PYTHONPATH=%RAIZ%"
set "PYTHONUTF8=1"
"%PY%" -X utf8 "%~dp0diagnostico_frase.py" %*
endlocal