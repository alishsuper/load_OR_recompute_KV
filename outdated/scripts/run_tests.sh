#!/bin/bash
# Runs the unit tests with the post-restructure path convention:
# root = runtime modules, tools/ = offline analysis, tests/ = tests.
cd "$(dirname "$0")/.."
PYTHONPATH=.:tools .venv/bin/python -m unittest discover -s tests -p 'test_*.py' "$@"
