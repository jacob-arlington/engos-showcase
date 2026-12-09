#!/bin/sh
set -eu

nginx -t
nginx
for path in / /index.html /a-client-route; do
  headers=$(wget --server-response --spider "http://127.0.0.1:8080$path" 2>&1)
  printf '%s\n' "$headers" | grep -qi 'Cache-Control: no-cache'
  printf '%s\n' "$headers" | grep -qi 'X-Content-Type-Options: nosniff'
  printf '%s\n' "$headers" | grep -qi 'X-Frame-Options: DENY'
done
echo 'Application shell and client routes revalidate and retain security headers.'
