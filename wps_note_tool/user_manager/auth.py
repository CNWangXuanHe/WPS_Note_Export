import logging
import time
from typing import List, Optional

from ..core.models import User
from .user_store import UserStore

logger = logging.getLogger(__name__)


class AuthManager:
    """基于 Playwright 扫码登录的用户认证管理器。"""

    def __init__(self, user_store: UserStore):
        self.user_store = user_store
        self._current_user: Optional[User] = None

    def login_with_playwright(self) -> User:
        # 延迟导入，避免未安装 playwright 时影响模块整体加载
        from playwright.sync_api import sync_playwright

        logger.info("启动 Playwright 扫码登录...")
        user: Optional[User] = None

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=False)
            context = browser.new_context()
            page = context.new_page()
            try:
                page.goto("https://note.wps.cn/", wait_until="domcontentloaded")
                logger.info("请在弹出的浏览器中扫描 WPS 二维码登录")

                # 最多等待 300 秒
                for _ in range(600):
                    cookies = context.cookies()
                    cookie_map = {c["name"]: c["value"] for c in cookies}

                    wps_sid = cookie_map.get("wps_sid")
                    if wps_sid:
                        if "kso_sid" not in cookie_map or "uid" not in cookie_map:
                            page.goto("https://note.wps.cn/", wait_until="domcontentloaded")
                            time.sleep(1.5)
                            cookies = context.cookies()
                            cookie_map = {c["name"]: c["value"] for c in cookies}

                        kso_sid = cookie_map.get("kso_sid", "")
                        uid = cookie_map.get("uid", "")
                        if uid:
                            nickname = cookie_map.get("nickname", "")
                            user = User(
                                wps_sid=wps_sid,
                                kso_sid=kso_sid,
                                uid=uid,
                                nickname=nickname,
                            )
                            break
                    time.sleep(0.5)
            finally:
                browser.close()

        if user is None:
            raise TimeoutError("扫码登录超时，未检测到有效的 wps_sid/uid")

        self.user_store.add_user(user)
        self._current_user = user
        logger.info("登录成功: uid=%s", user.uid)
        return user

    def switch_user(self, uid: str) -> Optional[User]:
        user = self.user_store.get_user(uid)
        if user is None:
            logger.warning("切换用户失败，用户不存在: %s", uid)
            return None
        self.user_store.set_last_user(uid)
        self._current_user = user
        logger.info("已切换到用户: %s", uid)
        return user

    def delete_user(self, uid: str) -> bool:
        if self._current_user and self._current_user.uid == uid:
            self._current_user = None
        return self.user_store.delete_user(uid)

    def list_users(self) -> List[User]:
        return self.user_store.list_users()

    def get_current_user(self) -> Optional[User]:
        if self._current_user is not None:
            return self._current_user
        return self.user_store.get_last_user()
