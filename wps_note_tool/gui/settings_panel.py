import tkinter as tk
from datetime import datetime
from tkinter import ttk
from typing import Dict, List, Optional


class SettingsPanel(ttk.LabelFrame):
    def __init__(self, parent: tk.Widget, **kwargs):
        super().__init__(parent, text="导出设置", padding=10, **kwargs)

        self._groups: List[Dict[str, str]] = []

        self._build_ui()

    def _build_ui(self) -> None:
        # 内容类型
        content_frame = ttk.Frame(self)
        content_frame.pack(fill=tk.X, pady=5)
        ttk.Label(content_frame, text="内容类型：").pack(side=tk.LEFT)
        self.content_type_var = tk.StringVar(value="all")
        ttk.Radiobutton(
            content_frame,
            text="全部便签",
            variable=self.content_type_var,
            value="all",
            command=self._on_content_type_changed,
        ).pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(
            content_frame,
            text="日历提醒",
            variable=self.content_type_var,
            value="calendar",
            command=self._on_content_type_changed,
        ).pack(side=tk.LEFT, padx=5)

        # 日历提醒范围
        calendar_frame = ttk.LabelFrame(self, text="日历提醒范围", padding=5)
        calendar_frame.pack(fill=tk.X, pady=5)

        self.calendar_all_time_var = tk.BooleanVar(value=True)
        self.calendar_all_time_check = ttk.Checkbutton(
            calendar_frame,
            text="全部时间（2020/01 至今）",
            variable=self.calendar_all_time_var,
            command=self._on_calendar_all_time_changed,
        )
        self.calendar_all_time_check.pack(anchor=tk.W)

        month_frame = ttk.Frame(calendar_frame)
        month_frame.pack(fill=tk.X, pady=5)

        ttk.Label(month_frame, text="起始月份：").pack(side=tk.LEFT)
        self.start_month_entry = ttk.Entry(month_frame, width=10)
        self.start_month_entry.pack(side=tk.LEFT, padx=5)
        self.start_month_entry.insert(0, "2020/01")

        ttk.Label(month_frame, text="截止月份：").pack(side=tk.LEFT, padx=(15, 0))
        self.end_month_entry = ttk.Entry(month_frame, width=10)
        self.end_month_entry.pack(side=tk.LEFT, padx=5)
        self.end_month_entry.insert(0, datetime.now().strftime("%Y/%m"))

        self._on_calendar_all_time_changed()

        # 分组筛选
        group_frame = ttk.Frame(self)
        group_frame.pack(fill=tk.X, pady=5)
        ttk.Label(group_frame, text="选择分组：").pack(side=tk.LEFT)
        self.group_var = tk.StringVar(value="")
        self.group_combobox = ttk.Combobox(
            group_frame,
            textvariable=self.group_var,
            state="readonly",
            width=30,
        )
        self.group_combobox.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        self.set_groups([])

        # 图片筛选
        image_filter_frame = ttk.Frame(self)
        image_filter_frame.pack(fill=tk.X, pady=5)
        ttk.Label(image_filter_frame, text="图片筛选：").pack(side=tk.LEFT)
        self.only_with_images_var = tk.BooleanVar(value=False)
        ttk.Radiobutton(
            image_filter_frame,
            text="全部",
            variable=self.only_with_images_var,
            value=False,
        ).pack(side=tk.LEFT, padx=5)
        ttk.Radiobutton(
            image_filter_frame,
            text="仅含图片",
            variable=self.only_with_images_var,
            value=True,
        ).pack(side=tk.LEFT, padx=5)

        # 图片下载选项
        download_frame = ttk.Frame(self)
        download_frame.pack(fill=tk.X, pady=5)
        self.download_images_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            download_frame,
            text="下载图片附件并替换正文链接",
            variable=self.download_images_var,
        ).pack(side=tk.LEFT)

        # 导出格式
        format_frame = ttk.Frame(self)
        format_frame.pack(fill=tk.X, pady=5)
        ttk.Label(format_frame, text="导出格式：").pack(side=tk.LEFT)
        self.export_format_var = tk.StringVar(value="json")
        self.export_format_combobox = ttk.Combobox(
            format_frame,
            textvariable=self.export_format_var,
            values=["json", "markdown", "pdf"],
            state="readonly",
            width=15,
        )
        self.export_format_combobox.pack(side=tk.LEFT, padx=5)

        self._on_content_type_changed()

    def _on_content_type_changed(self) -> None:
        is_calendar = self.content_type_var.get() == "calendar"
        state = tk.NORMAL if is_calendar else tk.DISABLED
        for child in [self.calendar_all_time_check]:
            child.configure(state=state)
        self._on_calendar_all_time_changed()

    def _on_calendar_all_time_changed(self) -> None:
        is_calendar = self.content_type_var.get() == "calendar"
        all_time = self.calendar_all_time_var.get()
        entry_state = tk.DISABLED if (not is_calendar or all_time) else tk.NORMAL
        self.start_month_entry.configure(state=entry_state)
        self.end_month_entry.configure(state=entry_state)

    def set_groups(self, groups: List[Dict[str, str]]) -> None:
        self._groups = list(groups)
        display_values = ["全部"]
        for group in self._groups:
            group_id = group.get("groupId", "")
            group_name = group.get("groupName", "")
            display = group_name if group_name else group_id
            display_values.append(display)
        self.group_combobox.configure(values=display_values)
        self.group_var.set("全部")

    def get_export_options(self) -> dict:
        content_type = self.content_type_var.get()
        calendar_all_time = self.calendar_all_time_var.get()
        start_month = self.start_month_entry.get().strip()
        end_month = self.end_month_entry.get().strip()

        if content_type == "calendar" and calendar_all_time:
            start_month = "2020/01"
            end_month = datetime.now().strftime("%Y/%m")

        group_id: Optional[str] = None
        selection = self.group_var.get()
        if selection != "全部":
            for group in self._groups:
                group_name = group.get("groupName", "")
                display = group_name if group_name else group.get("groupId", "")
                if display == selection:
                    group_id = group.get("groupId")
                    break

        return {
            "content_type": content_type,
            "calendar_all_time": calendar_all_time,
            "start_month": start_month,
            "end_month": end_month,
            "group_id": group_id,
            "only_with_images": self.only_with_images_var.get(),
            "download_images": self.download_images_var.get(),
            "export_format": self.export_format_var.get(),
        }
