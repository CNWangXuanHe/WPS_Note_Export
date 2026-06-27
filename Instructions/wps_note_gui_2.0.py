import asyncio
import json
import base64
import gzip
import hashlib
import requests
import sys
import os
import re
import time
from urllib.parse import unquote
from playwright.async_api import async_playwright
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
import tkinter as tk
from tkinter import scrolledtext, filedialog
import threading
from datetime import datetime

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

class WpsNoteCrawler:
    IV = b'5150956153345366'
    SECONDARY_KEY = "H9n&S@oGohGpV6d7*"

    def __init__(self, cookie_str: str, user_key: str):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Origin': 'https://note.wps.cn',
            'Referer': 'https://note.wps.cn/',
            'Content-Type': 'application/json',
            'x-user-key': user_key,
            'Accept': 'application/json, text/plain, */*',
        })
        for cookie in cookie_str.split('; '):
            if '=' in cookie:
                k, v = cookie.split('=', 1)
                self.session.cookies.set(k, v)
        self.master_key = None       # 用于正文解密
        self.real_key = None         # 用于 S3 凭证解密（双重解密后）
        self.uid = user_key

        # S3 相关缓存
        self.s3_client = None
        self.bucket_name = None
        self.key_prefix = None
        self.credential_expiry = 0

    def fetch_and_decrypt_master_key(self):
        """获取并解密 master_key，同时生成 real_key（用于凭证解密）"""
        url = "https://note-api.wps.cn/notesvr/get/web-config"
        resp = self.session.post(url, json={"test": "test"})
        resp.raise_for_status()
        data = resp.json()
        encrypted_key = data.get('aesPassword')
        if not encrypted_key:
            raise Exception("获取配置失败")
        # 第一次解密：得到 master_key（用于正文）
        self.master_key = self._decrypt_secondary(encrypted_key)
        # 第二次解密：用 master_key 作为密文，再次用 SECONDARY_KEY 解密得到 real_key
        try:
            self.real_key = self._decrypt_secondary(self.master_key)
            print(f"[DEBUG] real_key 解密成功: {self.real_key[:10]}...")
        except Exception as e:
            print(f"[DEBUG] real_key 解密失败，将使用 master_key: {e}")
            self.real_key = self.master_key  # 回退

    def _decrypt_secondary(self, encrypted_b64: str) -> str:
        """使用 SECONDARY_KEY 解密数据（原始方法）"""
        decoded = unquote(encrypted_b64)
        key = hashlib.md5(self.SECONDARY_KEY.encode()).digest()
        ciphertext = base64.b64decode(decoded)
        cipher = AES.new(key, AES.MODE_CBC, self.IV)
        plain = unpad(cipher.decrypt(ciphertext), AES.block_size)
        return plain.decode('utf-8')

    def _aes_cbc_decrypt(self, encrypted_b64: str) -> str:
        """使用 master_key 解密正文"""
        key = hashlib.md5(self.master_key.encode()).digest()
        ciphertext = base64.b64decode(encrypted_b64)
        cipher = AES.new(key, AES.MODE_CBC, self.IV)
        plain = unpad(cipher.decrypt(ciphertext), AES.block_size)
        return plain.decode('utf-8')

    def decrypt_title_summary(self, enc: str) -> str:
        if not enc:
            return ''
        return self._aes_cbc_decrypt(enc)

    def decrypt_note_body(self, encrypted_b64: str, body_type: int) -> str:
        plain = self._aes_cbc_decrypt(encrypted_b64)
        if body_type == 1:
            plain = gzip.decompress(plain.encode()).decode()
        return plain

    # ---------- 核心修改：S3 凭证解密 ----------
    def _decrypt_s3_credential(self, encrypted: str) -> str:
        """使用 real_key 解密 S3 凭证字段"""
        if not encrypted:
            return ""
        try:
            key = hashlib.md5(self.real_key.encode()).digest()
            cipher = AES.new(key, AES.MODE_CBC, self.IV)
            ciphertext = base64.b64decode(encrypted)
            plain = unpad(cipher.decrypt(ciphertext), AES.block_size)
            return plain.decode('utf-8')
        except Exception as e:
            print(f"[ERROR] 解密 S3 凭证失败: {e}")
            raise

    def _ensure_s3_client(self):
        """获取并缓存 S3 临时凭证，对 accessKeyId/secretAccessKey/sessionToken 解密"""
        now = time.time()
        if self.s3_client and now < self.credential_expiry:
            return

        url = "https://note-api.wps.cn/s3/requestdownload"
        resp = self.session.post(url, json={})
        resp.raise_for_status()
        data = resp.json()

        # 解密三个字段
        try:
            data['accessKeyId'] = self._decrypt_s3_credential(data['accessKeyId'])
            data['secretAccessKey'] = self._decrypt_s3_credential(data['secretAccessKey'])
            data['sessionToken'] = self._decrypt_s3_credential(data['sessionToken'])
            print(f"[DEBUG] S3 凭证解密成功: AK={data['accessKeyId'][:20]}...")
        except Exception as e:
            print(f"[ERROR] S3 凭证解密失败: {e}")
            raise

        # 创建 boto3 客户端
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
        self.credential_expiry = now + duration_sec - 300  # 提前5分钟刷新

    def download_image(self, note_id: str, file_hash: str, save_dir: str, retry=1) -> str:
        if not file_hash:
            return ""
        # 替换横杠为斜杠（JS 逻辑）
        file_hash = file_hash.replace('-', '/')
        try:
            self._ensure_s3_client()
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
                if retry > 0:
                    self.s3_client = None
                    self.credential_expiry = 0
                    return self.download_image(note_id, file_hash, save_dir, retry-1)
                print(f"下载失败 {full_key}, 状态码 {resp.status_code}")
                return ""

            # ========== 智能扩展名识别 ==========
            content_type = resp.headers.get('Content-Type', '').lower()
            content_disposition = resp.headers.get('Content-Disposition', '')
            ext = ''

            # 1. 根据 Content-Type 判断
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
            elif 'icon' in content_type or 'x-icon' in content_type:
                ext = '.ico'

            # 2. 若 Content-Type 无法识别，尝试从 Content-Disposition 提取文件名
            if not ext and content_disposition:
                import re
                match = re.search(r'filename="?([^";]+)"?', content_disposition)
                if match:
                    filename = match.group(1)
                    ext = os.path.splitext(filename)[1]

            # 3. 若仍无法识别，默认使用 .png（绝大多数图片为 PNG）
            if not ext:
                ext = '.png'

            # 构造最终文件名（避免路径分隔符）
            clean_hash = file_hash.replace('/', '_')
            filename = f"{clean_hash}{ext}"
            filepath = os.path.join(save_dir, filename)

            # 如果文件已存在，直接返回路径（避免重复下载）
            if os.path.exists(filepath):
                return f"images/{filename}"

            # 写入文件
            with open(filepath, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)

            return f"images/{filename}"

        except Exception as e:
            print(f"下载异常 {file_hash}: {e}")
            if retry > 0:
                self.s3_client = None
                self.credential_expiry = 0
                return self.download_image(note_id, file_hash, save_dir, retry-1)
            return ""

    # ---------- 以下原有方法保持不变 ----------
    def get_groups(self):
        url = "https://note-api.wps.cn/notesvr/get/notegroup"
        payload = {"lastRequestTime": 0, "excludeInValid": True}
        resp = self.session.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        groups = []
        for g in data.get('noteGroups', []):
            if g.get('valid') == 1 and g['groupId'] != g.get('userId'):
                groups.append({
                    'groupId': g['groupId'],
                    'groupName': g['groupName'],
                })
        return groups

    def get_notes_by_group(self, group_id: str, rows=100, start_index=0):
        url = "https://note-api.wps.cn/notesvr/web/getnotes/group"
        payload = {"rows": rows, "startIndex": start_index, "groupId": group_id}
        resp = self.session.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        notes = []
        for item in data.get('webNotes', []):
            notes.append({
                'noteId': item['noteId'],
                'title_enc': item.get('title', ''),
                'summary_enc': item.get('summary', ''),
                'contentVersion': item.get('contentVersion', 0),
            })
        return notes

    def get_note_body(self, note_id: str):
        url = "https://note-api.wps.cn/notesvr/get/notebody"
        payload = {"noteIds": [note_id]}
        resp = self.session.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        bodies = data.get('noteBodies', [])
        if not bodies:
            return None, None
        body_info = bodies[0]
        return body_info.get('body'), body_info.get('bodyType', 0)

    def crawl_all_notes(self):
        self.fetch_and_decrypt_master_key()
        groups = self.get_groups()
        if not groups:
            return []
        all_notes = []
        for group in groups:
            start = 0
            rows = 100
            while True:
                notes_meta = self.get_notes_by_group(group['groupId'], rows, start)
                if not notes_meta:
                    break
                for meta in notes_meta:
                    title_plain = self.decrypt_title_summary(meta['title_enc'])
                    enc_body, body_type = self.get_note_body(meta['noteId'])
                    if enc_body:
                        try:
                            content = self.decrypt_note_body(enc_body, body_type)
                        except:
                            content = ""
                    else:
                        content = ""
                    all_notes.append({
                        'groupId': group['groupId'],
                        'groupName': group['groupName'],
                        'noteId': meta['noteId'],
                        'title': title_plain,
                        'content': content,
                        'contentVersion': meta['contentVersion'],
                    })
                if len(notes_meta) < rows:
                    break
                start += rows
        return all_notes

    def get_remind_notes(self, month: str, rows=300, start_index=0):
        year, mon = map(int, month.split('/'))
        first_day = datetime(year, mon, 1)
        if mon == 12:
            next_month = datetime(year+1, 1, 1)
        else:
            next_month = datetime(year, mon+1, 1)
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
        resp = self.session.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return data.get('webNotes', [])

    def crawl_calendar_notes(self, month: str):
        self.fetch_and_decrypt_master_key()
        notes_meta = self.get_remind_notes(month)
        result = []
        for meta in notes_meta:
            title_plain = self.decrypt_title_summary(meta.get('title', ''))
            summary_plain = self.decrypt_title_summary(meta.get('summary', ''))
            enc_body, body_type = self.get_note_body(meta['noteId'])
            if enc_body:
                try:
                    content = self.decrypt_note_body(enc_body, body_type)
                except:
                    content = ""
            else:
                content = ""
            note_data = dict(meta)
            note_data['title_decrypted'] = title_plain
            note_data['summary_decrypted'] = summary_plain
            note_data['content_decrypted'] = content
            result.append(note_data)
        return result

# ---------- 图片处理辅助函数 ----------
def process_images_for_note(note_data: dict, save_dir: str, crawler) -> dict:
    """提取图片哈希并下载"""
    content = note_data.get('content_decrypted', '')
    if not content:
        return note_data
    note_id = note_data.get('noteId')
    if not note_id:
        return note_data
    # 提取图片哈希（格式 notes-uid-哈希）
    pattern = r'notes-\d+-([a-f0-9]+)'
    hashes = re.findall(pattern, content)
    if not hashes:
        return note_data
    new_content = content
    for file_hash in hashes:
        local_path = crawler.download_image(note_id, file_hash, save_dir)
        if local_path:
            old_mark = f"notes-{crawler.uid}-{file_hash}"
            new_content = new_content.replace(f"![]({old_mark})", f"![]({local_path})")
    note_data['content_with_local_images'] = new_content
    return note_data

# ---------- 辅助函数（登录、GUI等） ----------
def build_cookie_string(creds):
    cookie_parts = []
    if creds.get('wps_sid'):
        cookie_parts.append(f"wps_sid={creds['wps_sid']}")
    if creds.get('kso_sid'):
        cookie_parts.append(f"kso_sid={creds['kso_sid']}")
    if creds.get('uid'):
        cookie_parts.append(f"uid={creds['uid']}")
    return '; '.join(cookie_parts)

async def login_and_get_credentials():
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto("https://account.wps.cn/")
        wps_sid = None
        while not wps_sid:
            await asyncio.sleep(2)
            cookies = await context.cookies()
            for c in cookies:
                if c['name'] == 'wps_sid' and c['value']:
                    wps_sid = c['value']
                    break
        await page.goto("https://note.wps.cn/")
        try:
            await page.wait_for_selector(".group-note-list", timeout=10000)
        except:
            pass
        cookies = await context.cookies()
        cookie_dict = {c['name']: c['value'] for c in cookies}
        wps_sid = cookie_dict.get('wps_sid')
        kso_sid = cookie_dict.get('kso_sid')
        uid = cookie_dict.get('uid')
        await browser.close()
        return {
            'wps_sid': wps_sid,
            'kso_sid': kso_sid,
            'uid': uid,
        }

def run_login_sync():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    return loop.run_until_complete(login_and_get_credentials())

# ---------- GUI ----------
class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("WPS便签抓取工具")
        self.root.geometry("650x600")
        self.root.resizable(True, True)
        self.credentials = None
        self.crawler = None
        self.setup_ui()

    def setup_ui(self):
        info = tk.Label(self.root, text="欢迎使用 WPS 便签抓取工具\n点击「登录授权」将会弹出浏览器窗口，请扫码登录。", justify=tk.LEFT)
        info.pack(pady=10)

        frame1 = tk.Frame(self.root)
        frame1.pack(pady=5)
        self.login_btn = tk.Button(frame1, text="1. 登录授权", command=self.login_thread, width=15)
        self.login_btn.pack(side=tk.LEFT, padx=5)
        self.crawl_btn = tk.Button(frame1, text="2. 抓取全部便签", command=self.crawl_thread, state=tk.DISABLED, width=15)
        self.crawl_btn.pack(side=tk.LEFT, padx=5)
        self.save_btn = tk.Button(frame1, text="保存全部便签", command=self.save_result, state=tk.DISABLED, width=15)
        self.save_btn.pack(side=tk.LEFT, padx=5)

        frame2 = tk.Frame(self.root)
        frame2.pack(pady=5)
        tk.Label(frame2, text="月份 (YYYY/MM):").pack(side=tk.LEFT, padx=5)
        self.month_entry = tk.Entry(frame2, width=10)
        self.month_entry.pack(side=tk.LEFT, padx=5)
        self.month_entry.insert(0, datetime.now().strftime("%Y/%m"))
        self.calendar_btn = tk.Button(frame2, text="📅 导出日历", command=self.calendar_thread, state=tk.DISABLED, width=15)
        self.calendar_btn.pack(side=tk.LEFT, padx=5)

        self.download_images_var = tk.IntVar(value=1)
        tk.Checkbutton(self.root, text="下载图片附件", variable=self.download_images_var).pack(pady=2)

        self.status_text = scrolledtext.ScrolledText(self.root, height=16, state=tk.NORMAL)
        self.status_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        self.log("就绪，请点击「登录授权」开始。")

    def log(self, msg):
        self.status_text.insert(tk.END, msg + "\n")
        self.status_text.see(tk.END)
        self.root.update_idletasks()

    def login_thread(self):
        self.login_btn.config(state=tk.DISABLED)
        self.log("正在启动浏览器，请在弹出的窗口中扫码登录...")
        thread = threading.Thread(target=self.do_login)
        thread.daemon = True
        thread.start()

    def do_login(self):
        try:
            creds = run_login_sync()
            if creds and creds.get('wps_sid') and creds.get('uid'):
                self.credentials = creds
                self.log("✅ 登录成功！已获取凭证。")
                self.root.after(0, lambda: self.crawl_btn.config(state=tk.NORMAL))
                self.root.after(0, lambda: self.calendar_btn.config(state=tk.NORMAL))
            else:
                self.log("❌ 登录失败，未获取到有效凭证。")
                self.root.after(0, lambda: self.login_btn.config(state=tk.NORMAL))
        except Exception as e:
            self.log(f"❌ 登录过程中发生错误: {e}")
            self.root.after(0, lambda: self.login_btn.config(state=tk.NORMAL))

    def crawl_thread(self):
        self.crawl_btn.config(state=tk.DISABLED)
        self.log("开始抓取全部便签，请稍候...（可能需要几十秒到几分钟）")
        thread = threading.Thread(target=self.do_crawl)
        thread.daemon = True
        thread.start()

    def do_crawl(self):
        try:
            cookie_str = build_cookie_string(self.credentials)
            uid = self.credentials['uid']
            self.crawler = WpsNoteCrawler(cookie_str, uid)
            notes = self.crawler.crawl_all_notes()
            self.notes = notes
            self.log(f"✅ 抓取完成！共 {len(notes)} 条便签。")
            self.root.after(0, lambda: self.save_btn.config(state=tk.NORMAL))
        except Exception as e:
            self.log(f"❌ 抓取失败: {e}")
            self.root.after(0, lambda: self.crawl_btn.config(state=tk.NORMAL))

    def save_result(self):
        if not hasattr(self, 'notes') or not self.notes:
            self.log("没有数据可保存，请先抓取。")
            return
        file_path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files", "*.json")])
        if not file_path:
            return
        if self.download_images_var.get() == 1 and self.crawler:
            self.log("正在下载图片附件...")
            save_dir = os.path.join(os.path.dirname(file_path), "images")
            os.makedirs(save_dir, exist_ok=True)
            updated_notes = []
            total = len(self.notes)
            for idx, note in enumerate(self.notes):
                self.log(f"处理图片 {idx+1}/{total}: {note.get('title', '无标题')}")
                updated = process_images_for_note(note, save_dir, self.crawler)
                updated_notes.append(updated)
            self.notes = updated_notes
            self.log("图片下载完成。")
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(self.notes, f, ensure_ascii=False, indent=2)
        self.log(f"已保存到 {file_path}")

    def calendar_thread(self):
        self.calendar_btn.config(state=tk.DISABLED)
        month = self.month_entry.get().strip()
        if not month:
            month = datetime.now().strftime("%Y/%m")
            self.month_entry.delete(0, tk.END)
            self.month_entry.insert(0, month)
        self.log(f"正在抓取 {month} 的提醒便签...")
        thread = threading.Thread(target=self.do_calendar_crawl, args=(month,))
        thread.daemon = True
        thread.start()

    def do_calendar_crawl(self, month):
        try:
            cookie_str = build_cookie_string(self.credentials)
            uid = self.credentials['uid']
            self.crawler = WpsNoteCrawler(cookie_str, uid)
            notes = self.crawler.crawl_calendar_notes(month)
            self.calendar_notes = notes
            self.log(f"✅ 日历抓取完成！共 {len(notes)} 条提醒便签。")
            self.root.after(0, self.save_calendar_result)
        except Exception as e:
            self.log(f"❌ 日历抓取失败: {e}")
        finally:
            self.root.after(0, lambda: self.calendar_btn.config(state=tk.NORMAL))

    def save_calendar_result(self):
        if not hasattr(self, 'calendar_notes') or not self.calendar_notes:
            self.log("没有日历数据可保存。")
            return
        file_path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files", "*.json")])
        if not file_path:
            return
        if self.download_images_var.get() == 1 and self.crawler:
            self.log("正在下载图片附件...")
            save_dir = os.path.join(os.path.dirname(file_path), "images")
            os.makedirs(save_dir, exist_ok=True)
            updated_notes = []
            total = len(self.calendar_notes)
            for idx, note in enumerate(self.calendar_notes):
                self.log(f"处理图片 {idx+1}/{total}: {note.get('title_decrypted', '无标题')}")
                updated = process_images_for_note(note, save_dir, self.crawler)
                updated_notes.append(updated)
            self.calendar_notes = updated_notes
            self.log("图片下载完成。")
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(self.calendar_notes, f, ensure_ascii=False, indent=2)
        self.log(f"日历数据已保存到 {file_path}")

    def run(self):
        self.root.mainloop()

if __name__ == '__main__':
    import subprocess
    try:
        subprocess.run(['playwright', 'install', 'chromium'], check=True, capture_output=True)
    except:
        subprocess.run([sys.executable, '-m', 'playwright', 'install', 'chromium'], check=True)
    app = App()
    app.run()