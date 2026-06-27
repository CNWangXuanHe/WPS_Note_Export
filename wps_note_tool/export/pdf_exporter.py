import logging
import os
from typing import List, Union

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

from ..core.models import CalendarNote, Note
from ..utils.file_helpers import ensure_dir
from .base import BaseExporter

logger = logging.getLogger(__name__)


class PdfExporter(BaseExporter):
    """使用 reportlab 将便签列表导出为 PDF。"""

    def supported_formats(self) -> List[str]:
        return ["pdf"]

    def export(
        self,
        notes: List[Union[Note, CalendarNote]],
        filepath: str,
        options: dict = None,
    ) -> str:
        options = options or {}
        ensure_dir(os.path.dirname(filepath))

        font_name = self._register_chinese_font()
        doc = SimpleDocTemplate(filepath, pagesize=A4)

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "NoteTitle",
            parent=styles["Heading1"],
            fontName=font_name,
            fontSize=16,
            leading=22,
            spaceAfter=12,
        )
        body_style = ParagraphStyle(
            "NoteBody",
            parent=styles["BodyText"],
            fontName=font_name,
            fontSize=11,
            leading=16,
            wordWrap="CJK",
        )

        story = []
        for idx, note in enumerate(notes):
            title = getattr(note, "title", "无标题") or "无标题"
            content = getattr(note, "content_with_local_images", None) or ""
            if not content:
                content = getattr(note, "content", "") or ""

            story.append(Paragraph(self._escape(title), title_style))
            story.append(Spacer(1, 0.1 * inch))

            if content.strip():
                story.append(Paragraph(self._escape(content), body_style))
            else:
                story.append(Paragraph("", body_style))

            if idx < len(notes) - 1:
                story.append(PageBreak())

        doc.build(story)
        logger.info("已导出 PDF: %s", filepath)
        return filepath

    def _register_chinese_font(self) -> str:
        candidates = [
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\msyh.ttf",
            r"C:\Windows\Fonts\simhei.ttf",
        ]
        for path in candidates:
            if os.path.exists(path):
                try:
                    name = f"ChineseFont_{os.path.basename(path).replace('.', '_')}"
                    pdfmetrics.registerFont(TTFont(name, path))
                    return name
                except Exception as exc:
                    logger.warning("注册中文字体失败 %s: %s", path, exc)

        logger.warning("未找到可用中文字体，PDF 中文可能显示为乱码")
        return "Helvetica"

    def _escape(self, text: str) -> str:
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        # Paragraph 使用 <br/> 识别换行
        return text.replace("\n", "<br/>")
