"""Pinned OpenAL Soft payloads (i386 and x86_64) and PE validation helpers."""
from pathlib import Path
import struct

VERSION = '1.25.2'
REVISION = 'b2c48f7718ef3fcf67921a8b6534c4914e328970'
DLL_NAME = 'OpenAL32.dll'
MACHINE_I386 = 0x014C
MACHINE_AMD64 = 0x8664
PE32_MAGIC = 0x010B
PE32_PLUS_MAGIC = 0x020B
REQUIRED_EXPORTS = {
    'alBufferData', 'alGenSources', 'alGetError', 'alSourcePlay',
    'alcCreateContext', 'alcOpenDevice',
}
# Each build: its PE machine, its optional header's magic, and where in that
# header the data directories start (PE32+ has 64-bit fields before them).
ARCHES = {
    'i386': (MACHINE_I386, PE32_MAGIC, 96),
    'x86_64': (MACHINE_AMD64, PE32_PLUS_MAGIC, 112),
}
# What the DLL may import: Windows' own modules, which a card has in system32
# and syswow64, and the C runtime's api sets, which Wine maps to ucrtbase.dll.
# libc++.dll or libunwind.dll would not be found on a card: the C++ runtime is
# linked in.
SYSTEM_IMPORTS = {'kernel32.dll', 'shell32.dll', 'winmm.dll', 'ole32.dll'}
API_SET_PREFIX = 'api-ms-win-crt-'


def _cstring(data, offset):
    end = data.find(b'\0', offset)
    if end < 0:
        raise ValueError('unterminated PE string')
    return data[offset:end].decode('ascii')


def _pe_layout(data):
    if len(data) < 64 or data[:2] != b'MZ':
        raise ValueError('not a PE image (missing DOS header)')
    pe = struct.unpack_from('<I', data, 0x3C)[0]
    if pe + 24 > len(data) or data[pe:pe + 4] != b'PE\0\0':
        raise ValueError('not a PE image (missing PE header)')
    machine, sections = struct.unpack_from('<HH', data, pe + 4)
    optional_size = struct.unpack_from('<H', data, pe + 20)[0]
    optional = pe + 24
    if optional + optional_size > len(data):
        raise ValueError('truncated PE optional header')
    magic = struct.unpack_from('<H', data, optional)[0]
    if magic == PE32_MAGIC:
        directories = optional + 96
    elif magic == PE32_PLUS_MAGIC:
        directories = optional + 112
    else:
        raise ValueError(f'expected PE32 or PE32+, got optional-header magic {magic:#x}')
    characteristics = struct.unpack_from('<H', data, pe + 22)[0]
    section_table = optional + optional_size
    if section_table + sections * 40 > len(data):
        raise ValueError('truncated PE section table')
    layout = []
    for i in range(sections):
        at = section_table + i * 40
        virtual_size, virtual_address, raw_size, raw_offset = struct.unpack_from('<IIII', data, at + 8)
        layout.append((virtual_address, max(virtual_size, raw_size), raw_offset, raw_size))

    def rva_offset(rva):
        if rva < section_table + sections * 40:
            return rva
        for address, size, raw, raw_size in layout:
            if address <= rva < address + size:
                offset = raw + rva - address
                if offset >= raw + raw_size or offset >= len(data):
                    break
                return offset
        raise ValueError(f'PE RVA {rva:#x} is not backed by file data')

    return machine, magic, characteristics, directories, rva_offset


def exported_names(data):
    """Return named exports from a PE32 or PE32+ image without third-party tools."""
    _, _, _, directories, rva_offset = _pe_layout(data)
    export_rva, export_size = struct.unpack_from('<II', data, directories)
    if not export_rva or export_size < 40:
        raise ValueError('missing PE export directory')
    # Inside the export directory nothing moves between PE32 and PE32+.
    directory = rva_offset(export_rva)
    number_of_names = struct.unpack_from('<I', data, directory + 24)[0]
    names_rva = struct.unpack_from('<I', data, directory + 32)[0]
    names = rva_offset(names_rva)
    return {
        _cstring(data, rva_offset(struct.unpack_from('<I', data, names + i * 4)[0]))
        for i in range(number_of_names)
    }


def imported_modules(data):
    """Return the modules a PE32 or PE32+ image imports at load time, lowercased."""
    _, _, _, directories, rva_offset = _pe_layout(data)
    import_rva = struct.unpack_from('<I', data, directories + 8)[0]
    if not import_rva:
        return set()
    modules, at = set(), rva_offset(import_rva)
    while True:
        name_rva = struct.unpack_from('<I', data, at + 12)[0]
        if not name_rva:
            return modules
        modules.add(_cstring(data, rva_offset(name_rva)).lower())
        at += 20


def validate_image(path, arch='i386'):
    """Validate that a payload is OpenAL Soft's DLL for arch with the core
    exports, importing nothing a card lacks."""
    path = Path(path)
    data = path.read_bytes()
    machine, magic, characteristics, _, _ = _pe_layout(data)
    want_machine, want_magic, _ = ARCHES[arch]
    if machine != want_machine:
        raise ValueError(f'{path} has PE machine {machine:#x}, expected {arch}')
    if magic != want_magic:
        raise ValueError(f'{path} has optional-header magic {magic:#x}, expected {want_magic:#x} for {arch}')
    if not characteristics & 0x2000:
        raise ValueError(f'{path} is not marked as a DLL')
    missing = REQUIRED_EXPORTS - exported_names(data)
    if missing:
        raise ValueError(f'{path} lacks OpenAL exports: {", ".join(sorted(missing))}')
    foreign = sorted(m for m in imported_modules(data)
                     if m not in SYSTEM_IMPORTS and not m.startswith(API_SET_PREFIX))
    if foreign:
        raise ValueError(f'{path} imports what a card does not have: {", ".join(foreign)}')
    return data
