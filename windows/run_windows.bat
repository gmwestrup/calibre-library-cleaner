@echo off
rem Runs the Windows edition from source (no exe needed).
cd /d "%~dp0"
py -m pip install -q -r requirements.txt
start "" pyw calibre_library_cleaner.pyw
