#!/bin/bash
# Keep-alive script for Render free tier.
# Pings the /health endpoint to prevent the server from sleeping.
# Run via crontab Monday-Friday, every 8 minutes.
#
# The log lives outside the repo and records failures plus one success per day.

set -u

HEALTH_URL="${KEEPALIVE_HEALTH_URL:-https://nobara-backend.onrender.com/health}"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/nobara-backend"
LOG_FILE="$STATE_DIR/keepalive.log"
LAST_OK_FILE="$STATE_DIR/keepalive-last-ok"

mkdir -p "$STATE_DIR" || exit 1
exec >> "$LOG_FILE" 2>&1

timestamp=$(date '+%Y-%m-%d %H:%M:%S')
today=$(date '+%Y-%m-%d')
response=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "$HEALTH_URL")
response=${response:-000}

if [ "$response" = "200" ]; then
    last_ok=$(cat "$LAST_OK_FILE" 2>/dev/null || true)
    if [ "$last_ok" != "$today" ]; then
        echo "$timestamp - Keep-alive ping OK (HTTP $response)"
        printf '%s\n' "$today" > "$LAST_OK_FILE"
    fi
else
    echo "$timestamp - Keep-alive ping FAILED (HTTP $response)"
fi
