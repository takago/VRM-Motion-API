#!/bin/sh
# Called with every known Compose profile enabled. Never implicitly update a
# sibling backend. The caller has already initialized the required submodules.
set -eu
service=$1
shift
case "$service" in
    motion-api|text-to-vrma|vrma-to-text) ;;
    *) echo "Unknown partial update service: $service" >&2; exit 2 ;;
esac

# up-all/up-capture temporarily set VIDEO_ENABLED=1 even if .env says 0.
# Preserve that explicit local-capture deployment during an API-only rebuild.
# An explicit shell/make VIDEO_ENABLED or managed Compose override still wins.
if [ "$service" = motion-api ]; then
    if [ "${VIDEO_ENABLED+x}" != x ]; then
        capture_id=$("$@" ps --status running -q video-to-vrma)
        api_id=$("$@" ps --status running -q motion-api)
        if [ -n "$capture_id" ] && [ -n "$api_id" ]; then
            previous=$("$@" exec -T motion-api python -c 'import os; print(os.getenv("VIDEO_ENABLED", ""))')
            case "$previous" in
                1|true|yes|on) export VIDEO_ENABLED=1 ;;
            esac
        fi
    fi
    exec "$@" up -d --build --no-deps motion-api
fi

# Preserve first-install behavior (API + selected backend), but never rebuild
# or restart an already running API just to update an individual backend.
api_id=$("$@" ps --status running -q motion-api)
if [ -z "$api_id" ]; then
    exec "$@" up -d --build --no-deps motion-api "$service"
fi
exec "$@" up -d --build --no-deps "$service"
