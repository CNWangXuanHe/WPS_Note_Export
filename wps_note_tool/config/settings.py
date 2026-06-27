import json
import os


class Settings:
    DEFAULTS = {
        "default_export_format": "json",
        "download_images": True,
        "last_selected_user": None,
    }

    def __init__(self, path: str = None):
        if path is None:
            path = os.path.join(os.path.expanduser("~"), ".wps_note_tool", "settings.json")
        self.path = path
        self._data = dict(self.DEFAULTS)
        self.load()

    def load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    if isinstance(loaded, dict):
                        self._data.update(loaded)
            except (json.JSONDecodeError, OSError):
                pass
        else:
            self.save()

    def save(self):
        ensure_dir(os.path.dirname(self.path))
        with open(self.path, 'w', encoding='utf-8') as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def set(self, key: str, value):
        self._data[key] = value
        self.save()


def ensure_dir(path: str):
    if path:
        os.makedirs(path, exist_ok=True)
