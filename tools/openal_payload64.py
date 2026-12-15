"""Pinned OpenAL Soft x86_64 payload and PE32+ validation helpers.

The source, its revision and the exports a program needs are the i386
payload's (openal_payload.py): both builds are the same OpenAL Soft. What
differs is the image: PE32+ for AMD64, whose optional header puts its data
directories 16 bytes later than PE32's."""
from pathlib import Path
import struct

from openal_payload import DLL_NAME, REQUIRED_EXPORTS, REVISION, VERSION, _cstring  # noqa: F401

MACHINE_AMD64 = 0x8664
PE32_PLUS_MAGIC = 0x020B
# PE32+ optional header: the data directories start at 112 (PE32: 96).
DATA_DIRECTORIES = 112
# What the DLL may import: Windows' own modules, which a card has in system32,
# and the C runtime's api sets, which Wine maps to ucrtbase.dll. libc++.dll or
# libunwind.dll would not be found on a card: the C++ runtime is linked in.
SYSTEM_IMPORTS = {'kernel32.dll', 'shell32.dll', 'winmm.dll', 'ole32.dll'}
API_SET_PREFIX = 'api-ms-win-crt-'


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
    if magic != PE32_PLUS_MAGIC:
        raise ValueError(f'expected PE32+, got optional-header magic {magic:#x}')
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

    return pe, machine, characteristics, optional, rva_offset


def _directory(data, optional, index):
    return struct.unpack_from('<II', data, optional + DATA_DIRECTORIES + index * 8)


def exported_names(data):
    """Return named exports from a PE32+ image without third-party tools."""
    _, _, _, optional, rva_offset = _pe_layout(data)
    export_rva, export_size = _directory(data, optional, 0)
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
    """Return the modules a PE32+ image imports at load time, lowercased."""
    _, _, _, optional, rva_offset = _pe_layout(data)
    import_rva, _ = _directory(data, optional, 1)
    if not import_rva:
        return set()
    modules, at = set(), rva_offset(import_rva)
    while True:
        name_rva = struct.unpack_from('<I', data, at + 12)[0]
        if not name_rva:
            return modules
        modules.add(_cstring(data, rva_offset(name_rva)).lower())
        at += 20


def validate_image(path):
    """Validate that a payload is an AMD64 OpenAL Soft DLL with core exports
    that imports nothing a card lacks."""
    path = Path(path)
    data = path.read_bytes()
    _, machine, characteristics, _, _ = _pe_layout(data)
    if machine != MACHINE_AMD64:
        raise ValueError(f'{path} has PE machine {machine:#x}, expected AMD64')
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
