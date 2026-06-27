import logging
import os
import time
from typing import Optional

import boto3
import requests
from botocore.config import Config

from .decrypt import decrypt_s3_credential

logger = logging.getLogger(__name__)


class S3Handler:
    def __init__(self, session: requests.Session, real_key: str, uid: str, iv: bytes):
        self.session = session
        self.real_key = real_key
        self.uid = uid
        self.iv = iv

        self.s3_client = None
        self.bucket_name = None
        self.key_prefix = None
        self.credential_expiry = 0

    def _post_with_retry(self, url: str, json_payload: dict, max_retries: int = 3):
        last_exception = None
        for attempt in range(max_retries):
            try:
                resp = self.session.post(url, json=json_payload, timeout=30)
                resp.raise_for_status()
                return resp
            except Exception as exc:
                last_exception = exc
                logger.warning("S3 request attempt %d/%d failed: %s", attempt + 1, max_retries, exc)
                if attempt < max_retries - 1:
                    time.sleep(1 * (attempt + 1))
        logger.error("S3 request failed after %d attempts: %s", max_retries, last_exception)
        raise last_exception

    def ensure_s3_client(self):
        now = time.time()
        if self.s3_client and now < self.credential_expiry:
            return

        url = "https://note-api.wps.cn/s3/requestdownload"
        resp = self._post_with_retry(url, {})
        data = resp.json()

        data['accessKeyId'] = decrypt_s3_credential(data['accessKeyId'], self.real_key, self.iv)
        data['secretAccessKey'] = decrypt_s3_credential(data['secretAccessKey'], self.real_key, self.iv)
        data['sessionToken'] = decrypt_s3_credential(data['sessionToken'], self.real_key, self.iv)

        self.s3_client = boto3.client(
            's3',
            region_name=data['region'],
            aws_access_key_id=data['accessKeyId'],
            aws_secret_access_key=data['secretAccessKey'],
            aws_session_token=data['sessionToken'],
            config=Config(signature_version='s3v4')
        )
        self.bucket_name = data['bucket']
        self.key_prefix = data.get('keyPrefix', '')
        duration_sec = data.get('duration', 3600000) / 1000
        self.credential_expiry = now + duration_sec - 300

    def download_image(self, note_id: str, file_hash: str, save_dir: str) -> Optional[str]:
        if not file_hash:
            return ""
        file_hash = file_hash.replace('-', '/')
        try:
            self.ensure_s3_client()
            full_key = self.key_prefix + file_hash
            presigned_url = self.s3_client.generate_presigned_url(
                'get_object',
                Params={'Bucket': self.bucket_name, 'Key': full_key},
                ExpiresIn=900
            )
            clean_session = requests.Session()
            clean_session.headers.update({'User-Agent': 'Mozilla/5.0'})
            resp = clean_session.get(presigned_url, stream=True, timeout=30)
            if resp.status_code != 200:
                logger.warning("Image download failed for note %s hash %s: status %s", note_id, file_hash, resp.status_code)
                return ""

            content_type = resp.headers.get('Content-Type', '').lower()
            ext = ''
            if 'png' in content_type:
                ext = '.png'
            elif 'jpeg' in content_type or 'jpg' in content_type:
                ext = '.jpg'
            elif 'webp' in content_type:
                ext = '.webp'
            elif 'gif' in content_type:
                ext = '.gif'
            elif 'bmp' in content_type:
                ext = '.bmp'
            elif 'svg' in content_type:
                ext = '.svg'
            else:
                ext = '.png'

            clean_hash = file_hash.replace('/', '_')
            filename = f"{clean_hash}{ext}"
            filepath = os.path.join(save_dir, filename)
            if os.path.exists(filepath):
                return f"images/{filename}"

            with open(filepath, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            return f"images/{filename}"
        except Exception as exc:
            logger.exception("Image download error for note %s hash %s: %s", note_id, file_hash, exc)
            return ""
