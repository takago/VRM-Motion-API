import asyncio
import logging
import ssl
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi import HTTPException
from motion_api import voice
from voice_to_vrma.config import Config


@pytest.mark.parametrize('stage', ['ASR', 'LLM'])
@pytest.mark.parametrize('kind,code', [('tls',502), ('timeout',504), ('status',429)])
def test_upstream_error(stage, kind, code, caplog):
    secret = 'DO_NOT_LOG_THIS_SECRET'
    request = httpx.Request('POST', 'https://example.test/v1', headers={'Authorization':secret})
    async def prepare(self, *args, on_event, **kwargs):
        if stage == 'LLM':
            from types import SimpleNamespace
            on_event(SimpleNamespace(type='llm.started'))
        if kind == 'tls':
            try:
                raise ssl.SSLCertVerificationError(1, secret)
            except ssl.SSLCertVerificationError as e:
                # A manually constructed SSL exception lacks verify_code on some Python versions.
                e.verify_code = 20
                raise httpx.ConnectError(secret, request=request) from e
        if kind == 'timeout':
            raise httpx.ReadTimeout(secret, request=request)
        raise httpx.HTTPStatusError(secret, request=request, response=httpx.Response(429, request=request))
    with patch.object(voice,'load_voice_config',return_value=Config()), patch.object(voice.VoiceToVRMA,'prepare',prepare), caplog.at_level(logging.WARNING):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(voice.plan_bytes(b'audio','sample.wav',None))
    assert exc.value.status_code == code
    assert stage in exc.value.detail and stage in caplog.text
    assert secret not in caplog.text and secret not in exc.value.detail
    assert {'tls':'certificate_verify_code=20','timeout':'ReadTimeout','status':'HTTP 429'}[kind] in caplog.text


def test_tls_context_failure(caplog):
    with patch.object(voice,'load_voice_config',return_value=Config()), patch.object(voice.ssl,'create_default_context',side_effect=FileNotFoundError(2,'private path')), caplog.at_level(logging.WARNING):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(voice.plan_bytes(b'audio','sample.wav',None))
    assert exc.value.status_code == 503
    assert 'FileNotFoundError' in caplog.text and 'private path' not in caplog.text


def test_system_ca_bundle(monkeypatch):
    path = Path('/etc/ssl/certs/ca-certificates.crt')
    if not path.is_file():
        pytest.skip('Linux system CA bundle unavailable')
    monkeypatch.setenv('SSL_CERT_FILE',str(path))
    context = ssl.create_default_context()
    assert context.cert_store_stats()['x509_ca'] > 0
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


def test_invalid_explicit_ca_bundle(monkeypatch, tmp_path):
    ca = tmp_path / 'invalid.pem'
    ca.write_text('not a certificate')
    monkeypatch.setenv('SSL_CERT_FILE',str(ca))
    with patch.object(voice,'load_voice_config',return_value=Config()):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(voice.plan_bytes(b'audio','sample.wav',None))
    assert exc.value.status_code == 503
