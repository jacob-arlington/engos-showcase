#!/bin/sh
set -eu

OIDC_ISSUER_URL="${OIDC_ISSUER_URL:-https://engos.projectdemo.space/auth/realms/engos}"
export OIDC_ISSUER_URL
envsubst '${OIDC_ISSUER_URL}' \
  < /usr/share/nginx/html/runtime-env.js.template \
  > /tmp/runtime-env.js

exec "$@"
