#!/bin/sh
set -eu
cd "$(dirname "$0")"
checker=${LEAN:-lean}
"$checker" --version
"$checker" Reutilisation.lean
"$checker" Detach.lean
"$checker" CheckoutKey.lean
