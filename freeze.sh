#!/bin/bash
set -eu
pyinstaller --noconfirm --onedir -n mediaflow --collect-submodules gallery_dl --collect-submodules yt_dlp --collect-data certifi app.py
