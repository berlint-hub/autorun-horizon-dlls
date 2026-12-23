import hashlib
import json
from pathlib import Path
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import openal_payload  # noqa: E402
from openal_payload import DLL_NAME, REVISION, VERSION, validate_image  # noqa: E402

# What both builds are made from (OPENAL_INPUTS in tools/build-dlls.py).
INPUTS = ('tools/build-openal.py', 'tools/openal-soft-mixers.patch', 'tools/openal_payload.py',
          'LICENSES/VKD3D-Proton-LGPL-2.1.txt')


class OpenALPayload:
    """One of OpenAL Soft's builds: the same source and recipe
    (tools/build-openal.py --arch), in the folder the runtime picks by a
    program's machine."""
    ARCH = FOLDER = KEY = IDENTITY = None
    OTHER = None

    def setUp(self):
        self.dll = ROOT / 'switch/wine/drive_c' / self.FOLDER / DLL_NAME
        self.packed = ROOT / 'compressed/switch/wine/drive_c' / self.FOLDER / f'{DLL_NAME}.z'
        self.manifest = json.loads((ROOT / 'switch/wine/horizon-dlls/manifest.json').read_text())
        self.entry = next(
            item for item in self.manifest['files']
            if item['path'] == f'drive_c/{self.FOLDER}' and item['name'] == DLL_NAME
        )

    def test_dll_with_openal_exports_and_nothing_a_card_lacks(self):
        data = validate_image(self.dll, self.ARCH)
        imports = openal_payload.imported_modules(data)
        self.assertFalse({'libc++.dll', 'libunwind.dll', 'libwinpthread-1.dll'} & imports)
        self.assertIn('winmm.dll', imports)
        # The headphone rendering's data set is built in.
        self.assertIn(b'Built-In HRTF', data)
        # The other build is not one: another machine.
        with self.assertRaises(ValueError):
            validate_image(ROOT / 'switch/wine/drive_c' / self.OTHER / DLL_NAME, self.ARCH)

    def test_manifest_and_compressed_copy_match_the_dll(self):
        data = self.dll.read_bytes()
        pin = hashlib.sha256(self.IDENTITY.encode())
        for name in INPUTS:
            path = ROOT / name
            pin.update(path.name.encode() + bytes([0]) + path.read_bytes())
        self.assertEqual(self.entry['arch'], self.ARCH)
        self.assertEqual(self.entry['category'], 'audio')
        self.assertEqual(self.entry['source']['repo'], 'kcat/openal-soft')
        self.assertEqual(self.entry['source']['commit'], REVISION)
        self.assertEqual(self.entry['source']['version'], VERSION)
        self.assertEqual(self.entry['source']['extra'], self.KEY)
        self.assertEqual(self.entry['source']['pin'], pin.hexdigest()[:16])
        self.assertEqual(self.entry['license'], 'LGPL-2.0-or-later')
        self.assertEqual(self.entry['requires'], {'flavor': 'arm64x', 'features': []})
        self.assertEqual(self.entry['size'], len(data))
        self.assertEqual(self.entry['sha256'], hashlib.sha256(data).hexdigest())
        self.assertTrue(self.entry['url'].endswith(f'/switch/wine/drive_c/{self.FOLDER}/{DLL_NAME}'))
        self.assertEqual(zlib.decompress(self.packed.read_bytes()), data)
        compressed = self.entry['compressed']
        packed_data = self.packed.read_bytes()
        self.assertEqual(compressed['size'], len(packed_data))
        self.assertEqual(compressed['sha256'], hashlib.sha256(packed_data).hexdigest())
        self.assertTrue(compressed['url'].endswith(f'/compressed/switch/wine/drive_c/{self.FOLDER}/{DLL_NAME}.z'))

    def test_license_and_no_ini_is_shipped(self):
        license_text = (ROOT / 'LICENSES/OpenAL-LGPL-2.1.txt').read_text()
        self.assertIn('GNU LESSER GENERAL PUBLIC LICENSE', license_text)
        self.assertIn('Version 2.1, February 1999', license_text)
        self.assertNotIn('alsoft.ini', [p.name.lower() for p in self.dll.parent.iterdir()])
        self.assertEqual(self.manifest['licenses'][self.KEY], ['OpenAL-LGPL-2.1'])

    def test_build_dlls_builds_it_from_the_shared_recipe(self):
        recipe = (ROOT / 'tools/build-dlls.py').read_text()
        self.assertIn(f"OPENAL_INPUTS = {list(INPUTS)!r}", recipe)
        start = recipe.index(f"key='{self.KEY}'")
        record = recipe[start:recipe.index('dict(key=', start)]
        self.assertIn('repo_inputs=OPENAL_INPUTS', record)
        self.assertIn(self.IDENTITY.replace(VERSION, '{OPENAL_VERSION}'), record)
        self.assertIn(f"'build-openal.py', '--arch', '{self.ARCH}'", recipe)
        self.assertIn(f"path='drive_c/{self.FOLDER}', arch='{self.ARCH}'", recipe)


class OpenAL32PayloadTests(OpenALPayload, unittest.TestCase):
    ARCH, FOLDER, KEY, OTHER = 'i386', 'openal-soft', 'openal-soft-i386', 'openal-soft64'
    IDENTITY = f'OpenAL Soft {VERSION} i386 WinMM, static C++ runtime, llvm-mingw 20260505'


class OpenAL64PayloadTests(OpenALPayload, unittest.TestCase):
    ARCH, FOLDER, KEY, OTHER = 'x86_64', 'openal-soft64', 'openal-soft-amd64', 'openal-soft'
    IDENTITY = f'OpenAL Soft {VERSION} amd64 WinMM, static C++ runtime, llvm-mingw 20260505'


class ValidatorTests(unittest.TestCase):
    def test_a_dll_that_imports_the_cpp_runtime_is_refused(self):
        # The 32-bit DLL with one of its imports renamed to libc++.dll, as
        # llvm-mingw links it without the static runtime.
        data = bytearray((ROOT / 'switch/wine/drive_c/openal-soft' / DLL_NAME).read_bytes())
        at = data.find(b'SHELL32.dll\0')
        if at < 0:
            at = data.lower().find(b'shell32.dll\0')
        self.assertGreater(at, 0)
        data[at:at + 11] = b'libc++.dll\0'
        path = ROOT / 'build' / 'test-openal-libcxx.dll'
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(bytes(data))
        try:
            with self.assertRaisesRegex(ValueError, 'libc\\+\\+.dll'):
                validate_image(path, 'i386')
        finally:
            path.unlink()


if __name__ == '__main__':
    unittest.main()
