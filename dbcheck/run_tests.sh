#!/bin/sh
# Assisted-by: AI-drafted (Hermes agent, Claude model) per the repo AI policy;
# content is self-reported and pending human review.
# Simple test runner for dbcheck (no Makefile required).
set -e
cd "$(dirname "$0")"
echo "== Running dbcheck unit tests =="
python3 test_dbcheck.py "$@"
echo "All tests finished."
