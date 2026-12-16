"""Build the diagnostic probe pack (normal build stays unchanged)."""
from pathlib import Path
from build import build, NAME

PROBE_NAME = 'DioramaCN-0.6.0-probe.zip'

if __name__ == '__main__':
    path = build(probe=True, name=PROBE_NAME)
    print(path, path.stat().st_size, 'bytes')
