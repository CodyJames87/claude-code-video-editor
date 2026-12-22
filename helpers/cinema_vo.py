#!/usr/bin/env python3
"""Cinema Voiceover B-Roll Reel pipeline. See style/cinema-voiceover-broll.md.

Usage:
  python helpers/cinema_vo.py storyboard --spec cinema/<name>.json
  python helpers/cinema_vo.py all --spec cinema/<name>.json
  python helpers/cinema_vo.py smoke
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cinema_vo.__main__ import main

if __name__ == "__main__":
    main()
