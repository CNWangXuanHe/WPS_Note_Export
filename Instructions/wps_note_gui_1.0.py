import asyncio
import json
import base64
import gzip
import hashlib
import requests
import sys
import os
from urllib.parse import unquote
from playwright.async_api import async_playwright
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
import tkinter as tk
from tkinter import scrolledtext, messagebox
import threading

# ---------- 爬虫核心类 ----------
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

    def fetch_and_decrypt_master_key(self):
        url = "https://note-api.wps.cn/notesvr/get/web-config"
        resp = self.session.post(url, json={"test": "test"})
        resp.raise_for_status()
        data = resp.json()
        encrypted_key = data.get('aesPassword')
        if not encrypted_key:
            raise Exception("获取配置失败")
        self.master_key = self._decrypt_secondary(encrypted_key)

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
        # 自动安装浏览器（如果未安装）
        # 注意：此操作需要网络，且会下载约 300MB 浏览器
        browser = await p.chromium.launch(headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto("https://account.wps.cn/")
        # 等待登录成功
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
        self.root.geometry("600x500")
        self.root.resizable(True, True)
        self.credentials = None
        self.setup_ui()

    def setup_ui(self):
        # 说明标签
        info = tk.Label(self.root, text="欢迎使用 WPS 便签抓取工具\n点击「登录授权」将会弹出浏览器窗口，请扫码登录。", justify=tk.LEFT)
        info.pack(pady=10)

        # 按钮框架
        frame = tk.Frame(self.root)
        frame.pack(pady=5)
        self.login_btn = tk.Button(frame, text="1. 登录授权", command=self.login_thread, width=15)
        self.login_btn.pack(side=tk.LEFT, padx=5)
        self.crawl_btn = tk.Button(frame, text="2. 开始抓取", command=self.crawl_thread, state=tk.DISABLED, width=15)
        self.crawl_btn.pack(side=tk.LEFT, padx=5)
        self.save_btn = tk.Button(frame, text="保存结果", command=self.save_result, state=tk.DISABLED, width=15)
        self.save_btn.pack(side=tk.LEFT, padx=5)

        # 状态文本框
        self.status_text = scrolledtext.ScrolledText(self.root, height=20, state=tk.NORMAL)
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
            else:
                self.log("❌ 登录失败，未获取到有效凭证。")
                self.root.after(0, lambda: self.login_btn.config(state=tk.NORMAL))
        except Exception as e:
            self.log(f"❌ 登录过程中发生错误: {e}")
            self.root.after(0, lambda: self.login_btn.config(state=tk.NORMAL))

    def crawl_thread(self):
        self.crawl_btn.config(state=tk.DISABLED)
        self.log("开始抓取便签，请稍候...（可能需要几十秒到几分钟）")
        thread = threading.Thread(target=self.do_crawl)
        thread.daemon = True
        thread.start()

    def do_crawl(self):
        try:
            cookie_str = build_cookie_string(self.credentials)
            uid = self.credentials['uid']
            crawler = WpsNoteCrawler(cookie_str, uid)
            notes = crawler.crawl_all_notes()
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
        from tkinter import filedialog
        file_path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files", "*.json")])
        if file_path:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(self.notes, f, ensure_ascii=False, indent=2)
            self.log(f"已保存到 {file_path}")

    def run(self):
        self.root.mainloop()

if __name__ == '__main__':
    # 确保 playwright 浏览器已安装（首次运行会下载）
    import subprocess
    try:
        subprocess.run(['playwright', 'install', 'chromium'], check=True, capture_output=True)
    except:
        # 如果 playwright 命令不可用，尝试通过 Python 模块安装
        subprocess.run([sys.executable, '-m', 'playwright', 'install', 'chromium'], check=True)
    app = App()
    app.run()