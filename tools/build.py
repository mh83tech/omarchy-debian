#!/usr/bin/env python3
"""Orchard CLI build entry (orchard.toml [release]): cache base, Mesa SGX543, artwork, then assemble & audit."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
import snapshot  # noqa: E402

INPUTS = {
    'base-armv7': ['build_base.py', 'base/Containerfile', 'base/install-base'],
    'base': ['build_base.py', 'base/Containerfile', 'base/install-base'],
    'mesa-sgx-armv7': [
        'mesa/build_mesa.py', 'mesa/Containerfile', 'mesa/armhf-cross.ini',
        'mesa/build-inside.sh', 'mesa/gpu-probe.c',
    ],
    'artwork': ['boot/build-artwork.py', 'boot/generate-logo.py', 'boot/splash.py', 'boot/artwork'],
}
ARCHITECTURES = ('armv7', 'aarch64')


def python(*argv):
    print('+', sys.executable, ' '.join(map(str, argv)), flush=True)
    subprocess.run([sys.executable, *map(str, argv)], cwd=PROJECT, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--version', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--platform', action='append', default=[])
    parser.add_argument('--arch', choices=sorted(set(snapshot.ARCHITECTURES.values())))
    parser.add_argument('--orchard', type=Path)
    parser.add_argument('--inputs', type=Path)
    parser.add_argument('--without-mesa-sgx', action='store_true', help='build without cross-compiled SGX543 Mesa')
    args = parser.parse_args()

    orchard = snapshot.root(args.orchard)
    if 'all' in args.platform and len(args.platform) > 1:
        parser.error('--platform all combines with no other --platform')
    known = snapshot.platforms(orchard)
    named = [p for p in args.platform if p != 'all']
    unknown = sorted(set(named) - set(known))
    if unknown:
        parser.error(f'unknown platform {", ".join(unknown)}; known: {", ".join(known)}')
    architectures = {known[p] for p in named} | ({args.arch} if args.arch else set())
    if len(architectures) > 1:
        parser.error('one release has one root architecture')
    arch = architectures.pop() if architectures else 'armv7'
    if arch not in ARCHITECTURES:
        parser.error(f'unsupported architecture: {arch}')

    if args.inputs is not None and args.inputs.is_file():
        document = json.loads(args.inputs.read_text())
        if (document.get('architecture') == 'arm') != (arch == 'armv7'):
            parser.error(f'{args.inputs} architecture mismatch for {arch}')

    base_name = 'base' if arch == 'aarch64' else f'base-{arch}'
    base = snapshot.component(
        base_name,
        INPUTS[base_name],
        lambda path, work: python('build_base.py', '--arch', arch, '--output', path),
        artifact='base.tar.gz',
    )
    artwork = snapshot.component(
        'artwork',
        INPUTS['artwork'],
        lambda path, work: python('boot/build-artwork.py', '--output', path),
        artifact='artwork',
    )
    build_args = [
        'build.py',
        '--arch', arch,
        '--base', base,
        '--base-receipt', base.with_name(base.name + '.json'),
        '--artwork', artwork,
        '--orchard', orchard,
        '--version', args.version,
        '--output', args.output,
    ]
    if arch == 'armv7' and not args.without_mesa_sgx:
        mesa = snapshot.component(
            'mesa-sgx-armv7',
            INPUTS['mesa-sgx-armv7'],
            lambda path, work: python('mesa/build_mesa.py', '--output', path),
            artifact='mesa-sgx-armhf.tar.gz',
        )
        build_args += ['--mesa', mesa, '--mesa-receipt', mesa.with_name(mesa.name + '.json')]

    python(*build_args)
    python('audit.py', args.output, '--orchard', orchard)


if __name__ == '__main__':
    main()
