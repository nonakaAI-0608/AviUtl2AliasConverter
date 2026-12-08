@echo off
cd /d "%~dp0"
rem Launch GUI. Files dropped on this .bat are added to the list.
where pyw >nul 2>nul
if not errorlevel 1 (
    start "" pyw -3 alias_converter.py %*
) else (
    start "" pythonw alias_converter.py %*
)
exit /b 0
