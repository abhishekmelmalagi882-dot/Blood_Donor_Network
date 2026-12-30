@echo off
title Community Blood Donor Network Website
cd /d "%~dp0"

echo ==================================================
echo   Community Blood Donor Network (Streamlit Web)
echo ==================================================
echo.
echo Starting server for PC, phone, and other devices...
echo On your phone (same Wi-Fi), open the "Network URL"
echo printed below (e.g. http://192.168.x.x:8501).
echo.
echo Press Ctrl+C in this window to stop the website.
echo.

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501
) else (
    python -m streamlit run app.py --server.address 0.0.0.0 --server.port 8501
)

pause
