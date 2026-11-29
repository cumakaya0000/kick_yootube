@echo off
setlocal
set "ROOT=%~dp0"

where py >nul 2>nul
if errorlevel 1 goto install_python
py -3.12 --version >nul 2>nul
if not errorlevel 1 goto run_setup
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" goto run_direct

:install_python
echo Python 3.12 bulunamadi. Kurulum icin winget kullanilacak.
where winget >nul 2>nul
if errorlevel 1 (
  echo winget bulunamadi. Python 3.12'yi https://www.python.org/downloads/windows/ adresinden kurun.
  goto failed
)
choice /C YN /M "Python 3.12'yi winget ile indirip kurmaya izin veriyor musunuz"
if errorlevel 2 goto cancelled
winget install --id Python.Python.3.12 --exact --scope user --interactive
if errorlevel 1 goto failed

if exist "%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" (
  set "PYLAUNCHER=%LOCALAPPDATA%\Programs\Python\Launcher\py.exe"
) else (
  set "PYLAUNCHER=py"
)
"%PYLAUNCHER%" -3.12 --version >nul 2>nul
if errorlevel 1 (
  echo Python kurulumu tamamlandi ancak Windows yeni PATH bilgisini henuz gormuyor.
  echo Bu pencereyi kapatip kurulum.bat dosyasini yeniden calistirin.
  goto failed
)
goto run_setup

:run_setup
set "PYLAUNCHER=py"
where py >nul 2>nul
if errorlevel 1 set "PYLAUNCHER=%LOCALAPPDATA%\Programs\Python\Launcher\py.exe"
"%PYLAUNCHER%" -3.12 "%ROOT%kurulum_windows.py"
if errorlevel 1 goto failed
exit /b 0

:run_direct
"%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%ROOT%kurulum_windows.py"
if errorlevel 1 goto failed
exit /b 0

:cancelled
echo Kurulum kullanici tarafindan iptal edildi.
exit /b 1

:failed
echo Kurulum tamamlanamadi. Hata mesajini kontrol edin.
pause
exit /b 1
