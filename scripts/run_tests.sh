#!/usr/bin/env bash
# Run the full NeuralOS test suite
# Usage: bash scripts/run_tests.sh

set -e
cd "$(dirname "$0")/.."

echo "Running NeuralOS integration tests..."
python -m pytest tests/ -v --tb=short

echo ""
echo "All tests passed."
