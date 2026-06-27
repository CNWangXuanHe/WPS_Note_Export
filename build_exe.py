# -*- coding: utf-8 -*-
"""使用 PyInstaller 将 WPS 便签导出下载工具打包为目录模式 EXE。

目录模式更稳定，便于安装程序将完整运行环境复制到用户电脑。
浏览器依赖由程序首次启动时自动安装，或在安装程序中通过 [Run] 调用安装脚本。
"""

import os
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

from PyInstaller.__main__ import run as pyinstaller_run


def main() -> int:
    # 保证中文路径/输出不乱码
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")

    project_root = Path(__file__).resolve().parent
    os.chdir(project_root)

    entry_script = str(project_root / "wps_note_tool" / "main.py")

    py_major, py_minor = sys.version_info[:2]
    if py_major >= 3 and py_minor >= 14:
        warnings.warn(
            "检测到 Python 3.14+。PyInstaller 对该版本支持可能不完整，"
            "建议换用 Python 3.11/3.12。",
            RuntimeWarning,
        )

    # 使用临时 ASCII 路径作为工作目录，避免中文/过长路径导致的 PyInstaller 问题
    temp_dir = Path(tempfile.mkdtemp(prefix="wps_build_")).resolve()
    spec_dir = temp_dir / "spec"
    work_dir = temp_dir / "work"
    dist_dir = temp_dir / "dist"

    # 最终输出保留在项目 build/dist 下
    final_dist_dir = project_root / "build" / "dist"
    final_dist_dir.mkdir(parents=True, exist_ok=True)

    args = [
        entry_script,
        "--onedir",
        "--windowed",
        "--name", "WPS便签导出下载工具",
        "--collect-all", "playwright",
        "--paths", str(project_root),
        "--specpath", str(spec_dir),
        "--distpath", str(dist_dir),
        "--workpath", str(work_dir),
        "--clean",
        "--noconfirm",
    ]

    print("PyInstaller 打包参数：")
    print(" ".join(args))

    try:
        pyinstaller_run(args)
    finally:
        # 将构建产物复制回项目目录（目录模式）
        built_dir = dist_dir / "WPS便签导出下载工具"
        if built_dir.exists():
            target = final_dist_dir / built_dir.name
            try:
                if target.exists():
                    shutil.rmtree(target, ignore_errors=True)
                shutil.copytree(built_dir, target)
                print(f"已复制目录模式 EXE 到：{target}")
            except FileExistsError:
                # 旧版本程序可能正在运行并占用 build/dist 中的文件，
                # 使用 dirs_exist_ok=True 尝试覆盖；若仍失败则提示用户关闭程序。
                try:
                    shutil.copytree(built_dir, target, dirs_exist_ok=True)
                    print(f"已覆盖目录模式 EXE 到：{target}")
                except Exception as exc:
                    print(
                        f"[错误] 无法复制构建产物到 {target}。"
                        f"请先关闭正在运行的旧版程序再重新打包。详情：{exc}"
                    )
                    raise
        # 清理临时目录
        shutil.rmtree(temp_dir, ignore_errors=True)

    return 0


if __name__ == "__main__":
    sys.exit(main())
