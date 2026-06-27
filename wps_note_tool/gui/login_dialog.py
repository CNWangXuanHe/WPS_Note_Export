import logging
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable, Optional

from ..user_manager.auth import AuthManager

logger = logging.getLogger(__name__)


class LoginDialog(tk.Toplevel):
    def __init__(
        self,
        parent: tk.Widget,
        auth_manager: AuthManager,
        on_user_changed: Optional[Callable[[Optional[object]], None]] = None,
    ):
        super().__init__(parent)
        self.title("用户管理")
        self.auth_manager = auth_manager
        self.on_user_changed = on_user_changed
        self.selected_user: Optional[object] = None
        self._login_thread: Optional[threading.Thread] = None
        self._login_result: Optional[object] = None
        self._login_error: Optional[Exception] = None
        self._login_running = False

        self.geometry("400x350")
        self.transient(parent)
        self.grab_set()

        self._build_ui()
        self._refresh_user_list()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        frame = ttk.Frame(self, padding=10)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text="已保存用户：").pack(anchor=tk.W)

        list_frame = ttk.Frame(frame)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=5)

        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.user_listbox = tk.Listbox(
            list_frame,
            yscrollcommand=scrollbar.set,
            selectmode=tk.SINGLE,
        )
        self.user_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.user_listbox.yview)

        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=tk.X, pady=5)

        ttk.Button(btn_frame, text="添加用户", command=self._on_add_user).pack(
            side=tk.LEFT, padx=2
        )
        ttk.Button(btn_frame, text="切换为当前用户", command=self._on_switch_user).pack(
            side=tk.LEFT, padx=2
        )
        ttk.Button(btn_frame, text="删除用户", command=self._on_delete_user).pack(
            side=tk.LEFT, padx=2
        )
        ttk.Button(btn_frame, text="关闭", command=self._on_close).pack(
            side=tk.RIGHT, padx=2
        )

        self.status_var = tk.StringVar(value="")
        self.status_label = ttk.Label(frame, textvariable=self.status_var)
        self.status_label.pack(fill=tk.X, pady=(5, 0))

    def _refresh_user_list(self) -> None:
        self.user_listbox.delete(0, tk.END)
        self._users = self.auth_manager.list_users()
        current = self.auth_manager.get_current_user()
        for idx, user in enumerate(self._users):
            display = f"{user.uid}"
            if user.nickname:
                display += f" ({user.nickname})"
            if current and user.uid == current.uid:
                display += " [当前]"
            self.user_listbox.insert(tk.END, display)

    def _get_selected_uid(self) -> Optional[str]:
        selection = self.user_listbox.curselection()
        if not selection:
            return None
        index = selection[0]
        if 0 <= index < len(self._users):
            return self._users[index].uid
        return None

    def _on_add_user(self) -> None:
        if self._login_running:
            messagebox.showwarning("提示", "登录正在进行中，请稍候", parent=self)
            return

        self.status_var.set("正在打开浏览器扫码登录，请稍候...")
        self._login_running = True
        self._login_result = None
        self._login_error = None

        def login_task():
            try:
                self._login_result = self.auth_manager.login_with_playwright()
            except Exception as exc:
                self._login_error = exc
                logger.exception("扫码登录失败")
            finally:
                self._login_running = False

        self._login_thread = threading.Thread(target=login_task, daemon=True)
        self._login_thread.start()
        self._poll_login_result()

    def _poll_login_result(self) -> None:
        if self._login_running:
            self.after(200, self._poll_login_result)
            return

        if self._login_error is not None:
            self.status_var.set("登录失败")
            messagebox.showerror(
                "登录失败", f"扫码登录失败：{self._login_error}", parent=self
            )
        elif self._login_result is not None:
            self.status_var.set(f"登录成功：{self._login_result.uid}")
            self._refresh_user_list()
            if self.on_user_changed:
                self.on_user_changed(self._login_result)

    def _on_switch_user(self) -> None:
        uid = self._get_selected_uid()
        if not uid:
            messagebox.showwarning("提示", "请先选择一个用户", parent=self)
            return

        user = self.auth_manager.switch_user(uid)
        if user is None:
            messagebox.showerror("错误", "切换用户失败", parent=self)
            return

        self.selected_user = user
        self._refresh_user_list()
        if self.on_user_changed:
            self.on_user_changed(user)
        self.destroy()

    def _on_delete_user(self) -> None:
        uid = self._get_selected_uid()
        if not uid:
            messagebox.showwarning("提示", "请先选择一个用户", parent=self)
            return

        if not messagebox.askyesno("确认删除", f"确定删除用户 {uid} 吗？", parent=self):
            return

        self.auth_manager.delete_user(uid)
        self._refresh_user_list()

    def _on_close(self) -> None:
        self.grab_release()
        self.destroy()
