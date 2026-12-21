"""Bootstrap a local environment and launch the match centre."""
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from threading import Timer

os.chdir(Path(__file__).resolve().parent)
python = Path(".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
if not python.exists():
    subprocess.check_call([sys.executable, "-m", "venv", ".venv"])
subprocess.check_call([python, "-m", "pip", "install", "-r", "requirements.txt"])
subprocess.check_call([python, "-m", "unittest", "discover", "-s", "tests", "-v"])
if "--test" not in sys.argv:
    Timer(2, webbrowser.open, args=["http://127.0.0.1:8000"]).start()
    subprocess.call([python, "-m", "uvicorn", "main:app", "--port", "8000", "--no-access-log"])
