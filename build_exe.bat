@echo off
chcp 65001 >nul
echo 正在安装/更新依赖...
python -m pip install -r wps_note_tool\requirements.txt
if errorlevel 1 (
    echo 依赖安装失败，请检查网络连接或 Python 环境。
    exit /b 1
)

echo 开始打包...
python build_exe.py
if errorlevel 1 (
    echo 打包失败，请查看上方错误信息。
    exit /b 1
)

echo 打包结束，输出目录：build\dist
