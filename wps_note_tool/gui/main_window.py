import logging
import os
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import List, Optional

from ..config.settings import Settings
from ..core.crawler import WpsNoteCrawler
from ..core.models import CalendarNote, FilterOptions, Note, User
from ..export import get_exporter
from ..user_manager.auth import AuthManager
from ..user_manager.user_store import UserStore
from ..utils.logger import GuiLogHandler, setup_logging
from ..utils.validators import validate_date_range
from .login_dialog import LoginDialog
from .settings_panel import SettingsPanel

logger = logging.getLogger(__name__)


class MainWindow(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("WPS 便签导出下载工具")
        self.geometry("700x600")

        self.settings = Settings()
        self.user_store = UserStore()
        self.auth_manager = AuthManager(self.user_store)

        self.current_user: Optional[User] = None
        self.crawler: Optional[WpsNoteCrawler] = None
        self.cancel_event: Optional[threading.Event] = None
        self._crawl_thread: Optional[threading.Thread] = None

        self._build_ui()
        self._setup_logging()
        self._load_initial_user()

    def _build_ui(self) -> None:
        # 顶部用户区
        user_frame = ttk.Frame(self, padding=10)
        user_frame.pack(fill=tk.X)

        ttk.Label(user_frame, text="当前用户：").pack(side=tk.LEFT)
        self.user_label_var = tk.StringVar(value="未登录")
        self.user_label = ttk.Label(user_frame, textvariable=self.user_label_var)
        self.user_label.pack(side=tk.LEFT, padx=5)

        ttk.Button(
            user_frame, text="登录/切换用户", command=self._on_login
        ).pack(side=tk.RIGHT, padx=5)

        # 设置面板
        self.settings_panel = SettingsPanel(self)
        self.settings_panel.pack(fill=tk.X, padx=10, pady=5)

        # 操作按钮区
        action_frame = ttk.Frame(self, padding=10)
        action_frame.pack(fill=tk.X)

        self.start_button = ttk.Button(
            action_frame, text="开始下载", command=self._on_start_download
        )
        self.start_button.pack(side=tk.LEFT, padx=5)

        self.cancel_button = ttk.Button(
            action_frame, text="取消", command=self._on_cancel, state=tk.DISABLED
        )
        self.cancel_button.pack(side=tk.LEFT, padx=5)

        # 日志区
        log_frame = ttk.LabelFrame(self, text="日志", padding=5)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.log_text = scrolledtext.ScrolledText(
            log_frame,
            state=tk.DISABLED,
            wrap=tk.WORD,
            height=15,
        )
        self.log_text.pack(fill=tk.BOTH, expand=True)

    def _setup_logging(self) -> None:
        setup_logging()
        root_logger = logging.getLogger()
        gui_handler = GuiLogHandler(self.log_text)
        gui_handler.setLevel(logging.INFO)
        formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
        gui_handler.setFormatter(formatter)
        root_logger.addHandler(gui_handler)

    def _load_initial_user(self) -> None:
        user = self.auth_manager.get_current_user()
        if user is not None:
            self._set_current_user(user)

    def _set_current_user(self, user: Optional[User]) -> None:
        self.current_user = user
        if user is None:
            self.user_label_var.set("未登录")
            self.crawler = None
        else:
            display = user.uid
            if user.nickname:
                display += f" ({user.nickname})"
            self.user_label_var.set(display)
            self.cancel_event = threading.Event()
            self.crawler = WpsNoteCrawler(user, self.cancel_event)
            self._load_groups()

    def _load_groups(self) -> None:
        if self.crawler is None:
            return

        def load():
            try:
                groups = self.crawler.get_groups()
                self.after(0, lambda: self.settings_panel.set_groups(groups))
            except Exception:
                logger.exception("加载分组失败")

        threading.Thread(target=load, daemon=True).start()

    def _on_login(self) -> None:
        dialog = LoginDialog(self, self.auth_manager, on_user_changed=self._set_current_user)
        self.wait_window(dialog)

    def _on_start_download(self) -> None:
        if self.current_user is None or self.crawler is None:
            messagebox.showwarning("提示", "请先登录", parent=self)
            return

        options = self.settings_panel.get_export_options()

        # 校验月份
        if options["content_type"] == "calendar":
            valid, msg = validate_date_range(
                options["start_month"], options["end_month"]
            )
            if not valid:
                messagebox.showwarning("输入错误", msg, parent=self)
                return
        else:
            # 全部便签模式下也要校验月份格式（即使可能不启用）
            valid, msg = validate_date_range(
                options["start_month"], options["end_month"]
            )
            if not valid:
                messagebox.showwarning("输入错误", msg, parent=self)
                return

        # 选择保存路径
        export_format = options["export_format"]
        default_ext = self._get_default_extension(export_format)
        filetypes = self._get_filetypes(export_format)
        filepath = filedialog.asksaveasfilename(
            parent=self,
            title="保存导出文件",
            defaultextension=default_ext,
            filetypes=filetypes,
        )
        if not filepath:
            return

        self.start_button.configure(state=tk.DISABLED)
        self.cancel_button.configure(state=tk.NORMAL)
        self.cancel_event = threading.Event()
        self.crawler = WpsNoteCrawler(self.current_user, self.cancel_event)

        thread = threading.Thread(
            target=self._download_task,
            args=(options, filepath),
            daemon=True,
        )
        self._crawl_thread = thread
        thread.start()

    def _get_default_extension(self, export_format: str) -> str:
        mapping = {
            "json": ".json",
            "markdown": ".md",
            "pdf": ".pdf",
        }
        return mapping.get(export_format, ".json")

    def _get_filetypes(self, export_format: str) -> List[tuple]:
        mapping = {
            "json": [("JSON 文件", "*.json")],
            "markdown": [("Markdown 文件", "*.md")],
            "pdf": [("PDF 文件", "*.pdf")],
        }
        return mapping.get(export_format, [("所有文件", "*.*")])

    def _download_task(self, options: dict, filepath: str) -> None:
        try:
            filter_options = self._build_filter_options(options)
            image_save_dir: Optional[str] = None
            if options["download_images"]:
                base_dir = os.path.dirname(filepath)
                image_save_dir = os.path.join(
                    base_dir, f"images_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
                )
                os.makedirs(image_save_dir, exist_ok=True)

            def progress_callback(current: int, total: Optional[int], title: str, status: str):
                self.after(0, lambda: logger.info("[%s] %d. %s", status, current, title))

            if options["content_type"] == "calendar":
                notes: List[CalendarNote] = self.crawler.crawl_calendar_notes(
                    start_month=options["start_month"],
                    end_month=options["end_month"],
                    progress_callback=progress_callback,
                    download_images=options["download_images"],
                    image_save_dir=image_save_dir,
                    filter_options=filter_options,
                )
            else:
                notes: List[Note] = self.crawler.crawl_all_notes(
                    progress_callback=progress_callback,
                    download_images=options["download_images"],
                    image_save_dir=image_save_dir,
                    filter_options=filter_options,
                )

            logger.info("共抓取 %d 条记录，正在导出...", len(notes))
            exporter = get_exporter(options["export_format"])
            result_path = exporter.export(notes, filepath, options)
            self.after(0, lambda: self._on_download_complete(True, result_path))
        except InterruptedError:
            logger.info("下载已取消")
            self.after(0, lambda: self._on_download_complete(False, None))
        except Exception as exc:
            logger.exception("下载失败")
            self.after(0, lambda: self._on_download_complete(False, None, str(exc)))

    def _build_filter_options(self, options: dict) -> FilterOptions:
        start_time: Optional[datetime] = None
        end_time: Optional[datetime] = None
        if options["content_type"] == "calendar":
            start_time = datetime.strptime(options["start_month"], "%Y/%m")
            end_month_dt = datetime.strptime(options["end_month"], "%Y/%m")
            if end_month_dt.month == 12:
                end_time = end_month_dt.replace(year=end_month_dt.year + 1, month=1)
            else:
                end_time = end_month_dt.replace(month=end_month_dt.month + 1)

        group_ids: List[str] = []
        if options["group_id"]:
            group_ids.append(options["group_id"])

        return FilterOptions(
            start_time=start_time,
            end_time=end_time,
            group_ids=group_ids,
            only_with_images=options["only_with_images"],
        )

    def _on_download_complete(
        self, success: bool, result_path: Optional[str], error_message: str = ""
    ) -> None:
        self.start_button.configure(state=tk.NORMAL)
        self.cancel_button.configure(state=tk.DISABLED)
        if success:
            messagebox.showinfo(
                "导出完成", f"文件已保存到：\n{result_path}", parent=self
            )
        else:
            if error_message:
                messagebox.showerror("导出失败", f"导出失败：{error_message}", parent=self)
            else:
                messagebox.showinfo("已取消", "下载已取消", parent=self)

    def _on_cancel(self) -> None:
        if self.cancel_event is not None:
            self.cancel_event.set()
            logger.info("正在取消任务...")

    def run(self) -> None:
        """启动 GUI 主循环。"""
        self.mainloop()


if __name__ == "__main__":
    app = MainWindow()
    app.run()
