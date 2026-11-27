#!/bin/sh
# macOS: double-click to start (needs the executable bit). Linux: run `sh "Story Reader.command"`.
cd "$(dirname "$0")" && exec python3 server.py "$@"
