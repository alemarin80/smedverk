#!/usr/bin/env bash
# Installs the pre-push hook into this clone (hooks are not shared by git itself).
set -euo pipefail
cd "$(dirname "$0")/.."
install -m 755 scripts/pre-push.sh .git/hooks/pre-push
echo "pre-push hook installed. Word list: ~/.config/smedverk/blocklist.txt"
