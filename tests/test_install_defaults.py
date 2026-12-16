"""Check first-run defaults and protect existing secrets/settings."""
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
URL = "http://video-to-vrma:28004"


def test_new_init_and_existing_settings(tmp_path):
    for name in ("docker-init.sh", ".env.example"):
        shutil.copyfile(ROOT / name, tmp_path / name)
    subprocess.run(["sh", str(tmp_path / "docker-init.sh")], check=True)
    env = tmp_path / ".env"
    content = env.read_text()
    assert f"VIDEO_TO_VRMA_URL={URL}\n" in content
    key = next(line.split("=", 1)[1] for line in content.splitlines() if line.startswith("MOTION_API_KEY="))
    assert len(key) == 64
    assert (tmp_path / "models").is_dir()
    custom = content.replace(URL, "")
    env.write_text(custom)
    subprocess.run(["sh", str(tmp_path / "docker-init.sh")], check=True)
    assert env.read_text() == custom


def test_compose_distinguishes_unset_and_explicit_empty():
    # Compose's '-' expansion defaults only when unset; ':-' would override empty.
    assert '${VIDEO_TO_VRMA_URL-http://video-to-vrma:28004}' in (ROOT / 'compose.yaml').read_text()
