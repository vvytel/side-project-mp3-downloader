#!/bin/bash
cd "$(dirname "$0")" || exit 1

if [ ! -x venv/bin/python ]; then
  echo "First run, setting up (this takes a minute)..."
  if ! python3 -m venv venv; then
    echo "Could not create the environment. Please install Python 3 from https://www.python.org/downloads/"
    read -r -p "Press Enter to close"
    exit 1
  fi
  if ! venv/bin/pip install -r requirements.txt; then
    echo "Installing the requirements failed. Check your internet connection and try again."
    read -r -p "Press Enter to close"
    exit 1
  fi
fi

exec venv/bin/python gui.py
