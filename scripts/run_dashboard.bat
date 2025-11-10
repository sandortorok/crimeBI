@echo off
REM USA Crime Intelligence Platform - Dashboard Launcher
REM ====================================================

echo.
echo ========================================
echo  USA Crime Intelligence Platform
echo  Dashboard Starting...
echo ========================================
echo.

cd /d D:\crimeBI

echo Activating virtual environment...
call venv\Scripts\activate.bat

echo Starting Streamlit server...
echo Dashboard will open at: http://localhost:8501
echo.
echo Press Ctrl+C to stop the server
echo.

cd src\dashboard
python -m streamlit run app.py

pause
