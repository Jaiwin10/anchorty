#!/bin/sh
# Hosting platforms hand over the data disk as root's. Take it, then give up every special right before anything else runs.
set -e
if [ "$(id -u)" = 0 ]; then
    mkdir -p "$ANCHORTY_DATA_DIR"
    [ "$(stat -c %u "$ANCHORTY_DATA_DIR")" = 10001 ] || chown -R anchorty:anchorty "$ANCHORTY_DATA_DIR"
    exec setpriv --reuid=10001 --regid=10001 --init-groups --no-new-privs "$@"
fi
exec "$@"
