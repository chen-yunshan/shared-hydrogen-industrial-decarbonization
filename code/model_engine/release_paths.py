from pathlib import Path

def release_root():
    return Path(__file__).resolve().parents[2]
