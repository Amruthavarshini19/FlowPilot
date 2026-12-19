@echo off
cd /d "%~dp0.."
echo Resetting file permissions in the FlowPilot folder to the normal ones it inherits from Downloads...
icacls "%cd%" /reset /T /C /Q > logs\fix-permissions.log 2>&1
echo Clearing the read-only flag on frontend files...
attrib -R "%cd%\frontend\*" /S >> logs\fix-permissions.log 2>&1
attrib "%cd%\frontend\src\App.tsx" >> logs\fix-permissions.log 2>&1
attrib "%cd%\frontend\vite.config.ts" >> logs\fix-permissions.log 2>&1
echo Done. Details in logs\fix-permissions.log
timeout /t 3 >nul
