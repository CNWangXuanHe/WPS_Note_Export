import logging
import re
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import requests

from .decrypt import IV, SECONDARY_KEY, aes_cbc_decrypt, decrypt_note_body, decrypt_secondary
from .models import CalendarNote, FilterOptions, Note, User
from .s3_handler import S3Handler

logger = logging.getLogger(__name__)

IMAGE_PATTERN = re.compile(r'notes-\d+-([a-f0-9]+)')


def _parse_ms_timestamp(ts: Any) -> Optional[datetime]:
    if ts is None:
        return None
    try:
        return datetime.fromtimestamp(int(ts) / 1000)
    except (ValueError, TypeError, OSError):
        return None


class WpsNoteCrawler:
    def __init__(self, user: User, cancel_event: Optional[threading.Event] = None):
        self.user = user
        self.cancel_event = cancel_event

        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Origin': 'https://note.wps.cn',
            'Referer': 'https://note.wps.cn/',
            'Content-Type': 'application/json',
            'x-user-key': user.uid,
            'Accept': 'application/json, text/plain, */*',
        })
        cookie_str = user.to_cookie_string()
        for cookie in cookie_str.split('; '):
            if '=' in cookie:
                k, v = cookie.split('=', 1)
                self.session.cookies.set(k, v)

        self.master_key: Optional[str] = None
        self.real_key: Optional[str] = None
        self.s3_handler: Optional[S3Handler] = None

    def _check_cancelled(self):
        if self.cancel_event and self.cancel_event.is_set():
            raise InterruptedError("任务已取消")

    def _post_with_retry(self, url: str, json_payload: dict, max_retries: int = 3):
        last_exception = None
        for attempt in range(max_retries):
            self._check_cancelled()
            try:
                resp = self.session.post(url, json=json_payload, timeout=30)
                resp.raise_for_status()
                return resp
            except Exception as exc:
                last_exception = exc
                logger.warning("Request attempt %d/%d to %s failed: %s", attempt + 1, max_retries, url, exc)
                if attempt < max_retries - 1:
                    time.sleep(1 * (attempt + 1))
        logger.error("Request failed after %d attempts to %s: %s", max_retries, url, last_exception)
        raise last_exception

    def fetch_and_decrypt_master_key(self):
        url = "https://note-api.wps.cn/notesvr/get/web-config"
        resp = self._post_with_retry(url, {"test": "test"})
        data = resp.json()
        encrypted_key = data.get('aesPassword')
        if not encrypted_key:
            raise Exception("获取配置失败")
        self.master_key = decrypt_secondary(encrypted_key, SECONDARY_KEY, IV)
        try:
            self.real_key = decrypt_secondary(self.master_key, SECONDARY_KEY, IV)
        except Exception:
            self.real_key = self.master_key
        self.s3_handler = S3Handler(self.session, self.real_key, self.user.uid, IV)

    def _decrypt_title_summary(self, enc: str) -> str:
        if not enc:
            return ''
        return aes_cbc_decrypt(enc, self.master_key, IV)

    def _decrypt_note_body(self, encrypted_b64: str, body_type: int) -> str:
        return decrypt_note_body(encrypted_b64, self.master_key, IV, body_type)

    def _replace_image_links(self, note_id: str, content: str, image_save_dir: Optional[str]) -> str:
        if not image_save_dir or not content:
            return content
        hashes = IMAGE_PATTERN.findall(content)
        if not hashes:
            return content
        new_content = content
        for file_hash in hashes:
            local_path = self.s3_handler.download_image(note_id, file_hash, image_save_dir)
            if local_path:
                old_mark = f"notes-{self.user.uid}-{file_hash}"
                new_content = new_content.replace(f"![]({old_mark})", f"![]({local_path})")
        return new_content

    def get_groups(self) -> List[Dict[str, Any]]:
        url = "https://note-api.wps.cn/notesvr/get/notegroup"
        payload = {"lastRequestTime": 0, "excludeInValid": True}
        resp = self._post_with_retry(url, payload)
        data = resp.json()
        groups = []
        for g in data.get('noteGroups', []):
            if g.get('valid') == 1 and g['groupId'] != g.get('userId'):
                groups.append({'groupId': g['groupId'], 'groupName': g['groupName']})
        return groups

    def get_notes_by_group(self, group_id: str, rows: int = 100, start_index: int = 0) -> List[Dict[str, Any]]:
        url = "https://note-api.wps.cn/notesvr/web/getnotes/group"
        payload = {"rows": rows, "startIndex": start_index, "groupId": group_id}
        resp = self._post_with_retry(url, payload)
        data = resp.json()
        notes = []
        for item in data.get('webNotes', []):
            notes.append({
                'noteId': item['noteId'],
                'title_enc': item.get('title', ''),
                'summary_enc': item.get('summary', ''),
                'contentVersion': item.get('contentVersion', 0),
                'createdTime': item.get('createdTime') or item.get('createTime'),
            })
        return notes

    def get_note_body(self, note_id: str):
        url = "https://note-api.wps.cn/notesvr/get/notebody"
        payload = {"noteIds": [note_id]}
        resp = self._post_with_retry(url, payload)
        data = resp.json()
        bodies = data.get('noteBodies', [])
        if not bodies:
            return None, None
        body_info = bodies[0]
        return body_info.get('body'), body_info.get('bodyType', 0)

    def _should_include_note(self, note: Note, filter_options: Optional[FilterOptions]) -> bool:
        if not filter_options:
            return True
        if filter_options.only_with_images and not note.has_images:
            return False
        if filter_options.start_time and note.created_time:
            if note.created_time < filter_options.start_time:
                return False
        if filter_options.end_time and note.created_time:
            if note.created_time > filter_options.end_time:
                return False
        return True

    def crawl_all_notes(
        self,
        progress_callback: Optional[Callable[[int, Optional[int], str, str], None]] = None,
        download_images: bool = False,
        image_save_dir: Optional[str] = None,
        filter_options: Optional[FilterOptions] = None
    ) -> List[Note]:
        self.fetch_and_decrypt_master_key()
        groups = self.get_groups()
        if not groups:
            return []

        if filter_options and filter_options.group_ids:
            groups = [g for g in groups if g['groupId'] in filter_options.group_ids]

        all_notes: List[Note] = []
        for group in groups:
            start = 0
            rows = 100
            while True:
                self._check_cancelled()
                notes_meta = self.get_notes_by_group(group['groupId'], rows, start)
                if not notes_meta:
                    break
                for meta in notes_meta:
                    self._check_cancelled()
                    title_plain = self._decrypt_title_summary(meta['title_enc'])
                    enc_body, body_type = self.get_note_body(meta['noteId'])
                    if enc_body:
                        try:
                            content = self._decrypt_note_body(enc_body, body_type)
                        except Exception as exc:
                            logger.warning("解密正文失败 %s: %s", meta['noteId'], exc)
                            content = ""
                    else:
                        content = ""

                    has_images = bool(IMAGE_PATTERN.search(content))
                    content_with_local_images = content
                    if download_images and image_save_dir and has_images:
                        content_with_local_images = self._replace_image_links(meta['noteId'], content, image_save_dir)

                    note = Note(
                        note_id=meta['noteId'],
                        title=title_plain,
                        content=content,
                        group_id=group['groupId'],
                        group_name=group['groupName'],
                        content_version=meta['contentVersion'],
                        created_time=_parse_ms_timestamp(meta['createdTime']),
                        has_images=has_images,
                        content_with_local_images=content_with_local_images,
                    )
                    if self._should_include_note(note, filter_options):
                        all_notes.append(note)
                    if progress_callback:
                        progress_callback(len(all_notes), None, title_plain, "success")

                if len(notes_meta) < rows:
                    break
                start += rows
        return all_notes

    def get_remind_notes(self, month: str, rows: int = 300, start_index: int = 0) -> List[Dict[str, Any]]:
        year, mon = map(int, month.split('/'))
        first_day = datetime(year, mon, 1)
        if mon == 12:
            next_month = datetime(year + 1, 1, 1)
        else:
            next_month = datetime(year, mon + 1, 1)
        start_ts = int(first_day.timestamp() * 1000)
        end_ts = int(next_month.timestamp() * 1000) - 1

        url = "https://note-api.wps.cn/notesvr/web/getnotes/remind"
        payload = {
            "rows": rows,
            "startIndex": start_index,
            "month": month,
            "remindStartTime": start_ts,
            "remindEndTime": end_ts
        }
        resp = self._post_with_retry(url, payload)
        data = resp.json()
        return data.get('webNotes', [])

    def crawl_calendar_notes(
        self,
        start_month: str,
        end_month: str,
        progress_callback: Optional[Callable[[int, Optional[int], str, str], None]] = None,
        download_images: bool = False,
        image_save_dir: Optional[str] = None,
        filter_options: Optional[FilterOptions] = None
    ) -> List[CalendarNote]:
        self.fetch_and_decrypt_master_key()
        all_notes: List[CalendarNote] = []
        start_dt = datetime.strptime(start_month, "%Y/%m")
        end_dt = datetime.strptime(end_month, "%Y/%m")
        current = start_dt
        while current <= end_dt:
            self._check_cancelled()
            month_str = current.strftime("%Y/%m")
            notes_meta = self.get_remind_notes(month_str)
            for meta in notes_meta:
                self._check_cancelled()
                title_plain = self._decrypt_title_summary(meta.get('title', ''))
                summary_plain = self._decrypt_title_summary(meta.get('summary', ''))
                enc_body, body_type = self.get_note_body(meta['noteId'])
                if enc_body:
                    try:
                        content = self._decrypt_note_body(enc_body, body_type)
                    except Exception as exc:
                        logger.warning("解密日历正文失败 %s: %s", meta['noteId'], exc)
                        content = ""
                else:
                    content = ""

                content_with_local_images = content
                if download_images and image_save_dir and content:
                    content_with_local_images = self._replace_image_links(meta['noteId'], content, image_save_dir)

                remind_time = _parse_ms_timestamp(meta.get('remindTime'))
                note = CalendarNote(
                    note_id=meta['noteId'],
                    title=title_plain,
                    summary=summary_plain,
                    content=content,
                    remind_time=remind_time,
                    raw_data=dict(meta),
                    content_with_local_images=content_with_local_images,
                )

                if filter_options and filter_options.only_with_images:
                    if not IMAGE_PATTERN.search(content):
                        continue
                all_notes.append(note)
                if progress_callback:
                    progress_callback(len(all_notes), None, title_plain, "success")

            if current.month == 12:
                current = current.replace(year=current.year + 1, month=1)
            else:
                current = current.replace(month=current.month + 1)
        return all_notes
