@echo off
cd /d "%~dp0"
set PYEXE=C:\Users\LENOVO\AppData\Local\Python\bin\python.exe
if not exist "%PYEXE%" set PYEXE=python
"%PYEXE%" build_notebook_html.py
git add -A
git commit -m "Update %DATE% %TIME%"
git push
