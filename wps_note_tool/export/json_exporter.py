import json
import logging
import os
from dataclasses import asdict
from datetime import datetime
from typing import Any, List, Union

from ..core.models import CalendarNote, Note
from ..utils.file_helpers import ensure_dir
from .base import BaseExporter

logger = logging.getLogger(__name__)


class JsonExporter(BaseExporter):
    """将便签列表导出为 JSON 文件。"""

    def supported_formats(self) -> List[str]:
        return ["json"]

    def export(
        self,
        notes: List[Union[Note, CalendarNote]],
        filepath: str,
        options: dict = None,
    ) -> str:
        options = options or {}
        ensure_dir(os.path.dirname(filepath))

        data = [self._note_to_dict(note) for note in notes]
        indent = options.get("indent", 2)

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=indent)

        logger.info("已导出 JSON: %s", filepath)
        return filepath

    def _note_to_dict(self, note: Union[Note, CalendarNote]) -> dict:
        return self._serialize(asdict(note))

    def _serialize(self, obj: Any) -> Any:
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, dict):
            return {k: self._serialize(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self._serialize(v) for v in obj]
        return obj
