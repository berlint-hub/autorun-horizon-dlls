#!/usr/bin/env python3
"""Build DSOAL's 32-bit dsound.dll for the Switch Wine runtime.

DSOAL (REVISION) draws DirectSound's 3D buffers and EAX through OpenAL Soft.
Only 32-bit: the games with EAX are. The toolchain is the pinned one of
build-openal.py, and nothing is built with a time stamp. Four things differ
from DSOAL's own build:

- it opens the card's OpenAL Soft by its path (dsoal_payload.OPENAL_PATH), not
  a second copy of it named dsoal-aldrv.dll. The build works on a copy of the
  source, so the checkout stays as it was fetched.
- it falls back to OpenAL's default device. DSOAL asks for the output by its
  endpoint's GUID, which OpenAL Soft's WASAPI backend knows and the WinMM one,
  the only one ours has, does not: without this it opens nothing. A card has
  one output.
- <cstdlib> is included ahead of every file: its copy of fmt uses malloc
  without it, which this libc++ does not bring in by itself.
- its link line for GNU ld's --push-state goes: lld has none, and -static
  links the C++ runtime in as well."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from dsoal_payload import DLL_NAME, OPENAL_PATH, REVISION, validate_image

REPOSITORY = 'https://github.com/kcat/dsoal.git'
CLANG_VERSION = 'clang version 22.1.5 '
TRIPLE = 'i686-w64-mingw32'


def run(*args, env=None):
    subprocess.run([str(a) for a in args], check=True, env=env)


def git(source, *args):
    return subprocess.check_output(['git', '-C', str(source), *args], text=True).strip()


def main():
    from autorun import horizon_wine, repo, toolchain

    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--source', type=Path, default=horizon_wine / 'vendor/dsoal')
    parser.add_argument('--build', type=Path, default=repo / 'build/dsoal-i386')
    parser.add_argument('--jobs', type=int, default=int(os.environ.get('WINE_NX_JOBS', '8')))
    args = parser.parse_args()
    source, build = args.source.resolve(), args.build.resolve()

    env = os.environ.copy()
    bin_dir = Path(env['WINE_NX_LLVM_MINGW']) / 'bin' if env.get('WINE_NX_LLVM_MINGW') else toolchain
    for name in ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS'):
        env.pop(name, None)
    tool = {name: bin_dir / f'{TRIPLE}-{name}' for name in ('clang++', 'windres', 'ar', 'ranlib')}
    version = subprocess.check_output([str(tool['clang++']), '--version'], text=True).splitlines()[0]
    if not version.startswith(CLANG_VERSION):
        parser.error(f'{CLANG_VERSION.strip()} is what this is built with; found {version}')

    if not (source / '.git').exists():
        source.mkdir(parents=True)
        run('git', 'init', '-q', source)
        run('git', '-C', source, 'fetch', '--depth=1', REPOSITORY, REVISION)
        run('git', '-C', source, 'checkout', '-q', '--detach', 'FETCH_HEAD')
    if git(source, 'rev-parse', 'HEAD') != REVISION:
        raise SystemExit(f'DSOAL must be at {REVISION}')
    if git(source, 'status', '--porcelain'):
        raise SystemExit('DSOAL source is modified; refusing to build')

    shutil.rmtree(build, ignore_errors=True)
    tree = build / 'source'
    shutil.copytree(source, tree, ignore=shutil.ignore_patterns('.git'))
    for path, old, new in (
            ('src/enumerate.h', 'L"dsoal-aldrv.dll"', 'L"' + OPENAL_PATH.replace('\\', '\\\\') + '"'),
            ('src/dsoundoal.cpp', 'ALCdevicePtr aldev{alcOpenDevice(drv_name.c_str())};',
             'ALCdevicePtr aldev{alcOpenDevice(drv_name.c_str())};\n'
             '    if(!aldev) aldev.reset(alcOpenDevice(nullptr));'),
            ('CMakeLists.txt', '"-Wl,--push-state,-Bstatic,-lstdc++,-lwinpthread,--pop-state"', '')):
        text = (tree / path).read_text()
        if text.count(old) != 1:
            raise SystemExit(f'{path} no longer has {old}')
        (tree / path).write_text(text.replace(old, new))

    run('cmake', '-S', tree, '-B', build / 'out', '-G', 'Ninja',
        '-DCMAKE_SYSTEM_NAME=Windows', '-DCMAKE_SYSTEM_PROCESSOR=x86',
        f'-DCMAKE_CXX_COMPILER={tool["clang++"]}', f'-DCMAKE_RC_COMPILER={tool["windres"]}',
        f'-DCMAKE_AR={tool["ar"]}', f'-DCMAKE_RANLIB={tool["ranlib"]}',
        '-DCMAKE_BUILD_TYPE=Release', '-DDSOAL_UPDATE_BUILD_VERSION=OFF',
        f'-DCMAKE_CXX_FLAGS=-include cstdlib -ffile-prefix-map={tree}=dsoal',
        '-DCMAKE_SHARED_LINKER_FLAGS=-static -Wl,--no-insert-timestamp', env=env)
    run('cmake', '--build', build / 'out', '--target', 'dsound', '--parallel', args.jobs, env=env)
    output = build / 'payload'
    output.mkdir()
    run(bin_dir / 'llvm-strip', '--strip-debug', '-o', output / DLL_NAME, build / 'out' / DLL_NAME)
    validate_image(output / DLL_NAME)
    print(output / DLL_NAME)


if __name__ == '__main__':
    main()
