#!/bin/sh
set -eu
grep -iq microsoft /proc/version
source_dir=$PWD
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
tar -cf - ci src tests plugin_entry.py herdr-plugin.toml | tar -xf - -C "$scratch"
cd "$scratch"
HERDR_DISABLE_SOUND=1 python3 ci/compat_lane.py "$HERDR_TAG" "$CHANNEL" wsl cron --report "$source_dir/compat-result.json"
