"""Pinned OpenAL Soft i386 payload and PE validation helpers."""
from pathlib import Path
import struct

VERSION = '1.25.2'
REVISION = 'b2c48f7718ef3fcf67921a8b6534c4914e328970'
DLL_NAME = 'OpenAL32.dll'
MACHINE_I386 = 0x014C
PE32_MAGIC = 0x010B
REQUIRED_EXPORTS = {
    'alBufferData', 'alGenSources', 'alGetError', 'alSourcePlay',
    'alcCreateContext', 'alcOpenDevice',
}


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
    if magic != PE32_MAGIC:
        raise ValueError(f'expected PE32, got optional-header magic {magic:#x}')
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


def exported_names(data):
    """Return named exports from a PE32 image without third-party tools."""
    _, _, _, optional, rva_offset = _pe_layout(data)
    export_rva, export_size = struct.unpack_from('<II', data, optional + 96)
    if not export_rva or export_size < 40:
        raise ValueError('missing PE export directory')
    directory = rva_offset(export_rva)
    number_of_names = struct.unpack_from('<I', data, directory + 24)[0]
    names_rva = struct.unpack_from('<I', data, directory + 32)[0]
    names = rva_offset(names_rva)
    return {
        _cstring(data, rva_offset(struct.unpack_from('<I', data, names + i * 4)[0]))
        for i in range(number_of_names)
    }


def validate_image(path):
    """Validate that a payload is an i386 OpenAL Soft DLL with core exports."""
    path = Path(path)
    data = path.read_bytes()
    _, machine, characteristics, _, _ = _pe_layout(data)
    if machine != MACHINE_I386:
        raise ValueError(f'{path} has PE machine {machine:#x}, expected i386')
    if not characteristics & 0x2000:
        raise ValueError(f'{path} is not marked as a DLL')
    missing = REQUIRED_EXPORTS - exported_names(data)
    if missing:
        raise ValueError(f'{path} lacks OpenAL exports: {", ".join(sorted(missing))}')
    return data
