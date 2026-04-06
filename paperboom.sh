#!/bin/bash
# PaperBoom Quick Start Script for Unix/Mac
# Activates the conda environment and runs PaperBoom

echo "========================================"
echo "PaperBoom - arXiv to Zotero Tool"
echo "========================================"
echo

# Activate conda environment
source ~/miniconda3/etc/profile.d/conda.sh
conda activate paperboom

if [ "$1" = "web" ]; then
  python "$(dirname "$0")/web_main.py"
  exit 0
fi

# Run the command with all arguments
python "$(dirname "$0")/main.py" "$@"
