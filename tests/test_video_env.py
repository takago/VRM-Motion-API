import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from motion_api.video_env import DEFAULT_URL, local_profile, read_video_env

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('env,expected,local', [
    ({}, '', False),
    ({'VIDEO_ENABLED':'0','VIDEO_TO_VRMA_URL':DEFAULT_URL}, '', False),
    ({'VIDEO_ENABLED':0,'VIDEO_TO_VRMA_URL':DEFAULT_URL}, '', False),
    ({'VIDEO_ENABLED':'false','VIDEO_TO_VRMA_URL':'invalid'}, '', False),
    ({'VIDEO_ENABLED':'1'}, DEFAULT_URL, True),
    ({'VIDEO_ENABLED':'yes','VIDEO_TO_VRMA_URL':''}, DEFAULT_URL, True),
    ({'VIDEO_ENABLED':'on','VIDEO_TO_VRMA_URL':DEFAULT_URL+'/'}, DEFAULT_URL, True),
    ({'VIDEO_ENABLED':'true','VIDEO_TO_VRMA_URL':'https://external.test/'}, 'https://external.test', False),
    ({'VIDEO_TO_VRMA_URL':DEFAULT_URL}, DEFAULT_URL, False),
    ({'VIDEO_TO_VRMA_URL':'https://external.test'}, 'https://external.test', False),
    ({'VIDEO_ENABLED':'','VIDEO_TO_VRMA_URL':''}, '', False),
])
def test_video_config(env, expected, local):
    assert read_video_env(env) == expected
    assert local_profile(env) is local

@pytest.mark.parametrize('env,match', [
    ({'VIDEO_ENABLED':'maybe'}, 'VIDEO_ENABLED'),
    ({'VIDEO_ENABLED':'1','VIDEO_TO_VRMA_URL':'bad'}, 'VIDEO_TO_VRMA_URL'),
    ({'VIDEO_ENABLED':'1','VIDEO_TO_VRMA_URL':'http://user:secret@test'}, 'VIDEO_TO_VRMA_URL'),
    ({'VIDEO_ENABLED':'1','VIDEO_TO_VRMA_URL':'http://test:0'}, 'VIDEO_TO_VRMA_URL'),
])
def test_invalid(env, match):
    with pytest.raises(ValueError, match=match):
        read_video_env(env)


def test_cli_and_secret_handling():
    script = ROOT/'motion_api/video_env.py'
    for env, code, profile in [({'VIDEO_ENABLED':'1'},0,'--profile capture'),
                               ({'VIDEO_ENABLED':'0'},0,''),
                               ({'VIDEO_ENABLED':'1','VIDEO_TO_VRMA_URL':'http://user:secret@host'},1,'')]:
        result = subprocess.run([sys.executable,str(script),'--profile'],
            input=json.dumps({'services':{'motion-api':{'environment':env}}}),
            capture_output=True,text=True)
        assert result.returncode == code
        assert result.stdout.strip() == profile
        assert 'secret' not in result.stdout + result.stderr


def test_compose_scope():
    cfg = yaml.safe_load((ROOT/'compose.yaml').read_text())['services']
    assert cfg['motion-api']['environment']['VIDEO_ENABLED'] == '${VIDEO_ENABLED-}'
    assert all('VIDEO_ENABLED' not in s.get('environment',{}) for k,s in cfg.items() if k != 'motion-api')
    assert cfg['video-to-vrma']['profiles'] == ['capture']
    text = (ROOT/'Makefile').read_text()
    assert 'CAPTURE = VIDEO_ENABLED=1 $(COMPOSE)' in text
    assert 'ALL_CAPTURE = VIDEO_ENABLED=1 $(EVERY)' in text
    assert '$(ALL_CAPTURE) up -d --build' in text


def test_explicit_local_capture_rejects_external_endpoint():
    script = ROOT / 'motion_api/video_env.py'
    for url, code in [('', 0), (DEFAULT_URL, 0), ('https://external.test', 1)]:
        result = subprocess.run([sys.executable, str(script), '--require-local'],
            input=json.dumps({'services': {'motion-api': {'environment': {
                'VIDEO_ENABLED': '1', 'VIDEO_TO_VRMA_URL': url}}}}),
            capture_output=True, text=True)
        assert result.returncode == code
