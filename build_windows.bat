@echo off
rem ===========================================================================
rem  Builds the Oko3D Windows installer:  dist\Oko3D_Setup.exe
rem
rem  Run in "Anaconda Prompt" from the project folder:
rem      conda activate oko3d
rem      build_windows.bat
rem
rem  Needs: the oko3d conda environment (environment.yml) and Inno Setup 6
rem  (https://jrsoftware.org/isinfo.php). Takes about 5-10 minutes.
rem ===========================================================================
setlocal EnableExtensions
cd /d "%~dp0"

echo.
echo [1/5] Checking the Python environment ...
python -c "import OCC, PySide6, PyInstaller, oko3d" >nul 2>&1
if errorlevel 1 (
    echo.
    echo ERROR: The oko3d environment is not active, or it is incomplete.
    echo        Type:  conda activate oko3d
    echo        and run build_windows.bat again.
    echo        If that does not help:  conda env create -f environment.yml
    goto :failed
)
for /f "delims=" %%v in ('python -c "from oko3d.app_info import APP_VERSION; print(APP_VERSION)"') do set "APP_VERSION=%%v"
echo        Oko3D version %APP_VERSION%

echo.
echo [2/5] Checking the icon files ...
python tools\rename_icons.py
if not exist "assets\icon\oko3d.ico" (
    echo.
    echo ERROR: assets\icon\oko3d.ico is missing. Put the icon files into assets\icon.
    goto :failed
)

echo.
echo [3/5] Looking for Inno Setup ...
set "ISCC="
for %%p in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do (
    if not defined ISCC if exist %%p set "ISCC=%%~p"
)
if not defined ISCC (
    for /f "delims=" %%i in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%i"
)
if not defined ISCC (
    echo.
    echo ERROR: Inno Setup 6 was not found. Install it from https://jrsoftware.org/isdl.php
    echo        with the default settings, then run build_windows.bat again.
    goto :failed
)
echo        %ISCC%

echo.
echo [4/5] Building the program folder dist\Oko3D with PyInstaller ...
python -m PyInstaller --noconfirm --clean oko3d.spec
if errorlevel 1 goto :failed
if not exist "dist\Oko3D\Oko3D.exe" (
    echo ERROR: dist\Oko3D\Oko3D.exe was not created.
    goto :failed
)

echo.
echo [5/5] Building the installer with Inno Setup ...
"%ISCC%" /Q "/DAppVersion=%APP_VERSION%" installer\oko3d.iss
if errorlevel 1 goto :failed
if not exist "dist\Oko3D_Setup.exe" goto :failed

echo.
echo ===========================================================================
echo  Done. The installer is:
echo      %CD%\dist\Oko3D_Setup.exe
echo  Double-click it to install Oko3D.
echo ===========================================================================
endlocal
exit /b 0

:failed
echo.
echo The build did not finish. See the messages above.
endlocal
exit /b 1
