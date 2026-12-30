@echo off
setlocal
set "ROOT=C:\Users\Ajent\IdeaProjects\CROMOS_ALFA"
set "PENV_PY=%USERPROFILE%\.platformio\penv\Scripts\python.exe"
set "PATH=C:\msys64\ucrt64\bin;%PATH%"
set "PYTHONUTF8=1"
set "PYTHONPATH=%ROOT%"

cd /d "%ROOT%"
if not exist "%ROOT%\data\notas" mkdir "%ROOT%\data\notas"

"%PENV_PY%" -X utf8 -m cromos_alfa.main %*
