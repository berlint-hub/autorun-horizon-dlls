import hashlib
import json
from pathlib import Path
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import openal_payload  # noqa: E402
from dsoal_payload import DLL_NAME, OPENAL_PATH, REVISION, VERSION, validate_image  # noqa: E402

INPUTS = ('tools/build-dsoal.py', 'tools/dsoal_payload.py', 'tools/openal_payload.py')
IDENTITY = f'DSOAL {VERSION} i386, static C++ runtime, llvm-mingw 20260505'


class DsoalPayloadTests(unittest.TestCase):
    def setUp(self):
        self.dll = ROOT / 'switch/wine/drive_c/dsoal' / DLL_NAME
        self.packed = ROOT / 'compressed/switch/wine/drive_c/dsoal' / f'{DLL_NAME}.z'
        self.manifest = json.loads((ROOT / 'switch/wine/horizon-dlls/manifest.json').read_text())
        self.entry = next(f for f in self.manifest['files'] if f['path'] == 'drive_c/dsoal')

    def test_it_opens_the_openal_soft_the_card_has(self):
        validate_image(self.dll)
        path = OPENAL_PATH.replace('C:\\', 'drive_c/').replace('\\', '/')
        openal = (ROOT / 'switch/wine' / path).read_bytes()
        openal_payload.validate_image(ROOT / 'switch/wine' / path, 'i386')
        # What DSOAL refuses to start, or to offer EAX, without.
        for name in (b'ALC_EXT_direct_context', b'AL_EXT_STATIC_BUFFER', b'EAX5.0', b'EAXSetDirect', b'EAXGetDirect'):
            self.assertIn(name, openal)

    def test_wines_own_dsound_is_refused(self):
        with self.assertRaises(ValueError):
            validate_image(ROOT / 'switch/wine/drive_c/windows/syswow64/dsound.dll')

    def test_manifest_and_compressed_copy_match_the_dll(self):
        data, packed, entry = self.dll.read_bytes(), self.packed.read_bytes(), self.entry
        pin = hashlib.sha256(IDENTITY.encode())
        for name in INPUTS:
            pin.update(Path(name).name.encode() + b'\0' + (ROOT / name).read_bytes())
        self.assertEqual((entry['name'], entry['arch'], entry['category']), (DLL_NAME, 'i386', 'audio'))
        self.assertEqual((entry['source']['repo'], entry['source']['commit'], entry['source']['pin']),
                         ('kcat/dsoal', REVISION, pin.hexdigest()[:16]))
        self.assertEqual((entry['size'], entry['sha256']), (len(data), hashlib.sha256(data).hexdigest()))
        self.assertEqual(zlib.decompress(packed), data)
        self.assertEqual((entry['compressed']['size'], entry['compressed']['sha256']),
                         (len(packed), hashlib.sha256(packed).hexdigest()))
        # Its classes stay Wine's in classes.reg: a program not set to DSOAL has no such file.
        self.assertEqual(entry['classes'], [])
        for title in self.manifest['licenses']['dsoal-i386']:
            self.assertTrue((ROOT / 'LICENSES' / f'{title}.txt').is_file())

    def test_build_dlls_builds_it_from_the_same_recipe(self):
        recipe = (ROOT / 'tools/build-dlls.py').read_text()
        self.assertIn(f'DSOAL_INPUTS = {list(INPUTS)!r}', recipe)
        self.assertIn(IDENTITY.replace(VERSION, '{DSOAL_VERSION}'), recipe)


if __name__ == '__main__':
    unittest.main()
