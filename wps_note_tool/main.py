# -*- coding: utf-8 -*-
"""WPS 便签导出下载工具的程序入口。"""

import logging
import os
import subprocess
import sys
import threading
import tkinter.messagebox as messagebox

# 强制 Playwright 使用系统级浏览器缓存目录，避免 PyInstaller 打包后
# 把浏览器路径指向只读的 _internal/.local-browsers 导致安装/检测失败。
if "PLAYWRIGHT_BROWSERS_PATH" not in os.environ:
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = os.path.expandvars(
        r"%LOCALAPPDATA%\ms-playwright"
    )

# 直接运行脚本时，将项目根目录加入 sys.path，保证绝对导入可用
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_PROJECT_ROOT = os.path.dirname(_SCRIPT_DIR)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from wps_note_tool.gui.main_window import MainWindow
from wps_note_tool.utils.logger import setup_logging

logger = logging.getLogger(__name__)


def _try_launch_chromium() -> bool:
    """检查 Playwright Chromium 浏览器可执行文件是否存在。"""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            executable_path = p.chromium.executable_path
            if executable_path and os.path.exists(executable_path):
                logger.info("Playwright Chromium 已安装: %s", executable_path)
                return True
            logger.warning("Playwright Chromium 可执行文件不存在: %s", executable_path)
            return False
    except Exception as exc:
        logger.warning("Playwright Chromium 检查失败: %s", exc)
        return False


def _install_playwright_chromium() -> bool:
    """尝试自动安装 Playwright Chromium 浏览器。

    使用 Playwright 内部驱动直接执行 install 命令，无需依赖系统 Python，
    因此在 PyInstaller 打包后的目录模式 EXE 中也能正常工作。
    """
    logger.info("尝试自动安装 Playwright Chromium...")
    try:
        from playwright._impl._driver import compute_driver_executable

        node_exe, cli_js = compute_driver_executable()
        subprocess.run(
            [node_exe, cli_js, "install", "chromium"],
            check=True,
        )
        return True
    except Exception as exc:
        logger.warning("自动安装 Playwright Chromium 失败: %s", exc)
        return False


def _show_browser_warning() -> None:
    """提示用户手动安装浏览器依赖。"""
    messagebox.showwarning(
        "浏览器依赖缺失",
        "未检测到可用的 Playwright Chromium 浏览器，扫码登录功能可能无法使用。\n\n"
        "请打开终端并运行以下命令手动安装：\n\n"
        f"{sys.executable} -m playwright install chromium\n\n"
        "安装完成后重新启动本程序。",
    )


def _playwright_check_worker(app: MainWindow) -> None:
    """在后台检查/安装 Playwright 依赖，避免阻塞 GUI 启动。"""
    if _try_launch_chromium():
        logger.info("Playwright Chromium 检查通过")
        return

    if _install_playwright_chromium() and _try_launch_chromium():
        logger.info("Playwright Chromium 自动安装并检查通过")
        return

    app.after(0, _show_browser_warning)


def main() -> int:
    """程序主入口。"""
    setup_logging()
    logger.info("启动 WPS 便签导出下载工具")

    if "--install-deps" in sys.argv:
        logger.info("进入依赖安装模式")
        if _try_launch_chromium():
            logger.info("浏览器依赖已存在")
            return 0
        if _install_playwright_chromium() and _try_launch_chromium():
            logger.info("浏览器依赖安装成功")
            return 0
        logger.error("浏览器依赖安装失败")
        return 1

    app = MainWindow()
    threading.Thread(
        target=_playwright_check_worker, args=(app,), daemon=True
    ).start()
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
