import json
import logging
import os
from dataclasses import asdict
from typing import Dict, List, Optional

from cryptography.fernet import Fernet

from ..core.models import User
from ..utils.file_helpers import ensure_dir

logger = logging.getLogger(__name__)


class UserStore:
    """本地加密存储用户凭证，使用 Fernet 对称加密。"""

    def __init__(self, key_file: Optional[str] = None):
        self.data_dir = os.path.join(os.path.expanduser("~"), ".wps_note_tool")
        self.key_file = key_file or os.path.join(self.data_dir, ".key")
        self.store_file = os.path.join(self.data_dir, "users.enc")

        ensure_dir(self.data_dir)
        self._fernet = self._init_fernet()

        self._users: Dict[str, dict] = {}
        self._last_uid: Optional[str] = None
        self._load()

    def _init_fernet(self) -> Fernet:
        if os.path.exists(self.key_file):
            with open(self.key_file, "rb") as f:
                key = f.read()
        else:
            key = Fernet.generate_key()
            ensure_dir(os.path.dirname(self.key_file))
            with open(self.key_file, "wb") as f:
                f.write(key)
            logger.info("已生成新的加密密钥: %s", self.key_file)
        return Fernet(key)

    def _load(self) -> None:
        if not os.path.exists(self.store_file):
            return
        try:
            with open(self.store_file, "rb") as f:
                encrypted = f.read()
            decrypted = self._fernet.decrypt(encrypted)
            data = json.loads(decrypted.decode("utf-8"))
            self._users = data.get("users", {})
            self._last_uid = data.get("last_uid")
        except Exception as exc:
            logger.warning("加载用户存储失败 %s: %s", self.store_file, exc)
            self._users = {}
            self._last_uid = None

    def _save(self) -> None:
        data = {"users": self._users, "last_uid": self._last_uid}
        raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        encrypted = self._fernet.encrypt(raw)
        with open(self.store_file, "wb") as f:
            f.write(encrypted)

    def add_user(self, user: User) -> None:
        if not isinstance(user, User):
            raise TypeError("user 必须是 User 实例")
        self._users[user.uid] = asdict(user)
        self._last_uid = user.uid
        self._save()
        logger.info("已保存用户: %s", user.uid)

    def get_user(self, uid: str) -> Optional[User]:
        data = self._users.get(uid)
        if not data:
            return None
        return User(**data)

    def list_users(self) -> List[User]:
        return [User(**data) for data in self._users.values()]

    def delete_user(self, uid: str) -> bool:
        if uid not in self._users:
            return False
        del self._users[uid]
        if self._last_uid == uid:
            self._last_uid = None
        self._save()
        logger.info("已删除用户: %s", uid)
        return True

    def get_last_user(self) -> Optional[User]:
        if not self._last_uid or self._last_uid not in self._users:
            return None
        return User(**self._users[self._last_uid])

    def set_last_user(self, uid: str) -> None:
        if uid not in self._users:
            raise ValueError(f"用户 {uid} 不存在")
        self._last_uid = uid
        self._save()
