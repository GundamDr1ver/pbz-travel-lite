"""Resolve local modules explicitly when running the bundled interpreter in isolation."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

if __name__ == '__main__':
    try:
        from app import main
        main()
    except Exception:
        import traceback
        if sys.platform != 'win32':
            raise
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, traceback.format_exc(), '无限穿梭符 · 启动失败', 0x10)
