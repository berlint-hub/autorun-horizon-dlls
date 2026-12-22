"""Pinned DSOAL payload (i386) and its validation."""
from pathlib import Path

import openal_payload

VERSION = '0.9'
REVISION = '7ce0fbd4a2f40a8417af0a1e418b44e0c29c7bdf'
DLL_NAME = 'dsound.dll'
# Where Autorun keeps OpenAL Soft for 32-bit programs. DSOAL looks for a copy
# of OpenAL called dsoal-aldrv.dll; this one opens the card's by its path, so
# that there is one OpenAL Soft, and never the program's own, often too old.
OPENAL_PATH = 'C:\\openal-soft\\OpenAL32.dll'
REQUIRED_EXPORTS = {
    'DirectSoundCreate', 'DirectSoundCreate8', 'DirectSoundEnumerateA', 'DirectSoundEnumerateW',
    'DirectSoundCaptureCreate', 'DirectSoundCaptureCreate8', 'DirectSoundCaptureEnumerateA',
    'DirectSoundCaptureEnumerateW', 'DirectSoundFullDuplexCreate', 'GetDeviceID',
    'DllCanUnloadNow', 'DllGetClassObject',
}
SYSTEM_IMPORTS = {'kernel32.dll', 'ole32.dll', 'user32.dll', 'advapi32.dll', 'winmm.dll'}


def validate_image(path):
    """Validate that a payload is DSOAL's 32-bit dsound.dll, opening the card's
    OpenAL Soft and importing nothing a card lacks."""
    path = Path(path)
    data = path.read_bytes()
    machine, magic, characteristics, _, _ = openal_payload._pe_layout(data)
    if machine != openal_payload.MACHINE_I386 or magic != openal_payload.PE32_MAGIC:
        raise ValueError(f'{path} is not a 32-bit x86 image')
    if not characteristics & 0x2000:
        raise ValueError(f'{path} is not marked as a DLL')
    missing = REQUIRED_EXPORTS - openal_payload.exported_names(data)
    if missing:
        raise ValueError(f'{path} lacks DirectSound exports: {", ".join(sorted(missing))}')
    foreign = sorted(m for m in openal_payload.imported_modules(data)
                     if m not in SYSTEM_IMPORTS and not m.startswith(openal_payload.API_SET_PREFIX))
    if foreign:
        raise ValueError(f'{path} imports what a card does not have: {", ".join(foreign)}')
    if OPENAL_PATH.encode('utf-16-le') not in data or 'dsoal-aldrv.dll'.encode('utf-16-le') in data:
        raise ValueError(f'{path} does not open {OPENAL_PATH}')
    return data
