"""Video settings, shared by the host-side Compose check and gateway."""
import json
import os
import sys
from urllib.parse import urlsplit

DEFAULT_URL = "http://video-to-vrma:28004"


def read_video_env(env=None):
    """Explicit flag wins; older .env files retain URL-only behavior."""
    env = os.environ if env is None else env
    flag = str(env.get("VIDEO_ENABLED", "") if env.get("VIDEO_ENABLED") is not None else "").strip().lower()
    url = str(env.get("VIDEO_TO_VRMA_URL") or "").strip().rstrip("/")
    if flag in ("0", "false", "no", "off"):
        return ""
    if flag in ("1", "true", "yes", "on"):
        url = url or DEFAULT_URL
    elif flag:
        raise ValueError("VIDEO_ENABLED: expected a boolean")
    if not url:
        return ""
    try:
        p = urlsplit(url)
        if (p.scheme not in ("http", "https") or not p.hostname
                or p.username is not None or p.query or p.fragment
                or any(c.isspace() for c in url) or "\\" in url or p.port == 0):
            raise ValueError
    except ValueError:
        raise ValueError("VIDEO_TO_VRMA_URL: expected an HTTP(S) base URL") from None
    return url


def local_profile(env):
    """Only explicit enablement requests an extra local container on make up.

    Legacy URL-only deployments may use an external or already running service.
    Explicit up-capture/up-all always start the local container.
    """
    url = read_video_env(env)
    flag = str(env.get("VIDEO_ENABLED", "") if env.get("VIDEO_ENABLED") is not None else "").strip().lower()
    return flag in ("1", "true", "yes", "on") and url == DEFAULT_URL


if __name__ == "__main__":
    try:
        data = json.load(sys.stdin)
        env = data["services"]["motion-api"].get("environment", {})
        url = read_video_env(env)
        if sys.argv[1:] == ["--require-local"]:
            if url != DEFAULT_URL:
                raise ValueError("VIDEO_TO_VRMA_URL: local capture requires http://video-to-vrma:28004; use make up with VIDEO_ENABLED=1 for an external server")
            print("Video-to-VRMA: local capture configured")
        elif sys.argv[1:] == ["--profile"]:
            print("--profile capture" if local_profile(env) else "")
        else:
            print("Video-to-VRMA: configured (connectivity not checked)" if url else "Video-to-VRMA: disabled")
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        message = str(exc) if isinstance(exc, ValueError) and str(exc).startswith(("VIDEO_ENABLED:", "VIDEO_TO_VRMA_URL:")) else "Unable to validate Compose video configuration"
        print(message, file=sys.stderr)
        sys.exit(1)
