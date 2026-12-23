@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  密码本服务 - 安装（只需要跑一次）
echo ============================================
if exist ".venv\Scripts\python.exe" goto :deps
echo [1/3] 建独立环境 ...
py -3 -m venv .venv 2>nul || python -m venv .venv
if not exist ".venv\Scripts\python.exe" (
  echo 没找到 Python。请先装 Python 3.10 以上版本，安装时勾选 "Add python.exe to PATH"。
  pause
  exit /b 1
)
:deps
echo [2/3] 装依赖（argon2-cffi、cryptography）...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt -q
if errorlevel 1 (
  echo 依赖安装失败，检查网络后重试。
  pause
  exit /b 1
)
echo [3/3] 自检 ...
".venv\Scripts\python.exe" -c "import argon2, cryptography; print('  依赖 OK')"
echo.
echo 装好了。下一步：
echo   1) 双击「建库.cmd」设置主密码
echo   2) 双击「启动服务.cmd」起服务
pause
