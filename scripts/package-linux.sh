#!/bin/sh
# Keep the original Linux build command working.
exec "$(dirname "$0")/package.sh" "$@"
