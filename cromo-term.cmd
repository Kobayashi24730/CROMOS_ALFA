
@echo off
setlocal

set "ROOT=C:\Users\Ajent\IdeaProjects\cromo_term"
set "PENV_PY=%USERPROFILE%\.platformio\penv\Scripts\python.exe"

if not exist "%ROOT%\cromo_term\main.py" (
    echo [ERRO] Arquivo principal nao encontrado:
    echo %ROOT%\cromo_term\main.py
    pause
    exit /b 1
)

if not exist "%PENV_PY%" (
    echo [ERRO] Interpretador Python nao encontrado:
    echo %PENV_PY%
    pause
    exit /b 1
)

set "PATH=C:\msys64\ucrt64\bin;%PATH%"
set "PYTHONUTF8=1"
set "PYTHONPATH=%ROOT%"

cd /d "%ROOT%"

if not exist "%ROOT%\data\notas" mkdir "%ROOT%\data\notas"

"%PENV_PY%" -X utf8 -m cromo_term.main %*

set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo [ERRO] CROMO_TERM encerrou com codigo %EXIT_CODE%.
)

exit /b %EXIT_CODE%
