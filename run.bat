@echo off
REM One-click launcher for the GroundSet demo.
set PY=C:\Users\sampa\AppData\Local\Python\pythoncore-3.14-64\python.exe
"%PY%" -m streamlit run "%~dp0app.py"
