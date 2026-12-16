#!/bin/sh
# One-time migration from the v0.7.2 source tree / v0.8.0 development archive.
set -eu
cd "$(dirname "$0")/.."
path=backends/voice-to-vrma
url=https://github.com/takago/voice-to-vrma.git
pin=b72e12a0083cfddada0d5c75c956afe1389c2bc2
tag=v0.4.1
fail() { printf '%s\n' "$*" >&2; exit 1; }
[ "$(git rev-parse --show-toplevel)" = "$(pwd -P)" ] || fail 'Run in a Git clone of VRM-Motion-Engine.'
[ "$(git config -f .gitmodules --get "submodule.$path.url")" = "$url" ] || fail 'Unexpected voice-to-vrma URL in .gitmodules.'
entry=$(git ls-files --stage -- "$path")
if [ -z "$entry" ]; then
    [ ! -e "$path" ] || fail "Existing $path found; inspect it before registering the submodule."
    # Verify the remote tag before modifying the superproject index.
    remote=$(git ls-remote --tags "$url" "refs/tags/$tag^{}")
    [ "$(printf '%s\n' "$remote" | cut -f1)" = "$pin" ] || fail "Remote $tag does not resolve to the expected commit."
    git submodule add -- "$url" "$path"
else
    mode=$(printf '%s\n' "$entry" | awk '{print $1}')
    [ "$mode" = 160000 ] || fail "Unexpected tracked files under $path; inspect manually."
    current=$(printf '%s\n' "$entry" | awk '{print $2}')
    [ "$current" = "$pin" ] || fail "Existing gitlink points to $current, not $pin; inspect before changing it."
    git submodule update --init --recursive -- "$path"
fi
[ -z "$(git -C "$path" status --porcelain)" ] || fail 'Voice submodule has local modifications; refusing to switch.'
git -C "$path" checkout --detach "$pin"
[ "$(git -C "$path" rev-parse HEAD)" = "$pin" ] || fail 'Unexpected voice-to-vrma commit.'
git add -- .gitmodules "$path"
printf 'Registered voice-to-vrma %s (%s)\n' "$tag" "$pin"
