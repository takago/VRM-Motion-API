import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from fastapi import HTTPException
from voice_to_vrma.config import Config
from motion_api.voice import load_voice_config
from motion_api.voice_env import read_voice_env

ENV = {'VOICE_ENABLED': '1', 'ASR_BASE_URL': 'https://asr.test/v1/',
       'LLM_BASE_URL': 'https://llm.test/v1', 'ASR_API_KEY': 'asr-secret',
       'LLM_API_KEY': 'llm-secret', 'ASR_MODEL': 'stt', 'LLM_MODEL': 'llm',
       'ASR_LANGUAGE': 'ja', 'LLM_REASONING_EFFORT': 'none', 'VOICE_DURATION': '5'}


def test_disabled():
    assert read_voice_env({}) is None
    assert read_voice_env({'VOICE_ENABLED': '0', 'ASR_BASE_URL': 'invalid'}) is None


def test_settings(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    c = load_voice_config()
    assert isinstance(c, Config)
    assert c.asr.base_url == 'https://asr.test/v1'
    assert c.asr.api_key == 'asr-secret' and c.llm.api_key == 'llm-secret'
    assert c.asr.model == 'stt' and c.llm.model == 'llm'
    assert c.asr.language == 'ja' and c.llm.reasoning_effort == 'none'
    assert c.motion.duration == 5
    assert c.motion.api_key == ''


@pytest.mark.parametrize('key,value', [('ASR_BASE_URL',''), ('LLM_BASE_URL','bad'),
    ('LLM_BASE_URL','https://user:secret@llm.test/v1'), ('VOICE_ENABLED','maybe'),
    ('ASR_TIMEOUT','nan'), ('ASR_RETRIES','6'), ('VOICE_DURATION','61'),
    ('LLM_JSON_MODE','maybe')])
def test_invalid(key, value):
    with pytest.raises(ValueError, match=key):
        read_voice_env({**ENV, key:value})


def test_missing_returns_503(monkeypatch):
    monkeypatch.setenv('VOICE_ENABLED','1')
    monkeypatch.setenv('ASR_BASE_URL','')
    with pytest.raises(HTTPException) as exc:
        load_voice_config()
    assert exc.value.status_code == 503


def test_compose_config_check_no_secrets():
    script = Path(__file__).resolve().parents[1] / 'motion_api/voice_env.py'
    for env, expected in [(ENV, 0), ({**ENV,'LLM_BASE_URL':'bad'}, 1), ({}, 0)]:
        result = subprocess.run([sys.executable, str(script)], input=json.dumps({'services':{'motion-api':{'environment':env}}}), capture_output=True,text=True)
        assert result.returncode == expected
        assert 'asr-secret' not in result.stdout + result.stderr
        assert 'llm-secret' not in result.stdout + result.stderr


def test_compose_voice_variables_only_api():
    root = Path(__file__).resolve().parents[1]
    services = yaml.safe_load((root/'compose.yaml').read_text())['services']
    expected = {line.split('=',1)[0] for line in (root/'.env.example').read_text().splitlines() if line.startswith(('VOICE_', 'ASR_', 'LLM_'))}
    assert expected <= set(services['motion-api']['environment'])
    assert all(not expected.intersection(s.get('environment',{})) for k,s in services.items() if k != 'motion-api')
    api = services['motion-api']
    assert api['environment']['SSL_CERT_FILE'] == '/etc/ssl/certs/ca-certificates.crt'
    assert api['volumes'] == ['motion-settings:/var/lib/motion-engine',{
        'type': 'bind', 'source': '${MOTION_CA_CERT_FILE:-/etc/ssl/certs/ca-certificates.crt}',
        'target': '/etc/ssl/certs/ca-certificates.crt', 'read_only': True,
        'bind': {'create_host_path': False}}]
    assert all('SSL_CERT_FILE' not in s.get('environment', {}) for k,s in services.items() if k != 'motion-api')
