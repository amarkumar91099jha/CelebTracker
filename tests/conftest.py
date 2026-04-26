import sys
from pathlib import Path

# Ensure project root is on sys.path so `utils`, `models`, `routes` etc. are importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
