#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/build"
curl -fsSL https://github.com/roadrunner-server/roadrunner/releases/download/v3.5.0/roadrunner-3.5.0-linux-amd64.tar.gz -o rr.tar.gz
echo '0a5ca9427c62206b64a27f4c4537fcad2c4a692ca9dac9a6bfe8f549263a3d2a  rr.tar.gz' | sha256sum -c -
tar xf rr.tar.gz --strip-components=1 roadrunner-3.5.0-linux-amd64/rr
