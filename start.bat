@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || goto :failed
set "PYTHONUTF8=1"
set "CONDA_BAT="
for /f "delims=" %%I in ('where conda.bat 2^>nul') do if not defined CONDA_BAT set "CONDA_BAT=%%I"
if not defined CONDA_BAT for /f "delims=" %%I in ('where conda.exe 2^>nul') do (
    if exist "%%~dpI..\condabin\conda.bat" set "CONDA_BAT=%%~dpI..\condabin\conda.bat"
)
if not defined CONDA_BAT for %%I in ("%USERPROFILE%" "%LOCALAPPDATA%" "%ProgramData%") do (
    for %%J in (anaconda3 miniconda3 miniforge3) do if exist "%%~I\%%J\condabin\conda.bat" set "CONDA_BAT=%%~I\%%J\condabin\conda.bat"
)
if not defined CONDA_BAT (
    echo Conda not found. Run start.bat from Anaconda Prompt.
    goto :failed
)
call "%CONDA_BAT%" activate drillcore || goto :failed
where npm.cmd >nul 2>&1 || (
    echo npm is missing. Install Node.js.
    goto :failed
)
if not exist "frontend\node_modules\.bin\vite.cmd" (
    echo Frontend dependencies missing. Run npm ci in the frontend folder.
    goto :failed
)
echo Checking backend and database...
python -c "import uvicorn; from app.main import app; from app.data_management.database import engine; c=engine.connect(); c.exec_driver_sql('SELECT 1'); c.close()" || goto :failed
python -c "from app.intelligent_query.config import OLLAMA_URL,LLM_MODEL; from urllib.request import urlopen; import json; models=json.load(urlopen(OLLAMA_URL.rstrip('/')+'/api/tags',timeout=3))['models']; exit(0 if any(m['name']==LLM_MODEL for m in models) else 1)" 2>nul
if errorlevel 1 echo Warning: Ollama or the configured model is unavailable. Smart queries may fail.

call :probe 8000 /openapi.json /api/query/execute
if errorlevel 2 goto :failed
set "BACKEND=%errorlevel%"
call :probe 5173 / /src/main.js
if errorlevel 2 goto :failed
set "FRONTEND=%errorlevel%"
if "%BACKEND%"=="1" start "DrillCore API" /D "%CD%" "%ComSpec%" /d /k python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
if "%FRONTEND%"=="1" start "DrillCore Vue" /D "%CD%\frontend" "%ComSpec%" /d /k npm run dev -- --port 5173 --strictPort
call :wait 8000 /openapi.json /api/query/execute || goto :failed
call :wait 5173 / /src/main.js || goto :failed
start "" "http://127.0.0.1:5173/"
exit /b 0

:probe
python -c "import socket; exit(socket.socket().connect_ex(('127.0.0.1',%1)) != 0)"
if errorlevel 1 exit /b 1
call :http %*
if errorlevel 1 (
    echo Port %1 is occupied by another service or is not ready.
    exit /b 2
)
echo Reusing service on port %1.
exit /b 0

:http
python -c "from urllib.request import urlopen; exit(b'%3' not in urlopen('http://127.0.0.1:%1%2',timeout=3).read())" 2>nul
exit /b %errorlevel%

:wait
for /l %%I in (1,1,30) do (
    call :http %*
    if not errorlevel 1 exit /b 0
    python -c "import time; time.sleep(1)"
)
echo Service on port %1 did not become ready. Check its log window.
exit /b 1

:failed
echo DrillCore startup failed.
pause
exit /b 1
