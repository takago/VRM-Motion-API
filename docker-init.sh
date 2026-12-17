#!/bin/sh
set -eu
cd "$(dirname "$0")"
mkdir -p models
if [ -e .env ]; then
    echo 'Keeping existing .env (see .env.example for required settings).'
    exit 0
fi
umask 077
key=$(openssl rand -hex 32)
test "${#key}" -eq 64
admin_key=$(openssl rand -hex 32)
test "${#admin_key}" -eq 64
set -C
sed -e "s/^MOTION_API_KEY=.*/MOTION_API_KEY=$key/" \
    -e "s/^MOTION_ADMIN_KEY=.*/MOTION_ADMIN_KEY=$admin_key/" \
    -e "s/^VRMA_UID=.*/VRMA_UID=$(id -u)/" \
    -e "s/^VRMA_GID=.*/VRMA_GID=$(id -g)/" .env.example > .env
echo 'Created .env with a new API key.'
