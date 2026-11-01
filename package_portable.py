"""Package the prepared official Windows runtime and the single-feature panel."""
import hashlib
from pathlib import Path
import struct
import zipfile

SOURCE = Path(__file__).resolve().parent
FILES = ('app.py', 'core.py', 'teleport_unlock.py', 'runtime_paths.py', 'profile.json',
         'launch.pyw', '启动修改器.cmd', '自检.cmd', 'README.md',
         'test_app.py', 'test_teleport_unlock.py', 'package_portable.py')
REQUIRED_RUNTIME = ('python.exe', 'pythonw.exe', 'python313.dll', 'python313.zip',
                    'python313._pth', 'LICENSE.txt', 'COMPONENTS.json',
                    '_ctypes.pyd', '_hashlib.pyd', 'libcrypto-3.dll', 'libffi-8.dll',
                    'DLLs/_tkinter.pyd', 'DLLs/tcl86t.dll', 'DLLs/tk86t.dll',
                    'Lib/tkinter/__init__.py', 'Lib/tkinter/ttk.py',
                    'tcl/tcl8.6/init.tcl', 'tcl/tcl8.6/license.terms',
                    'tcl/tk8.6/tk.tcl', 'tcl/tk8.6/license.terms')


def main():
    for relative in (*FILES, *('runtime/' + p for p in REQUIRED_RUNTIME)):
        if not (SOURCE / relative).is_file():
            raise RuntimeError('Missing package input: ' + relative)
    for name in ('pythonw.exe', 'python313.dll', 'DLLs/_tkinter.pyd'):
        data = (SOURCE / 'runtime' / name).read_bytes()
        nt = struct.unpack_from('<I', data, 60)[0]
        if data[:2] != b'MZ' or data[nt:nt + 6] != b'PE\0\0\x64\x86':
            raise RuntimeError('Not a Windows x64 runtime: ' + name)
    output = SOURCE / 'dist'
    output.mkdir(exist_ok=True)
    archive = output / '影之刃零-无限穿梭符-Windows便携版.zip'
    paths = [SOURCE / p for p in FILES]
    paths += sorted(p for p in (SOURCE / 'runtime').rglob('*')
                    if p.is_file() and '__pycache__' not in p.parts)
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in paths:
            bundle.write(path, Path('PBZ-Travel-Lite') / path.relative_to(SOURCE))
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert len(bundle.namelist()) == len(paths)
        for relative in (*FILES, *('runtime/' + p for p in REQUIRED_RUNTIME)):
            assert 'PBZ-Travel-Lite/' + relative in bundle.namelist()
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (output / 'SHA256SUMS.txt').write_text(f'{digest}  {archive.name}\n', encoding='utf8')
    print(f'{archive}\n{archive.stat().st_size:,} bytes\nSHA256 {digest}')


if __name__ == '__main__':
    main()
