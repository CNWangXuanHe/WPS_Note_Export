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
from tkinter import scrolledtext, filedialog, messagebox, ttk
import threading
from datetime import datetime

import boto3
from botocore.config import Config

# ---------- 爬虫核心类（增强版） ----------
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
        self.master_key = None
        self.real_key = None
        self.uid = user_key

        self.s3_client = None
        self.bucket_name = None
        self.key_prefix = None
        self.credential_expiry = 0

    # ---------- 加密解密方法（不变） ----------
    def fetch_and_decrypt_master_key(self):
        url = "https://note-api.wps.cn/notesvr/get/web-config"
        resp = self.session.post(url, json={"test": "test"})
        resp.raise_for_status()
        data = resp.json()
        encrypted_key = data.get('aesPassword')
        if not encrypted_key:
            raise Exception("获取配置失败")
        self.master_key = self._decrypt_secondary(encrypted_key)
        try:
            self.real_key = self._decrypt_secondary(self.master_key)
        except Exception:
            self.real_key = self.master_key

    def _decrypt_secondary(self, encrypted_b64: str) -> str:
        decoded = unquote(encrypted_b64)
        key = hashlib.md5(self.SECONDARY_KEY.encode()).digest()
        ciphertext = base64.b64decode(decoded)
        cipher = AES.new(key, AES.MODE_CBC, self.IV)
        plain = unpad(cipher.decrypt(ciphertext), AES.block_size)
        return plain.decode('utf-8')

    def _aes_cbc_decrypt(self, encrypted_b64: str) -> str:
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

    # ---------- S3 凭证与图片下载 ----------
    def _decrypt_s3_credential(self, encrypted: str) -> str:
        if not encrypted:
            return ""
        key = hashlib.md5(self.real_key.encode()).digest()
        cipher = AES.new(key, AES.MODE_CBC, self.IV)
        ciphertext = base64.b64decode(encrypted)
        plain = unpad(cipher.decrypt(ciphertext), AES.block_size)
        return plain.decode('utf-8')

    def _ensure_s3_client(self):
        now = time.time()
        if self.s3_client and now < self.credential_expiry:
            return

        url = "https://note-api.wps.cn/s3/requestdownload"
        resp = self.session.post(url, json={})
        resp.raise_for_status()
        data = resp.json()

        data['accessKeyId'] = self._decrypt_s3_credential(data['accessKeyId'])
        data['secretAccessKey'] = self._decrypt_s3_credential(data['secretAccessKey'])
        data['sessionToken'] = self._decrypt_s3_credential(data['sessionToken'])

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

    def download_image(self, note_id: str, file_hash: str, save_dir: str) -> str:
        if not file_hash:
            return ""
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
                ext = '.png'  # default

            clean_hash = file_hash.replace('/', '_')
            filename = f"{clean_hash}{ext}"
            filepath = os.path.join(save_dir, filename)
            if os.path.exists(filepath):
                return f"images/{filename}"

            with open(filepath, 'wb') as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
            return f"images/{filename}"
        except Exception:
            return ""

    # ---------- 抓取接口（支持回调与图片下载） ----------
    def get_groups(self):
        url = "https://note-api.wps.cn/notesvr/get/notegroup"
        payload = {"lastRequestTime": 0, "excludeInValid": True}
        resp = self.session.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
        groups = []
        for g in data.get('noteGroups', []):
            if g.get('valid') == 1 and g['groupId'] != g.get('userId'):
                groups.append({'groupId': g['groupId'], 'groupName': g['groupName']})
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

    def crawl_all_notes(self, progress_callback=None, download_images=False, image_save_dir=None):
        self.fetch_and_decrypt_master_key()
        groups = self.get_groups()
        if not groups:
            return []
        all_notes = []
        total_estimated = 0  # 先粗略估计，实际循环中动态更新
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
                    note_data = {
                        'groupId': group['groupId'],
                        'groupName': group['groupName'],
                        'noteId': meta['noteId'],
                        'title': title_plain,
                        'content': content,
                        'contentVersion': meta['contentVersion'],
                    }
                    # 处理图片下载（如果启用）
                    if download_images and image_save_dir and content:
                        # 提取图片哈希并下载
                        pattern = r'notes-\d+-([a-f0-9]+)'
                        hashes = re.findall(pattern, content)
                        if hashes:
                            new_content = content
                            for file_hash in hashes:
                                local_path = self.download_image(meta['noteId'], file_hash, image_save_dir)
                                if local_path:
                                    old_mark = f"notes-{self.uid}-{file_hash}"
                                    new_content = new_content.replace(f"![]({old_mark})", f"![]({local_path})")
                                else:
                                    # 下载失败，保留原样
                                    pass
                            note_data['content_with_local_images'] = new_content
                        else:
                            note_data['content_with_local_images'] = content
                    else:
                        note_data['content_with_local_images'] = content

                    all_notes.append(note_data)
                    if progress_callback:
                        progress_callback(len(all_notes), None, title_plain, "success")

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

    def crawl_calendar_notes(self, start_month: str, end_month: str,
                             progress_callback=None, download_images=False, image_save_dir=None):
        self.fetch_and_decrypt_master_key()
        all_notes = []
        # 生成月份列表
        start_dt = datetime.strptime(start_month, "%Y/%m")
        end_dt = datetime.strptime(end_month, "%Y/%m")
        current = start_dt
        while current <= end_dt:
            month_str = current.strftime("%Y/%m")
            notes_meta = self.get_remind_notes(month_str)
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

                # 图片下载
                if download_images and image_save_dir and content:
                    pattern = r'notes-\d+-([a-f0-9]+)'
                    hashes = re.findall(pattern, content)
                    if hashes:
                        new_content = content
                        for file_hash in hashes:
                            local_path = self.download_image(meta['noteId'], file_hash, image_save_dir)
                            if local_path:
                                old_mark = f"notes-{self.uid}-{file_hash}"
                                new_content = new_content.replace(f"![]({old_mark})", f"![]({local_path})")
                            else:
                                pass
                        note_data['content_with_local_images'] = new_content
                    else:
                        note_data['content_with_local_images'] = content
                else:
                    note_data['content_with_local_images'] = content

                all_notes.append(note_data)
                if progress_callback:
                    progress_callback(len(all_notes), None, title_plain, "success")

            # 下个月
            if current.month == 12:
                current = current.replace(year=current.year+1, month=1)
            else:
                current = current.replace(month=current.month+1)
        return all_notes

# ---------- GUI 应用 ----------
class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("WPS 便签/日历 下载工具")
        self.root.geometry("720x650")
        self.root.resizable(True, True)
        self.credentials = None
        self.crawler = None
        self.setup_ui()

    def setup_ui(self):
        # 顶部：登录区域
        frame_login = tk.Frame(self.root)
        frame_login.pack(pady=10, fill=tk.X, padx=10)
        tk.Label(frame_login, text="1. 登录授权：").pack(side=tk.LEFT)
        self.login_btn = tk.Button(frame_login, text="点击登录", command=self.login_thread, width=12)
        self.login_btn.pack(side=tk.LEFT, padx=5)
        self.login_status = tk.Label(frame_login, text="未登录", fg="red")
        self.login_status.pack(side=tk.LEFT, padx=10)

        # 分隔
        ttk.Separator(self.root, orient='horizontal').pack(fill=tk.X, padx=10, pady=5)

        # 内容选择
        frame_content = tk.LabelFrame(self.root, text="2. 选择下载内容", padx=10, pady=10)
        frame_content.pack(fill=tk.X, padx=10, pady=5)

        self.content_var = tk.StringVar(value="all")
        tk.Radiobutton(frame_content, text="全部便签", variable=self.content_var, value="all",
                       command=self.on_content_change).pack(anchor=tk.W)
        tk.Radiobutton(frame_content, text="日历提醒", variable=self.content_var, value="calendar",
                       command=self.on_content_change).pack(anchor=tk.W)

        # 日历范围设置（默认隐藏）
        self.calendar_frame = tk.Frame(frame_content)
        self.calendar_frame.pack(fill=tk.X, pady=5)
        # 全部时间复选框
        self.all_time_var = tk.IntVar(value=1)
        tk.Checkbutton(self.calendar_frame, text="全部时间（从2020/01至今）", variable=self.all_time_var,
                       command=self.on_all_time_toggle).pack(anchor=tk.W)

        # 自定义范围（默认禁用）
        self.range_frame = tk.Frame(self.calendar_frame)
        self.range_frame.pack(fill=tk.X, pady=2)
        tk.Label(self.range_frame, text="起始月份：").pack(side=tk.LEFT)
        self.start_month_entry = tk.Entry(self.range_frame, width=10)
        self.start_month_entry.pack(side=tk.LEFT, padx=5)
        self.start_month_entry.insert(0, "2024/01")
        self.start_month_entry.config(state='disabled')
        tk.Label(self.range_frame, text="  截止月份：").pack(side=tk.LEFT)
        self.end_month_entry = tk.Entry(self.range_frame, width=10)
        self.end_month_entry.pack(side=tk.LEFT, padx=5)
        self.end_month_entry.insert(0, datetime.now().strftime("%Y/%m"))
        self.end_month_entry.config(state='disabled')

        # 图片下载选项
        self.download_images_var = tk.IntVar(value=1)
        tk.Checkbutton(frame_content, text="下载图片附件（并替换正文链接）", variable=self.download_images_var).pack(anchor=tk.W, pady=2)

        # 分隔
        ttk.Separator(self.root, orient='horizontal').pack(fill=tk.X, padx=10, pady=5)

        # 操作按钮
        frame_action = tk.Frame(self.root)
        frame_action.pack(pady=10)
        self.download_btn = tk.Button(frame_action, text="3. 开始下载", command=self.download_thread,
                                      state=tk.DISABLED, width=15, bg='#4CAF50', fg='white')
        self.download_btn.pack()

        # 日志区域
        tk.Label(self.root, text="实时日志：", anchor=tk.W).pack(fill=tk.X, padx=10)
        self.log_text = scrolledtext.ScrolledText(self.root, height=18, state=tk.NORMAL)
        self.log_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.log("就绪，请先登录。")
        self.on_content_change()  # 初始化状态

    def on_content_change(self):
        """切换内容类型时调整日历范围输入框状态"""
        if self.content_var.get() == "calendar":
            self.calendar_frame.pack(fill=tk.X, pady=5)
        else:
            self.calendar_frame.pack_forget()

    def on_all_time_toggle(self):
        """全部时间复选框切换"""
        if self.all_time_var.get() == 1:
            self.start_month_entry.config(state='disabled')
            self.end_month_entry.config(state='disabled')
        else:
            self.start_month_entry.config(state='normal')
            self.end_month_entry.config(state='normal')

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)
        self.root.update_idletasks()

    def login_thread(self):
        self.login_btn.config(state=tk.DISABLED)
        self.log("正在启动浏览器，请在弹出的窗口中扫码登录...")
        threading.Thread(target=self.do_login, daemon=True).start()

    def do_login(self):
        try:
            creds = run_login_sync()
            if creds and creds.get('wps_sid') and creds.get('uid'):
                self.credentials = creds
                self.login_status.config(text="已登录", fg="green")
                self.log("✅ 登录成功！")
                self.root.after(0, lambda: self.download_btn.config(state=tk.NORMAL))
            else:
                self.log("❌ 登录失败，请重试。")
                self.login_status.config(text="登录失败", fg="red")
        except Exception as e:
            self.log(f"❌ 登录错误: {e}")
        finally:
            self.root.after(0, lambda: self.login_btn.config(state=tk.NORMAL))

    def validate_inputs(self):
        """校验用户输入，返回 (valid, error_msg)"""
        if self.content_var.get() == "calendar":
            if self.all_time_var.get() == 0:
                start = self.start_month_entry.get().strip()
                end = self.end_month_entry.get().strip()
                # 检查格式
                if not re.match(r'^\d{4}/\d{2}$', start):
                    return False, "起始月份格式错误，请使用 YYYY/MM"
                if not re.match(r'^\d{4}/\d{2}$', end):
                    return False, "截止月份格式错误，请使用 YYYY/MM"
                # 检查范围
                try:
                    start_dt = datetime.strptime(start, "%Y/%m")
                    end_dt = datetime.strptime(end, "%Y/%m")
                    if start_dt > end_dt:
                        return False, "起始月份不能晚于截止月份"
                except ValueError:
                    return False, "日期解析错误"
        return True, ""

    def download_thread(self):
        # 校验输入
        valid, err = self.validate_inputs()
        if not valid:
            messagebox.showerror("输入错误", err)
            return
        self.download_btn.config(state=tk.DISABLED)
        self.log("开始下载任务...")
        threading.Thread(target=self.do_download, daemon=True).start()

    def do_download(self):
        try:
            cookie_str = build_cookie_string(self.credentials)
            uid = self.credentials['uid']
            self.crawler = WpsNoteCrawler(cookie_str, uid)

            # 准备图片保存目录（先让用户选择保存位置）
            from tkinter import filedialog
            file_path = filedialog.asksaveasfilename(
                defaultextension=".json",
                filetypes=[("JSON files", "*.json")],
                title="保存抓取结果"
            )
            if not file_path:
                self.log("用户取消保存。")
                return

            save_dir = os.path.dirname(file_path)
            image_dir = os.path.join(save_dir, "images")
            if self.download_images_var.get() == 1:
                os.makedirs(image_dir, exist_ok=True)
            else:
                image_dir = None

            # 定义进度回调
            total = 0

            def progress_callback(count, total_notes, title, status):
                nonlocal total
                total = count
                if status == "success":
                    self.log(f"✅ [{count}] {title} 抓取成功")
                else:
                    self.log(f"❌ [{count}] {title} 失败: {status}")

            # 根据内容类型执行
            if self.content_var.get() == "all":
                notes = self.crawler.crawl_all_notes(
                    progress_callback=progress_callback,
                    download_images=(self.download_images_var.get() == 1),
                    image_save_dir=image_dir
                )
                self.log(f"✅ 全部便签抓取完成，共 {len(notes)} 条。")
            else:  # calendar
                if self.all_time_var.get() == 1:
                    start_month = "2020/01"
                    end_month = datetime.now().strftime("%Y/%m")
                else:
                    start_month = self.start_month_entry.get().strip()
                    end_month = self.end_month_entry.get().strip()
                self.log(f"📅 抓取日历提醒：{start_month} 至 {end_month}")
                notes = self.crawler.crawl_calendar_notes(
                    start_month, end_month,
                    progress_callback=progress_callback,
                    download_images=(self.download_images_var.get() == 1),
                    image_save_dir=image_dir
                )
                self.log(f"✅ 日历提醒抓取完成，共 {len(notes)} 条。")

            # 保存 JSON
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(notes, f, ensure_ascii=False, indent=2)
            self.log(f"💾 数据已保存到：{file_path}")

        except Exception as e:
            self.log(f"❌ 下载任务出错: {e}")
            import traceback
            traceback.print_exc()
        finally:
            self.root.after(0, lambda: self.download_btn.config(state=tk.NORMAL))

    def run(self):
        self.root.mainloop()

# ---------- 辅助函数 ----------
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

if __name__ == '__main__':
    import subprocess
    try:
        subprocess.run(['playwright', 'install', 'chromium'], check=True, capture_output=True)
    except:
        subprocess.run([sys.executable, '-m', 'playwright', 'install', 'chromium'], check=True)
    app = App()
    app.run()