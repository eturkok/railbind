#!/bin/sh
set -eu
cd "$(dirname "$0")"
printf '\nRailBind  ·  http://127.0.0.1:%s\n\n' "${PORT:-8080}"
exec ./run.sh
