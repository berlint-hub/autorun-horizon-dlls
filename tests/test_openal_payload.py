import hashlib
import json
from pathlib import Path
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

from openal_payload import DLL_NAME, REVISION, VERSION, validate_image  # noqa: E402


class OpenALPayloadTests(unittest.TestCase):
    def setUp(self):
        self.dll = ROOT / 'switch/wine/drive_c/openal-soft' / DLL_NAME
        self.packed = ROOT / 'compressed/switch/wine/drive_c/openal-soft' / f'{DLL_NAME}.z'
        self.manifest = json.loads((ROOT / 'switch/wine/horizon-dlls/manifest.json').read_text())
        self.entry = next(
            item for item in self.manifest['files']
            if item['path'] == 'drive_c/openal-soft' and item['name'] == DLL_NAME
        )

    def test_i386_dll_and_openal_exports(self):
        validate_image(self.dll)
        self.assertFalse((self.dll.parent / 'alsoft.ini').exists())

    def test_manifest_and_compressed_copy_match_the_dll(self):
        data = self.dll.read_bytes()
        pin = hashlib.sha256(f'OpenAL Soft {VERSION} i386 WinMM'.encode())
        for name in ('tools/build-openal.py', 'tools/openal_payload.py', 'LICENSES/VKD3D-Proton-LGPL-2.1.txt'):
            path = ROOT / name
            pin.update(path.name.encode() + bytes([0]) + path.read_bytes())
        self.assertEqual(self.entry['arch'], 'i386')
        self.assertEqual(self.entry['source']['repo'], 'kcat/openal-soft')
        self.assertEqual(self.entry['source']['commit'], REVISION)
        self.assertEqual(self.entry['source']['version'], VERSION)
        self.assertEqual(self.entry['source']['pin'], pin.hexdigest()[:16])
        self.assertEqual(self.entry['license'], 'LGPL-2.0-or-later')
        self.assertEqual(self.entry['size'], len(data))
        self.assertEqual(self.entry['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(zlib.decompress(self.packed.read_bytes()), data)
        compressed = self.entry['compressed']
        packed_data = self.packed.read_bytes()
        self.assertEqual(compressed['size'], len(packed_data))
        self.assertEqual(compressed['sha256'], hashlib.sha256(packed_data).hexdigest())

    def test_requested_license_text_is_present_and_no_ini_is_shipped(self):
        license_text = (ROOT / 'LICENSES/OpenAL-LGPL-2.1.txt').read_text()
        self.assertIn('GNU LESSER GENERAL PUBLIC LICENSE', license_text)
        self.assertIn('Version 2.1, February 1999', license_text)
        self.assertNotIn('alsoft.ini', [p.name.lower() for p in self.dll.parent.iterdir()])
        self.assertIn('openal-soft-i386', self.manifest['licenses'])
        self.assertIn('OpenAL-LGPL-2.1', self.manifest['licenses']['openal-soft-i386'])


class OpenAL64PayloadTests(unittest.TestCase):
    """The x86_64 build, in drive_c/openal-soft64 where the runtime looks for
    a 64-bit program's OpenAL (RUNTIME_OPENAL_DIR64)."""

    IDENTITY = f'OpenAL Soft {VERSION} amd64 WinMM, static C++ runtime, llvm-mingw 20260505'
    INPUTS = ('tools/build-openal.py', 'tools/build-openal64.py', 'tools/openal_payload.py',
              'tools/openal_payload64.py', 'LICENSES/VKD3D-Proton-LGPL-2.1.txt')

    def setUp(self):
        self.dll = ROOT / 'switch/wine/drive_c/openal-soft64' / DLL_NAME
        self.packed = ROOT / 'compressed/switch/wine/drive_c/openal-soft64' / f'{DLL_NAME}.z'
        self.manifest = json.loads((ROOT / 'switch/wine/horizon-dlls/manifest.json').read_text())
        self.entry = next(
            item for item in self.manifest['files']
            if item['path'] == 'drive_c/openal-soft64' and item['name'] == DLL_NAME
        )

    def test_amd64_dll_with_openal_exports_and_nothing_a_card_lacks(self):
        import openal_payload64
        data = openal_payload64.validate_image(self.dll)
        imports = openal_payload64.imported_modules(data)
        self.assertFalse({'libc++.dll', 'libunwind.dll', 'libwinpthread-1.dll'} & imports)
        self.assertIn('winmm.dll', imports)
        # The 32-bit build is not one: another machine, and PE32.
        with self.assertRaises(ValueError):
            openal_payload64.validate_image(ROOT / 'switch/wine/drive_c/openal-soft' / DLL_NAME)
        # The headphone rendering's data set is built in.
        self.assertIn(b'Built-In HRTF', data)

    def test_manifest_and_compressed_copy_match_the_dll(self):
        import openal_payload64
        data = self.dll.read_bytes()
        pin = hashlib.sha256(self.IDENTITY.encode())
        for name in self.INPUTS:
            path = ROOT / name
            pin.update(path.name.encode() + bytes([0]) + path.read_bytes())
        self.assertEqual(openal_payload64.REVISION, REVISION)
        self.assertEqual(self.entry['arch'], 'x86_64')
        self.assertEqual(self.entry['category'], 'audio')
        self.assertEqual(self.entry['source']['repo'], 'kcat/openal-soft')
        self.assertEqual(self.entry['source']['commit'], REVISION)
        self.assertEqual(self.entry['source']['version'], VERSION)
        self.assertEqual(self.entry['source']['extra'], 'openal-soft-amd64')
        self.assertEqual(self.entry['source']['pin'], pin.hexdigest()[:16])
        self.assertEqual(self.entry['license'], 'LGPL-2.0-or-later')
        self.assertEqual(self.entry['requires'], {'flavor': 'arm64x', 'features': []})
        self.assertEqual(self.entry['size'], len(data))
        self.assertEqual(self.entry['sha256'], hashlib.sha256(data).hexdigest())
        self.assertTrue(self.entry['url'].endswith('/switch/wine/drive_c/openal-soft64/OpenAL32.dll'))
        self.assertEqual(zlib.decompress(self.packed.read_bytes()), data)
        compressed = self.entry['compressed']
        packed_data = self.packed.read_bytes()
        self.assertEqual(compressed['size'], len(packed_data))
        self.assertEqual(compressed['sha256'], hashlib.sha256(packed_data).hexdigest())
        self.assertTrue(compressed['url'].endswith('/compressed/switch/wine/drive_c/openal-soft64/OpenAL32.dll.z'))

    def test_license_and_no_ini_is_shipped(self):
        self.assertNotIn('alsoft.ini', [p.name.lower() for p in self.dll.parent.iterdir()])
        self.assertEqual(self.manifest['licenses']['openal-soft-amd64'], ['OpenAL-LGPL-2.1'])

    def test_build_dlls_builds_it_from_the_same_inputs(self):
        recipe = (ROOT / 'tools/build-dlls.py').read_text()
        self.assertIn("key='openal-soft-amd64'", recipe)
        self.assertIn(f"identity=f'OpenAL Soft {{OPENAL_VERSION}} amd64 WinMM, static C++ runtime, llvm-mingw 20260505'",
                      recipe)
        start = recipe.index("key='openal-soft-amd64'")
        record = recipe[start:recipe.index('dict(key=', start)]
        for name in self.INPUTS:
            self.assertIn(f"'{name}'", record)
        self.assertIn("path='drive_c/openal-soft64', arch='x86_64'", recipe)


if __name__ == '__main__':
    unittest.main()
