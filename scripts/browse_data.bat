@echo off
REM DuckDB Adatbázis Böngésző - Batch Launcher

echo.
echo ========================================
echo  USA Crime Intelligence Platform
echo  Database Browser
echo ========================================
echo.

cd /d D:\crimeBI

echo Activating virtual environment...
call venv\Scripts\activate.bat

echo.
echo Starting database browser...
echo NOTE: Make sure Streamlit is NOT running!
echo.

python browse_db.py

pause
