#!/bin/sh
set -eu
cd "$(dirname "$0")"
checker=${LEAN:-lean}
"$checker" --version
"$checker" OwnedCounter.lean
