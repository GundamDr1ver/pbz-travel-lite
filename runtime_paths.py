"""Bundled assets and persistent action logs."""
import os
from pathlib import Path

RESOURCE_HOME = Path(__file__).resolve().parent


def log_directory():
    local = os.environ.get('LOCALAPPDATA')
    base = Path(local) if local else Path.home() / 'AppData' / 'Local'
    return base / 'PBZTravelLite' / 'logs'
