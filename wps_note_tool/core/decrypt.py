import base64
import gzip
import hashlib
from urllib.parse import unquote
from typing import Optional

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad


SECONDARY_KEY = "H9n&S@oGohGpV6d7*"
IV = b'5150956153345366'


def _md5_key(key: str) -> bytes:
    return hashlib.md5(key.encode('utf-8')).digest()


def decrypt_secondary(encrypted_b64: str, secondary_key: str, iv: bytes) -> str:
    decoded = unquote(encrypted_b64)
    key = _md5_key(secondary_key)
    ciphertext = base64.b64decode(decoded)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    plain = unpad(cipher.decrypt(ciphertext), AES.block_size)
    return plain.decode('utf-8')


def aes_cbc_decrypt(encrypted_b64: str, master_key: str, iv: bytes) -> str:
    key = _md5_key(master_key)
    ciphertext = base64.b64decode(encrypted_b64)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    plain = unpad(cipher.decrypt(ciphertext), AES.block_size)
    return plain.decode('utf-8')


def decrypt_s3_credential(encrypted: str, real_key: str, iv: bytes) -> str:
    if not encrypted:
        return ""
    key = _md5_key(real_key)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    ciphertext = base64.b64decode(encrypted)
    plain = unpad(cipher.decrypt(ciphertext), AES.block_size)
    return plain.decode('utf-8')


def decrypt_note_body(encrypted_b64: str, master_key: str, iv: bytes, body_type: int) -> str:
    key = _md5_key(master_key)
    ciphertext = base64.b64decode(encrypted_b64)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    plain_bytes = unpad(cipher.decrypt(ciphertext), AES.block_size)
    if body_type == 1:
        plain = gzip.decompress(plain_bytes).decode('utf-8')
    else:
        plain = plain_bytes.decode('utf-8')
    return plain
