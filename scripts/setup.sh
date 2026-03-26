#!/usr/bin/env bash
# NeuralOS one-shot setup
# Usage: bash scripts/setup.sh

set -e
cd "$(dirname "$0")/.."

echo "=== NeuralOS Setup ==="

# Check Python version
python3 -c "import sys; assert sys.version_info >= (3,10), 'Python 3.10+ required'" \
  || { echo "ERROR: Python 3.10+ is required"; exit 1; }

# Create venv if it doesn't exist
if [ ! -d ".venv" ]; then
  echo "Creating virtual environment..."
  python3 -m venv .venv
fi

# Activate
source .venv/bin/activate

# Install
echo "Installing dependencies..."
pip install --upgrade pip -q
pip install -r requirements.txt -q

# Run tests
echo "Running tests..."
python tests/test_integration.py

echo ""
echo "=== Setup complete ==="
echo "Start NeuralOS with: source .venv/bin/activate && python start.py"
