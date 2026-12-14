#!/usr/bin/env python3
"""Build OpenAL Soft 1.25.2's 32-bit Windows DLL for the Switch Wine runtime."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess

from openal_payload import DLL_NAME, REVISION, validate_image

REPOSITORY = 'https://github.com/kcat/openal-soft.git'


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


def main():
    from autorun import horizon_wine, repo, toolchain

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=horizon_wine / 'vendor/openal-soft')
    parser.add_argument('--build', type=Path, default=repo / 'build/openal-soft-i386')
    parser.add_argument('--output', type=Path, default=repo / 'build/openal-soft-i386/payload')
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
    binaries = {}
    for role, tool in (('c', 'clang'), ('cpp', 'clang++'), ('rc', 'windres'),
                       ('ar', 'ar'), ('ranlib', 'ranlib')):
        name = f'i686-w64-mingw32-{tool}'
        binaries[role] = shutil.which(name, path=env['PATH'])
        if not binaries[role]:
            parser.error(f'Missing {name}; set WINE_NX_LLVM_MINGW')
    for tool in ('cmake', 'ninja'):
        if not shutil.which(tool, path=env['PATH']):
            parser.error(f'Missing {tool}')

    source_tree(source)
    build.mkdir(parents=True, exist_ok=True)
    setup = [
        'cmake', '-S', source, '-B', build, '-G', 'Ninja',
        '-DCMAKE_SYSTEM_NAME=Windows', '-DCMAKE_SYSTEM_PROCESSOR=x86',
        f'-DCMAKE_C_COMPILER={binaries["c"]}',
        f'-DCMAKE_CXX_COMPILER={binaries["cpp"]}',
        f'-DCMAKE_RC_COMPILER={binaries["rc"]}',
        f'-DCMAKE_AR={binaries["ar"]}', f'-DCMAKE_RANLIB={binaries["ranlib"]}',
        '-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_CXX_SCAN_FOR_MODULES=OFF',
        '-DALSOFT_ENABLE_MODULES=OFF', '-DALSOFT_UTILS=OFF', '-DALSOFT_EXAMPLES=OFF',
        '-DALSOFT_TESTS=OFF', '-DALSOFT_BACKEND_WASAPI=OFF',
        '-DALSOFT_BACKEND_DSOUND=OFF', '-DALSOFT_BACKEND_WINMM=ON',
        '-DALSOFT_BACKEND_WAVE=OFF', f'-DCMAKE_INSTALL_PREFIX={build / "install"}',
    ]
    run(*setup, env=env)
    run('cmake', '--build', build, '--target', 'OpenAL', '--parallel', args.jobs, env=env)

    dll = build / DLL_NAME
    validate_image(dll)
    output.mkdir(parents=True, exist_ok=True)
    shutil.copy2(dll, output / DLL_NAME)
    print(output / DLL_NAME)


if __name__ == '__main__':
    main()
