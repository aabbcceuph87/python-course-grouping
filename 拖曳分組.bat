@echo off
rem version: 1.4
rem editor: Chun-Hsiang Chiang
rem date: 2026-12-20
chcp 65001 >nul
set PYTHONUTF8=1
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 "%~dp0drop_group.py" %*
) else (
    python "%~dp0drop_group.py" %*
)
if errorlevel 1 pause
