#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
umask 077
if [ -e .env ]; then
    echo '已存在根目录 .env，保留原配置。'
    exit 0
fi
admin=$(openssl rand -hex 32)
app=$(openssl rand -hex 32)
jwt=$(openssl rand -hex 48)
set -C
printf 'DB_ADMIN_PASSWORD=%s\nDB_APP_PASSWORD=%s\nJWT_SIGNING_KEY=%s\n' "$admin" "$app" "$jwt" > .env
