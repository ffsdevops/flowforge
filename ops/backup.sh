#!/bin/sh
# Publish only complete PostgreSQL archives with a readable table of contents.
set -eu
umask 077
while true; do
    tmp=$(mktemp /backups/.flowforge.XXXXXX)
    trap 'rm -f "$tmp"' EXIT
    pg_dump --format=custom --file="$tmp"
    pg_restore --list "$tmp" >/dev/null
    dest="/backups/flowforge-$(date -u +%Y%m%dT%H%M%SZ)-${tmp##*.}.dump"
    mv "$tmp" "$dest"
    echo "Saved $dest"
    if [ "${1:-}" = once ]; then exit 0; fi
    sleep 86400
done
