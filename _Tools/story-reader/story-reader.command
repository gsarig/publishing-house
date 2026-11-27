#!/bin/sh
# macOS: double-click to start (needs the executable bit). Linux: run `sh story-reader.command`.
cd "$(dirname "$0")" && exec python3 server.py "$@"
