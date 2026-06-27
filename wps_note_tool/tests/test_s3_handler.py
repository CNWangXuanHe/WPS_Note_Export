import base64
import hashlib
from unittest.mock import MagicMock, patch

import pytest
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

from wps_note_tool.core.decrypt import IV
from wps_note_tool.core.s3_handler import S3Handler


REAL_KEY = "test-real-key"
UID = "test-uid"
REGION = "ap-east-1"
BUCKET = "test-bucket"
KEY_PREFIX = "notes/"


def _encrypt_credential(value: str, real_key: str, iv: bytes) -> str:
    """模拟 WPS 后端返回的已加密 S3 凭证字段。"""
    key = hashlib.md5(real_key.encode('utf-8')).digest()
    cipher = AES.new(key, AES.MODE_CBC, iv)
    ciphertext = cipher.encrypt(pad(value.encode('utf-8'), AES.block_size))
    return base64.b64encode(ciphertext).decode('utf-8')


def _make_s3_credentials_response(real_key: str, iv: bytes) -> dict:
    return {
        'accessKeyId': _encrypt_credential('AKIDTEST', real_key, iv),
        'secretAccessKey': _encrypt_credential('SECRETTEST', real_key, iv),
        'sessionToken': _encrypt_credential('TOKENTEST', real_key, iv),
        'region': REGION,
        'bucket': BUCKET,
        'keyPrefix': KEY_PREFIX,
        'duration': 3600000,
    }


@pytest.fixture
def s3_handler():
    session = MagicMock()
    return S3Handler(session, real_key=REAL_KEY, uid=UID, iv=IV)


@pytest.fixture
def mock_post_response(s3_handler):
    resp = MagicMock()
    resp.json.return_value = _make_s3_credentials_response(REAL_KEY, IV)
    s3_handler.session.post.return_value = resp
    return resp


@pytest.fixture
def mock_s3_client():
    client = MagicMock()
    client.generate_presigned_url.return_value = 'https://example.com/presigned-url'
    return client


@pytest.fixture
def mock_clean_session():
    response = MagicMock()
    response.status_code = 200
    response.headers = {'Content-Type': 'image/png'}
    response.iter_content.return_value = [b'fake-image-data']

    session = MagicMock()
    session.get.return_value = response
    return session


def test_ensure_s3_client(s3_handler, mock_post_response):
    with patch('wps_note_tool.core.s3_handler.boto3.client') as mock_boto3_client:
        s3_handler.ensure_s3_client()

    s3_handler.session.post.assert_called_once()
    mock_boto3_client.assert_called_once()
    call_args, call_kwargs = mock_boto3_client.call_args
    assert call_args[0] == 's3'
    assert call_kwargs['region_name'] == REGION
    assert call_kwargs['aws_access_key_id'] == 'AKIDTEST'
    assert call_kwargs['aws_secret_access_key'] == 'SECRETTEST'
    assert call_kwargs['aws_session_token'] == 'TOKENTEST'
    assert s3_handler.bucket_name == BUCKET
    assert s3_handler.key_prefix == KEY_PREFIX


def test_download_image_success(s3_handler, mock_post_response, mock_s3_client, mock_clean_session, tmp_path):
    with patch('wps_note_tool.core.s3_handler.boto3.client', return_value=mock_s3_client), \
         patch('wps_note_tool.core.s3_handler.requests.Session', return_value=mock_clean_session):
        result = s3_handler.download_image('note-1', 'abc-def', str(tmp_path))

    assert result == 'images/abc_def.png'
    mock_clean_session.get.assert_called_once()
    saved_file = tmp_path / 'abc_def.png'
    assert saved_file.exists()
    assert saved_file.read_bytes() == b'fake-image-data'


def test_download_image_failure_404(s3_handler, mock_post_response, mock_s3_client, tmp_path):
    failed_response = MagicMock()
    failed_response.status_code = 404
    failed_response.headers = {}
    failed_response.iter_content.return_value = []

    clean_session = MagicMock()
    clean_session.get.return_value = failed_response

    with patch('wps_note_tool.core.s3_handler.boto3.client', return_value=mock_s3_client), \
         patch('wps_note_tool.core.s3_handler.requests.Session', return_value=clean_session):
        result = s3_handler.download_image('note-2', 'xyz', str(tmp_path))

    assert result == ''


def test_download_image_exception_on_generate_url(s3_handler, mock_post_response, mock_s3_client, tmp_path):
    mock_s3_client.generate_presigned_url.side_effect = Exception('presigned url error')

    clean_session = MagicMock()

    with patch('wps_note_tool.core.s3_handler.boto3.client', return_value=mock_s3_client), \
         patch('wps_note_tool.core.s3_handler.requests.Session', return_value=clean_session):
        result = s3_handler.download_image('note-3', 'hash', str(tmp_path))

    assert result == ''
    clean_session.get.assert_not_called()
