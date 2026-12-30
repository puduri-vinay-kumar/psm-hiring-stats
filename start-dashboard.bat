@echo off
rem Starts the dashboard on this computer. Close the two windows it opens to stop it.
rem Anything already running is left as it is, so double-clicking again just opens the page.
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul || start "Dashboard API" /d "%~dp0backend" cmd /k venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --reload-dir app
netstat -ano | findstr /r /c:":5173 .*LISTENING" >nul || start "Dashboard web" /d "%~dp0frontend" cmd /k npm run dev -- --port 5173 --strictPort

rem The API can take a while to start. Wait for it (up to about 90 seconds) before opening the page.
set tries=0
:wait
netstat -ano | findstr /r /c:":8000 .*LISTENING" >nul && goto open
set /a tries+=1
if %tries% geq 45 goto open
ping -n 3 127.0.0.1 >nul
goto wait

:open
start "" http://localhost:5173/products
