"""
Silent launcher for Screen Time (runs without console window).
"""

import os
import sys

# Ensure working directory is the script directory
os.chdir(os.path.dirname(os.path.abspath(__file__)))

from main import main

if __name__ == "__main__":
    main()
