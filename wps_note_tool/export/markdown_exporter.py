import logging
import os
from typing import List, Union

from ..core.models import CalendarNote, Note
from ..utils.file_helpers import ensure_dir, safe_filename
from .base import BaseExporter

logger = logging.getLogger(__name__)


class MarkdownExporter(BaseExporter):
    """将便签列表导出为 Markdown 文件。"""

    def supported_formats(self) -> List[str]:
        return ["md", "markdown"]

    def export(
        self,
        notes: List[Union[Note, CalendarNote]],
        filepath: str,
        options: dict = None,
    ) -> str:
        options = options or {}
        if options.get("separate_files"):
            return self._export_separate(notes, filepath, options)
        return self._export_combined(notes, filepath, options)

    def _get_content(self, note: Union[Note, CalendarNote]) -> str:
        content = getattr(note, "content_with_local_images", None) or ""
        if not content:
            content = getattr(note, "content", "") or ""
        return content

    def _export_combined(
        self,
        notes: List[Union[Note, CalendarNote]],
        filepath: str,
        options: dict,
    ) -> str:
        ensure_dir(os.path.dirname(filepath))
        lines: List[str] = []

        for note in notes:
            title = getattr(note, "title", "无标题") or "无标题"
            lines.append(f"# {title}")
            lines.append("")

            content = self._get_content(note)
            if not content.strip():
                lines.append("")
            else:
                lines.append(content)
            lines.append("")

        with open(filepath, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        logger.info("已导出 Markdown（合并）: %s", filepath)
        return filepath

    def _export_separate(
        self,
        notes: List[Union[Note, CalendarNote]],
        filepath: str,
        options: dict,
    ) -> str:
        ensure_dir(filepath)

        for note in notes:
            title = getattr(note, "title", "无标题") or "无标题"
            filename = f"{safe_filename(title)}_{note.note_id}.md"
            note_path = os.path.join(filepath, filename)

            content = self._get_content(note)
            lines = [f"# {title}", "", content, ""]
            with open(note_path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines))

        logger.info("已导出 Markdown（独立文件目录）: %s", filepath)
        return filepath
