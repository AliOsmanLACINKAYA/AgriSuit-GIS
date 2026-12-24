@echo off
setlocal
cd /d "%~dp0"
if exist ".env" (
    for /f "usebackq eol=# tokens=1,* delims==" %%A in (".env") do (
        if not "%%A"=="" set "%%A=%%B"
    )
)
if not defined POSTGRES_USER set "POSTGRES_USER=agrisuit"
if not defined POSTGRES_DB set "POSTGRES_DB=agrisuit"
if not defined POSTGRES_PORT set "POSTGRES_PORT=5432"
if not defined DATABASE_URL set "DATABASE_URL=postgresql://%POSTGRES_USER%:%POSTGRES_PASSWORD%@localhost:%POSTGRES_PORT%/%POSTGRES_DB%"
call ".venv\Scripts\activate.bat"
start "" "http://127.0.0.1:8000/"
uvicorn src.backend.main:app --reload --host 127.0.0.1 --port 8000