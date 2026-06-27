from abc import ABC, abstractmethod
from typing import List, Union

from ..core.models import CalendarNote, Note


class BaseExporter(ABC):
    """导出器抽象基类。"""

    @abstractmethod
    def supported_formats(self) -> List[str]:
        """返回支持的格式名称列表。"""
        raise NotImplementedError

    @abstractmethod
    def export(
        self,
        notes: List[Union[Note, CalendarNote]],
        filepath: str,
        options: dict,
    ) -> str:
        """执行导出，返回最终保存的文件路径。"""
        raise NotImplementedError
