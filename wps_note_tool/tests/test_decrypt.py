import base64
import gzip
import hashlib

import pytest
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

from wps_note_tool.core.decrypt import (
    IV,
    SECONDARY_KEY,
    aes_cbc_decrypt,
    decrypt_note_body,
    decrypt_secondary,
)


def _md5_key(key: str) -> bytes:
    return hashlib.md5(key.encode('utf-8')).digest()


def _encrypt_aes_cbc_bytes(plaintext_bytes: bytes, key: str, iv: bytes) -> str:
    """使用 AES/CBC/PKCS7 加密字节并返回 base64 编码的密文。"""
    key_bytes = _md5_key(key)
    cipher = AES.new(key_bytes, AES.MODE_CBC, iv)
    padded = pad(plaintext_bytes, AES.block_size)
    ciphertext = cipher.encrypt(padded)
    return base64.b64encode(ciphertext).decode('utf-8')


def _encrypt_aes_cbc(plaintext: str, key: str, iv: bytes) -> str:
    """使用 AES/CBC/PKCS7 加密字符串并返回 base64 编码的密文。"""
    return _encrypt_aes_cbc_bytes(plaintext.encode('utf-8'), key, iv)


def test_decrypt_secondary_with_known_plaintext():
    plaintext = "Hello, WPS Notes!"
    encrypted_b64 = _encrypt_aes_cbc(plaintext, SECONDARY_KEY, IV)
    result = decrypt_secondary(encrypted_b64, SECONDARY_KEY, IV)
    assert result == plaintext


def test_decrypt_secondary_with_url_encoded_input():
    plaintext = "Test with + and / chars"
    encrypted_b64 = _encrypt_aes_cbc(plaintext, SECONDARY_KEY, IV)
    url_encoded = encrypted_b64.replace('+', '%2B').replace('/', '%2F')
    result = decrypt_secondary(url_encoded, SECONDARY_KEY, IV)
    assert result == plaintext


def test_aes_cbc_decrypt_with_known_plaintext():
    plaintext = "AES CBC decrypt test"
    master_key = "my-master-key-1234"
    encrypted_b64 = _encrypt_aes_cbc(plaintext, master_key, IV)
    result = aes_cbc_decrypt(encrypted_b64, master_key, IV)
    assert result == plaintext


def test_decrypt_note_body_type_0():
    plaintext = "Plain note body content"
    master_key = "master-key-for-body"
    encrypted_b64 = _encrypt_aes_cbc(plaintext, master_key, IV)
    result = decrypt_note_body(encrypted_b64, master_key, IV, body_type=0)
    assert result == plaintext


def test_decrypt_note_body_type_1():
    plaintext = "Gzipped note body content with unicode: 你好世界"
    master_key = "master-key-for-body"
    gzipped = gzip.compress(plaintext.encode('utf-8'))
    encrypted_b64 = _encrypt_aes_cbc_bytes(gzipped, master_key, IV)
    result = decrypt_note_body(encrypted_b64, master_key, IV, body_type=1)
    assert result == plaintext


def test_decrypt_secondary_empty_string_raises():
    with pytest.raises(Exception):
        decrypt_secondary("", SECONDARY_KEY, IV)


def test_aes_cbc_decrypt_empty_string_raises():
    with pytest.raises(Exception):
        aes_cbc_decrypt("", "some-key", IV)


def test_decrypt_note_body_empty_string_raises():
    with pytest.raises(Exception):
        decrypt_note_body("", "some-key", IV, body_type=0)


def test_decrypt_secondary_invalid_base64_raises():
    with pytest.raises(Exception):
        decrypt_secondary("not-valid-base64!!!", SECONDARY_KEY, IV)


def test_aes_cbc_decrypt_invalid_base64_raises():
    with pytest.raises(Exception):
        aes_cbc_decrypt("not-valid-base64!!!", "some-key", IV)


def test_decrypt_note_body_invalid_base64_raises():
    with pytest.raises(Exception):
        decrypt_note_body("not-valid-base64!!!", "some-key", IV, body_type=0)
