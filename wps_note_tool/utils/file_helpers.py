import os
import re


def ensure_dir(path: str):
    if path:
        os.makedirs(path, exist_ok=True)


def safe_filename(name: str) -> str:
    name = name.strip()
    name = re.sub(r'[\\/:*?"<>|]', '_', name)
    name = name.strip('. ')
    if not name:
        name = "untitled"
    return name
