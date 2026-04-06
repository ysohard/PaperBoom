@echo off
REM PaperBoom Quick Start Script for Windows
REM Activates the conda environment and runs PaperBoom

echo ========================================
echo PaperBoom - arXiv to Zotero Tool
echo ========================================
echo.

REM Activate conda environment
call D:\CONDAA\Scripts\activate.bat paperboom

if "%~1"=="web" (
  python "%~dp0web_main.py"
  goto :eof
)

REM Run the command with all arguments
python "%~dp0main.py" %*
