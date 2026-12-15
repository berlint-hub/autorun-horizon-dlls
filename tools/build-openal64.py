#!/usr/bin/env python3
"""Build OpenAL Soft 1.25.2's 64-bit (x86_64) Windows DLL for the Switch Wine runtime.

The same source, revision and options as the 32-bit build (build-openal.py):
WinMM only, as the runtime has it, Release, the default HRTF data set built
in. Three things differ, each for a reason:

- The toolchain is pinned to the one the rest of this repository is built
  with, llvm-mingw 20260505 (clang 22.1.5), and checked, and the linker writes
  no time stamp (--no-insert-timestamp), so that the DLL can be built again
  byte for byte.
- -Wno-error=function-effects: OpenAL Soft makes clang's function-effects
  diagnostics errors on any clang that has them (20 and later), and at this
  revision its mixers' 'nonblocking' functions call a literal operator that
  can throw, so no such clang builds it as it is. The warning stays a
  warning; the code is the same.
- The C++ runtime (libc++, libunwind) is linked in (ALSOFT_STATIC_LIBGCC,
  ALSOFT_STATIC_STDCXX): llvm-mingw links it as libc++.dll otherwise, which
  no card has. openal_payload64.validate_image refuses such an import.

The result is stripped of debug information, as build-dlls.py strips Wine's
modules."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess

from openal_payload64 import DLL_NAME, validate_image

TOOLCHAIN = 'llvm-mingw 20260505'
CLANG_VERSION = 'clang version 22.1.5 '
TRIPLE = 'x86_64-w64-mingw32'


def build_openal():
    """build-openal.py, for its pinned source checkout."""
    spec = importlib.util.spec_from_file_location('build_openal', Path(__file__).with_name('build-openal.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    from autorun import horizon_wine, repo, toolchain

    i386 = build_openal()
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--source', type=Path, default=horizon_wine / 'vendor/openal-soft')
    parser.add_argument('--build', type=Path, default=repo / 'build/openal-soft-amd64')
    parser.add_argument('--output', type=Path, default=repo / 'build/openal-soft-amd64/payload')
    parser.add_argument('--jobs', type=int, default=int(os.environ.get('WINE_NX_JOBS', '8')))
    args = parser.parse_args()
    source, build, output = args.source.resolve(), args.build.resolve(), args.output.resolve()
    if args.jobs < 1:
        parser.error('--jobs must be positive')
    if source == build or source in build.parents or build in source.parents:
        parser.error('Source and build directories must be separate')

    env = os.environ.copy()
    compiler_bin = Path(env['WINE_NX_LLVM_MINGW']) / 'bin' if env.get('WINE_NX_LLVM_MINGW') else toolchain
    env['PATH'] = str(compiler_bin) + os.pathsep + env['PATH']
    # Flags from the environment would change the build without the pin knowing.
    for name in ('CFLAGS', 'CXXFLAGS', 'CPPFLAGS', 'LDFLAGS'):
        env.pop(name, None)
    binaries = {}
    for role, tool in (('c', 'clang'), ('cpp', 'clang++'), ('rc', 'windres'),
                       ('ar', 'ar'), ('ranlib', 'ranlib')):
        name = f'{TRIPLE}-{tool}'
        binaries[role] = shutil.which(name, path=env['PATH'])
        if not binaries[role]:
            parser.error(f'Missing {name}; set WINE_NX_LLVM_MINGW')
    strip = shutil.which('llvm-strip', path=str(compiler_bin))
    if not strip:
        parser.error(f'Missing llvm-strip in {compiler_bin}')
    version = subprocess.check_output([binaries['c'], '--version'], text=True).splitlines()[0]
    if not version.startswith(CLANG_VERSION):
        parser.error(f'{TOOLCHAIN} ({CLANG_VERSION.strip()}) is what this is built with; found {version}')
    for tool in ('cmake', 'ninja'):
        if not shutil.which(tool, path=env['PATH']):
            parser.error(f'Missing {tool}')

    i386.source_tree(source)
    build.mkdir(parents=True, exist_ok=True)
    setup = [
        'cmake', '-S', source, '-B', build, '-G', 'Ninja',
        '-DCMAKE_SYSTEM_NAME=Windows', '-DCMAKE_SYSTEM_PROCESSOR=x86_64',
        f'-DCMAKE_C_COMPILER={binaries["c"]}',
        f'-DCMAKE_CXX_COMPILER={binaries["cpp"]}',
        f'-DCMAKE_RC_COMPILER={binaries["rc"]}',
        f'-DCMAKE_AR={binaries["ar"]}', f'-DCMAKE_RANLIB={binaries["ranlib"]}',
        '-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_CXX_SCAN_FOR_MODULES=OFF',
        '-DCMAKE_CXX_FLAGS=-Wno-error=function-effects',
        '-DCMAKE_SHARED_LINKER_FLAGS=-Wl,--no-insert-timestamp',
        '-DALSOFT_ENABLE_MODULES=OFF', '-DALSOFT_UTILS=OFF', '-DALSOFT_EXAMPLES=OFF',
        '-DALSOFT_TESTS=OFF', '-DALSOFT_BACKEND_WASAPI=OFF',
        '-DALSOFT_BACKEND_DSOUND=OFF', '-DALSOFT_BACKEND_WINMM=ON',
        '-DALSOFT_BACKEND_WAVE=OFF',
        '-DALSOFT_STATIC_LIBGCC=ON', '-DALSOFT_STATIC_STDCXX=ON',
        f'-DCMAKE_INSTALL_PREFIX={build / "install"}',
    ]
    i386.run(*setup, env=env)
    i386.run('cmake', '--build', build, '--target', 'OpenAL', '--parallel', args.jobs, env=env)

    output.mkdir(parents=True, exist_ok=True)
    i386.run(strip, '--strip-debug', '-o', output / DLL_NAME, build / DLL_NAME, env=env)
    validate_image(output / DLL_NAME)
    print(output / DLL_NAME)


if __name__ == '__main__':
    main()
