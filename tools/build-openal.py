#!/usr/bin/env python3
"""Build OpenAL Soft 1.25.2's Windows DLL, 32-bit (--arch i386) or 64-bit
(--arch x86_64), for the Switch Wine runtime.

Both builds are the same source (REVISION) and options: WinMM only, as the
runtime has it, Release, the default HRTF data set built in. Beyond OpenAL
Soft's own options, each of these is needed:

- The toolchain is pinned to the one the rest of this repository is built
  with, llvm-mingw 20260505 (clang 22.1.5), and checked, and the linker writes
  no time stamp (--no-insert-timestamp), so that a DLL can be built again
  byte for byte.
- HAVE_WFUNCTION_EFFECTS=OFF: OpenAL Soft turns on clang's function-effects
  diagnostics, as errors, on any clang that has them (20 and later). At this
  revision its mixers' 'nonblocking' functions call the _uz literal operator,
  whose narrowing check can throw where size_t is 32 bits, so no such clang
  builds the i386 DLL as it is. The check's result is set beforehand, so
  CMake does not run it and the diagnostics stay off: they check annotations
  and change no code. (-Wno-error=function-effects in CMAKE_CXX_FLAGS is not
  enough: OpenAL Soft's own -Werror=function-effects comes after it.)
- The C++ runtime (libc++, libunwind) is linked in (ALSOFT_STATIC_LIBGCC,
  ALSOFT_STATIC_STDCXX): llvm-mingw links it as libc++.dll otherwise, which
  no card has. openal_payload.validate_image refuses such an import.
- The result is stripped of debug information, as build-dlls.py strips Wine's
  modules.
- Two changes to the source, made in a copy. One is in CHANGES: a device
  called "Generic Software" or "Generic Hardware", with or without what
  follows it, is the default one. Creative's OpenAL lists its devices so, and
  a game that has kept such a name in its settings would find no device once
  this DLL takes the place of the game's own.
- The other one is openal-soft-mixers.patch, beside this file: the mixer is
  the busiest thread of some games after their own one, and as a translated
  program it took up to 60 % of a core of the Switch. What the patch makes
  different, with the cycles a Cortex-A57 needs for what the translator
  (FEX) makes of each loop:
  - The headphone rendering applies a response to four input samples at once
    and not to one: 44 cycles become 20 for the same work, or 10 with fused
    multiply-add, which is used where the processor has it (FMA, "fma" in
    disable-cpu-exts). Without it the result is the same bit for bit.
  - Two filters in a row (every voice's and the reverb's) work on different
    samples in the same vectors: 67 cycles a sample become 16. The result
    differs by its rounding, about 100 dB below the sound.
  - The reverb doesn't fade or interpolate where nothing changes (between
    the same two taps, without modulation), and effects' buffers are cleared
    a line at a time and not a sample at a time. Both bit for bit the same.
  - A thread that waits for the mixer to be done with a piece (which starting
    or stopping a sound does) looks for 2 ms and then gives up its turn on the
    core. It only looked, and a mixer interrupted on that same core could not
    go on until the turn was over: 10 ms on the Switch, and up to 137 in Doom 3
    with the profiler on, which cut the mixer's own turns short."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from openal_payload import DLL_NAME, REVISION, validate_image

REPOSITORY = 'https://github.com/kcat/openal-soft.git'
TOOLCHAIN = 'llvm-mingw 20260505'
CLANG_VERSION = 'clang version 22.1.5 '
# File, what is there once, what comes in its place.
CHANGES = [
    ('alc/alc.cpp',
     '            || al::case_compare(devname, "MMSYSTEM"sv) == 0\n',
     '            || al::case_compare(devname, "MMSYSTEM"sv) == 0\n'
     '            /* Creative\'s devices, as "Generic Software on Speakers". */\n'
     '            || al::case_compare(devname.substr(0, 16), "Generic Software"sv) == 0\n'
     '            || al::case_compare(devname.substr(0, 16), "Generic Hardware"sv) == 0\n'),
]
PATCH = Path(__file__).with_name('openal-soft-mixers.patch')
# Per architecture: the toolchain's triple, CMake's processor, the build folder.
TARGETS = {
    'i386': ('i686-w64-mingw32', 'x86', 'openal-soft-i386'),
    'x86_64': ('x86_64-w64-mingw32', 'x86_64', 'openal-soft-amd64'),
}


def run(*args, env=None):
    subprocess.run([str(a) for a in args], check=True, env=env)


def source_tree(source):
    if not (source / '.git').is_dir():
        if source.exists():
            raise ValueError(f'Refusing to overwrite non-Git source directory: {source}')
        source.parent.mkdir(parents=True, exist_ok=True)
        run('git', 'init', '-q', source)
        run('git', '-C', source, 'remote', 'add', 'origin', REPOSITORY)
        run('git', '-C', source, 'fetch', '--depth=1', 'origin', REVISION)
        run('git', '-C', source, 'checkout', '-q', '--detach', 'FETCH_HEAD')
    actual = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    if actual != REVISION:
        raise ValueError(f'OpenAL Soft must be at {REVISION}; found {actual}')
    dirty = subprocess.check_output(
        ['git', '-C', str(source), 'status', '--porcelain', '--untracked-files=all'], text=True).strip()
    if dirty:
        raise ValueError(f'OpenAL Soft source is modified; refusing to build:\n{dirty}')


def changed_copy(source, copy):
    """source with CHANGES and PATCH, in copy: the checkout itself stays as it
    is."""
    if copy.exists():
        shutil.rmtree(copy)
    shutil.copytree(source, copy, symlinks=True)
    for name, old, new in CHANGES:
        text = (copy / name).read_text()
        if text.count(old) != 1:
            raise ValueError(f'{name}: expected once, found {text.count(old)} times:\n{old}')
        (copy / name).write_text(text.replace(old, new))
    run('git', '-C', copy, 'apply', PATCH)
    return copy


def main():
    from autorun import horizon_wine, repo, toolchain

    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--arch', choices=sorted(TARGETS), default='i386')
    parser.add_argument('--source', type=Path, default=horizon_wine / 'vendor/openal-soft')
    parser.add_argument('--build', type=Path, help='default: build/openal-soft-i386 or build/openal-soft-amd64')
    parser.add_argument('--output', type=Path, help='default: payload in the build folder')
    parser.add_argument('--jobs', type=int, default=int(os.environ.get('WINE_NX_JOBS', '8')))
    args = parser.parse_args()
    triple, processor, folder = TARGETS[args.arch]
    build = (args.build or repo / 'build' / folder).resolve()
    output = (args.output or build / 'payload').resolve()
    source = args.source.resolve()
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
        name = f'{triple}-{tool}'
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

    source_tree(source)
    build.mkdir(parents=True, exist_ok=True)
    source = changed_copy(source, build / 'source')
    setup = [
        'cmake', '-S', source, '-B', build, '-G', 'Ninja',
        '-DCMAKE_SYSTEM_NAME=Windows', f'-DCMAKE_SYSTEM_PROCESSOR={processor}',
        f'-DCMAKE_C_COMPILER={binaries["c"]}',
        f'-DCMAKE_CXX_COMPILER={binaries["cpp"]}',
        f'-DCMAKE_RC_COMPILER={binaries["rc"]}',
        f'-DCMAKE_AR={binaries["ar"]}', f'-DCMAKE_RANLIB={binaries["ranlib"]}',
        '-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_CXX_SCAN_FOR_MODULES=OFF',
        '-DHAVE_WFUNCTION_EFFECTS=OFF',
        '-DCMAKE_SHARED_LINKER_FLAGS=-Wl,--no-insert-timestamp',
        '-DALSOFT_ENABLE_MODULES=OFF', '-DALSOFT_UTILS=OFF', '-DALSOFT_EXAMPLES=OFF',
        '-DALSOFT_TESTS=OFF', '-DALSOFT_BACKEND_WASAPI=OFF',
        '-DALSOFT_BACKEND_DSOUND=OFF', '-DALSOFT_BACKEND_WINMM=ON',
        '-DALSOFT_BACKEND_WAVE=OFF',
        '-DALSOFT_STATIC_LIBGCC=ON', '-DALSOFT_STATIC_STDCXX=ON',
        f'-DCMAKE_INSTALL_PREFIX={build / "install"}',
    ]
    run(*setup, env=env)
    run('cmake', '--build', build, '--target', 'OpenAL', '--parallel', args.jobs, env=env)

    output.mkdir(parents=True, exist_ok=True)
    run(strip, '--strip-debug', '-o', output / DLL_NAME, build / DLL_NAME, env=env)
    validate_image(output / DLL_NAME, args.arch)
    print(output / DLL_NAME)


if __name__ == '__main__':
    main()
