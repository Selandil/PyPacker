@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/3] 检查 PyInstaller ...
python -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
  echo 未检测到 PyInstaller，尝试从 pip 镜像安装 ...
  python -m pip install "pyinstaller>=6,<8"
  if errorlevel 1 (
    echo 安装失败，请手动执行: python -m pip install "pyinstaller>=6,<8"
    pause
    exit /b 1
  )
)
set "WORK=%~dp0_build_self"
if not exist "%WORK%" mkdir "%WORK%"
echo [2/3] 打包图形界面版 PyPacker.exe ...
python -m PyInstaller --noconfirm --clean --noupx --onefile --windowed --name PyPacker ^
  --distpath "%~dp0dist" --workpath "%WORK%\gui" --specpath "%WORK%" ^
  --add-data "%~dp0src\runtime_hook_pypacker.py;." ^
  --runtime-hook "%~dp0src\runtime_hook_pypacker.py" ^
  --paths "%~dp0src" "%~dp0src\packer_gui.py"
if errorlevel 1 goto :fail
echo [3/3] 打包命令行版 PyPackerCLI.exe ...
python -m PyInstaller --noconfirm --clean --noupx --onefile --console --name PyPackerCLI ^
  --distpath "%~dp0dist" --workpath "%WORK%\cli" --specpath "%WORK%" ^
  --add-data "%~dp0src\runtime_hook_pypacker.py;." ^
  --paths "%~dp0src" "%~dp0src\packer_cli.py"
if errorlevel 1 goto :fail
echo.
echo 打包完成，产物在 %~dp0dist :
echo   PyPacker.exe    双击打开图形界面
echo   PyPackerCLI.exe 命令行: PyPackerCLI.exe build ^<项目目录^>
pause
exit /b 0
:fail
echo 打包失败，请查看上方输出
pause
exit /b 1
