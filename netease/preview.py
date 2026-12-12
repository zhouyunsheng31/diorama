"""Convenience entry point for the packed-column renderer."""
import subprocess,sys
from pathlib import Path
if __name__=="__main__":
    subprocess.check_call([sys.executable,"measure.py",".","1","CN03"],cwd=Path(__file__).parent)
