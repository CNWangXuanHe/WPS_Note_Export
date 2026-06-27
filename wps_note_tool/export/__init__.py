from .base import BaseExporter
from .json_exporter import JsonExporter
from .markdown_exporter import MarkdownExporter
from .pdf_exporter import PdfExporter

_EXPORTERS = {
    "json": JsonExporter,
    "md": MarkdownExporter,
    "markdown": MarkdownExporter,
    "pdf": PdfExporter,
}


def get_exporter(format_name: str) -> BaseExporter:
    """根据格式名称获取导出器实例。"""
    fmt = format_name.lower().strip()
    exporter_cls = _EXPORTERS.get(fmt)
    if exporter_cls is None:
        raise ValueError(f"不支持的导出格式: {format_name}")
    return exporter_cls()
