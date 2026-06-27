import logging
import tkinter as tk
from logging.handlers import RotatingFileHandler


class GuiLogHandler(logging.Handler):
    def __init__(self, tk_widget):
        super().__init__()
        self.tk_widget = tk_widget

    def emit(self, record):
        try:
            msg = self.format(record)
            def append():
                self.tk_widget.configure(state=tk.NORMAL)
                self.tk_widget.insert(tk.END, msg + "\n")
                self.tk_widget.see(tk.END)
                self.tk_widget.configure(state=tk.DISABLED)
            if self.tk_widget.winfo_exists():
                self.tk_widget.after(0, append)
        except Exception:
            self.handleError(record)


def setup_logging(log_path: str = "app.log", level=logging.INFO):
    log_format = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    formatter = logging.Formatter(log_format)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    root_logger.addHandler(file_handler)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    root_logger.addHandler(stream_handler)

    return root_logger


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
