"""PBZ process identity and read-only metadata; only teleport dispatch writes are retained."""
from __future__ import annotations

import ctypes as C
import ctypes.wintypes as W
import datetime as dt
import hashlib
import json
from pathlib import Path
import struct
import threading
import sys

from runtime_paths import RESOURCE_HOME, log_directory

HOME = RESOURCE_HOME
K = C.WinDLL('kernel32', use_last_error=True) if sys.platform == 'win32' else None


def api(name, args, result):
    if K is None:
        def unavailable(*args):
            raise RuntimeError('连接游戏需要 Windows 64 位系统')
        return unavailable
    f = getattr(K, name)
    f.argtypes, f.restype = args, result
    return f


open_process = api('OpenProcess', [W.DWORD, W.BOOL, W.DWORD], W.HANDLE)
close_handle = api('CloseHandle', [W.HANDLE], W.BOOL)
rpm = api('ReadProcessMemory', [W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)], W.BOOL)
wpm = api('WriteProcessMemory', [W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)], W.BOOL)
snapshot = api('CreateToolhelp32Snapshot', [W.DWORD, W.DWORD], W.HANDLE)
query_path = api('QueryFullProcessImageNameW', [W.HANDLE, W.DWORD, W.LPWSTR, C.POINTER(W.DWORD)], W.BOOL)
exit_code = api('GetExitCodeProcess', [W.HANDLE, C.POINTER(W.DWORD)], W.BOOL)


class ProcessEntry(C.Structure):
    _fields_ = [('size', W.DWORD), ('usage', W.DWORD), ('pid', W.DWORD), ('heap', C.c_size_t),
               ('module', W.DWORD), ('threads', W.DWORD), ('parent', W.DWORD), ('priority', W.LONG),
               ('flags', W.DWORD), ('exe', W.WCHAR * 260)]


process_first = api('Process32FirstW', [W.HANDLE, C.POINTER(ProcessEntry)], W.BOOL)
process_next = api('Process32NextW', [W.HANDLE, C.POINTER(ProcessEntry)], W.BOOL)


class DataWriteError(RuntimeError):
    def __init__(self, message, bytes_written):
        super().__init__(message)
        self.bytes_written = bytes_written


def image_path(handle):
    buffer = C.create_unicode_buffer(32768)
    size = W.DWORD(len(buffer))
    if not query_path(handle, 0, buffer, C.byref(size)):
        raise RuntimeError('无法读取进程路径')
    return Path(buffer.value)


def discover():
    found = []
    snap = snapshot(2, 0)
    if snap == C.c_void_p(-1).value:
        raise RuntimeError('无法枚举游戏进程')
    try:
        entry = ProcessEntry()
        entry.size = C.sizeof(entry)
        ok = process_first(snap, C.byref(entry))
        while ok:
            if entry.exe.casefold() == 'pbz.exe':
                h = open_process(0x1000, False, entry.pid)
                if h:
                    try:
                        p = image_path(h)
                        if p.as_posix().casefold().endswith('/pbz/platform/steam/pbz.exe'):
                            found.append((entry.pid, p))
                    finally:
                        close_handle(h)
            ok = process_next(snap, C.byref(entry))
    finally:
        close_handle(snap)
    if len(found) != 1:
        raise RuntimeError('请先运行游戏；需要且只能存在一个受支持的游戏进程')
    return found[0]


class Game:
    def __init__(self):
        self.lock = threading.RLock()
        self.handle = None
        self.teleport_unlock = None
        self.property_cache = {}
        self.names = {}
        self.profile = json.loads((HOME / 'profile.json').read_text(encoding='utf8'))
        self.pid, self.path = discover()
        with self.path.open('rb') as f:
            digest = hashlib.file_digest(f, 'sha256').hexdigest()
        if digest != self.profile['sha256']:
            raise RuntimeError('游戏版本不匹配，已停止写入；此版本只支持已核对版本')
        self.handle = open_process(0x410, False, self.pid)
        if not self.handle:
            raise RuntimeError('无法读取游戏进程')
        try:
            if image_path(self.handle) != self.path:
                raise RuntimeError('进程身份变化')
            self.base = self.profile['base']
            header = self.read(self.base, 4096)
            nt = struct.unpack_from('<I', header, 60)[0]
            if header[:2] != b'MZ' or header[nt:nt + 4] != b'PE\0\0':
                raise RuntimeError('游戏映像校验失败')
            if struct.unpack_from('<H', header, nt + 4)[0] != 0x8664:
                raise RuntimeError('需要已核对的 64 位游戏')
            if struct.unpack_from('<I', header, nt + 80)[0] != self.profile['image_size']:
                raise RuntimeError('游戏映像大小变化')
            self.refresh_pool()
            if self.name(0) != 'None' or self.name(3) != 'ByteProperty':
                raise RuntimeError('引擎名称池校验失败')
            self.context()
        except BaseException:
            self.close()
            raise

    def alive(self):
        code = W.DWORD()
        return bool(self.handle and exit_code(self.handle, C.byref(code)) and code.value == 259)

    def read(self, address, size):
        if not self.handle or not (0x10000 <= address < 0x7fffffffffff) or not 0 < size <= 1024 * 1024:
            raise RuntimeError('读取目标无效')
        buffer = C.create_string_buffer(size)
        done = C.c_size_t()
        if not rpm(self.handle, address, buffer, size, C.byref(done)) or done.value != size:
            raise RuntimeError('游戏内存读取失败，可能正在切场景或已退出')
        return buffer.raw[:size]

    def qword(self, address):
        return struct.unpack('<Q', self.read(address, 8))[0]

    def refresh_pool(self):
        self.pool = self.base + self.profile['name_pool_rva']
        block, cursor = struct.unpack('<II', self.read(self.pool + 8, 8))
        if not 0 <= block < 8192 or not 0 < cursor <= 131072:
            raise RuntimeError('名称池布局不匹配')
        self.blocks = struct.unpack('<' + 'Q' * (block + 1), self.read(self.pool + 16, 8 * (block + 1)))

    def name(self, index):
        if index in self.names:
            return self.names[index]
        block, offset = index >> 16, (index & 65535) * 2
        if block >= len(self.blocks):
            self.refresh_pool()
        if block >= len(self.blocks):
            raise RuntimeError('对象名称索引无效')
        header = struct.unpack('<H', self.read(self.blocks[block] + offset, 2))[0]
        length, wide = header >> 6, header & 1
        if not 0 < length <= 1023 or offset + 2 + length * (2 if wide else 1) > 131072:
            raise RuntimeError('对象名称布局无效')
        value = self.read(self.blocks[block] + offset + 2, length * (2 if wide else 1)).decode('utf-16-le' if wide else 'utf8')
        self.names[index] = value
        return value

    def obj(self, address):
        data = self.read(address, 40)
        vtable, flags, index, cls, name, number, outer = struct.unpack('<QIiQIIQ', data)
        if not self.base <= vtable < self.base + self.profile['image_size'] or not 0 <= index < 10000000:
            raise RuntimeError('对象身份校验失败')
        return {'address': address, 'index': index, 'class': cls, 'outer': outer, 'flags': flags, 'name': self.name(name)}

    def token(self, address):
        obj = self.obj(address)
        return (address, obj['index'], obj['class'], obj['outer'])

    def class_name(self, address):
        return self.obj(self.obj(address)['class'])['name']

    def property(self, cls, wanted, expected_offset, expected_type, expected_size):
        key = (cls, wanted)
        if key not in self.property_cache:
            seen = set()
            current = cls
            result = None
            while current and current not in seen and len(seen) < 32:
                seen.add(current)
                field = self.qword(current + 80)
                fields = set()
                while field and field not in fields and len(fields) < 1500:
                    fields.add(field)
                    data = self.read(field, 128)
                    name = self.name(struct.unpack_from('<I', data, 32)[0])
                    if name == wanted:
                        kind = self.qword(struct.unpack_from('<Q', data, 8)[0] + 24)
                        size = struct.unpack_from('<I', data, 52)[0]
                        offset = struct.unpack_from('<I', data, 68)[0]
                        result = (offset, kind, size)
                        break
                    field = struct.unpack_from('<Q', data, 16)[0]
                if result:
                    break
                current = self.qword(current + 64)
            if not result:
                raise RuntimeError('缺少已核对字段：' + wanted)
            self.property_cache[key] = result
        if self.property_cache[key] != (expected_offset, expected_type, expected_size):
            raise RuntimeError('字段布局变化，已停止写入：' + wanted)
        return expected_offset

    def context(self):
        if not self.alive():
            raise RuntimeError('游戏已退出')
        world = self.qword(self.base + self.profile['world_rva'])
        if self.class_name(world) != 'World':
            raise RuntimeError('当前世界尚未就绪')
        gi = self.qword(world + 0x228)
        locals_array, count, capacity = struct.unpack('<Qii', self.read(gi + 0x38, 16))
        if not 0 < count <= capacity <= 16:
            raise RuntimeError('本地玩家尚未就绪')
        local = self.qword(locals_array)
        controller = self.qword(local + 0x30)
        pawn = self.qword(controller + 0x2f0)
        if not pawn or pawn != self.qword(controller + 0x358):
            raise RuntimeError('玩家对象正在切换')
        player = self.obj(pawn)
        if player['flags'] & 0x10:
            raise RuntimeError('不能修改默认对象')
        attributes = self.qword(pawn + 0x758)
        attr = self.obj(attributes)
        if attr['outer'] != pawn or self.class_name(attributes) != 'BasicAttributeSet':
            raise RuntimeError('玩家属性归属校验失败')
        return {'world': world, 'controller': controller, 'pawn': pawn, 'attributes': attributes}

    def map_rows(self, address):
        data = self.read(address, 80)
        array, count, capacity = struct.unpack_from('<Qii', data)
        bits, max_bits = struct.unpack_from('<ii', data, 40)
        if not 0 <= count <= capacity <= 4096 or bits != count or not bits <= max_bits <= 8192:
            raise RuntimeError('映射布局不匹配')
        if not count:
            return []
        secondary = struct.unpack_from('<Q', data, 32)[0]
        flags = self.read(secondary, (bits + 7) // 8) if secondary else data[16:32]
        if len(flags) * 8 < bits:
            raise RuntimeError('映射分配标记无效')
        slots = self.read(array, count * 24)
        rows = []
        for i in range(count):
            if flags[i // 8] & (1 << (i % 8)):
                key, value = struct.unpack_from('<QQ', slots, i * 24)
                rows.append((key, value))
        return rows

    def backpack(self, context):
        matches = []
        for _, pointer in self.map_rows(context['world'] + 0x9e0):
            try:
                obj = self.obj(pointer)
                if obj['outer'] == context['world'] and self.class_name(pointer) == 'PBZBackPackSubsystem':
                    matches.append(pointer)
            except (RuntimeError, UnicodeError):
                continue
        if len(matches) != 1:
            raise RuntimeError('背包子系统尚未就绪')
        return matches[0]

    def log(self, row):
        folder = log_directory()
        folder.mkdir(parents=True, exist_ok=True)
        row = {'time_utc': dt.datetime.now(dt.timezone.utc).isoformat(), 'pid': self.pid, **row}
        with (folder / 'actions.jsonl').open('a', encoding='utf8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
            f.flush()

    def start_teleport_unlock(self):
        if self.teleport_unlock is None:
            from teleport_unlock import TeleportUnlock
            self.teleport_unlock = TeleportUnlock(self)
        self.teleport_unlock.start()
        return self.teleport_unlock.status

    def pulse_teleport_unlock(self):
        if self.teleport_unlock:
            self.teleport_unlock.pulse()
            return self.teleport_unlock.status
        return ''

    def stop_teleport_unlock(self):
        if getattr(self, 'teleport_unlock', None):
            self.teleport_unlock.stop()

    def close(self):
        if self.teleport_unlock:
            self.teleport_unlock.close()
        if self.handle:
            close_handle(self.handle)
            self.handle = None
