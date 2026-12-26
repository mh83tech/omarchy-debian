#!/usr/bin/env python3
"""Build the Debian 13 "trixie" armhf base rootfs tarball via native mmdebstrap or container."""
import argparse
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
from snapshot import sha  # noqa: E402

RECIPE = PROJECT / 'base'
ROOT = '/debroot'
ARCHITECTURES = {
    'aarch64': ('arm64', 'Debian 13 (trixie) arm64 by mmdebstrap, merged-/usr, Omarchy desktop stack'),
    'armv7': ('armhf', 'Debian 13 (trixie) armhf by mmdebstrap, merged-/usr, Omarchy desktop stack'),
}


def install_script(arch, *, debroot=ROOT, skip_host_deps=False):
    prefix = f'DEBIAN_ARCH={ARCHITECTURES[arch][0]}\nDEBROOT={debroot}\n'
    if skip_host_deps:
        prefix += 'SKIP_HOST_DEPS=1\n'
    return prefix + (RECIPE / 'install-base').read_text()


def pinned(recipe):
    matches = re.findall(r'^FROM (\S+@sha256:[0-9a-f]{64})$', (recipe / 'Containerfile').read_text(), re.MULTILINE)
    if len(matches) != 1:
        raise ValueError('Expected one digest-pinned base image')
    return matches[0]


def export(command, path):
    with path.open('xb') as raw, gzip.GzipFile(
        fileobj=raw, filename='', mode='wb', mtime=0, compresslevel=1
    ) as compressed:
        process = subprocess.Popen(command, stdout=subprocess.PIPE)
        try:
            while chunk := process.stdout.read(1048576):
                compressed.write(chunk)
        finally:
            process.stdout.close()
            result = process.wait()
        if result:
            raise RuntimeError(f'Base export failed (exit {result})')


def detect_runtime(explicit=None):
    if explicit:
        return explicit
    for candidate in ('podman', 'docker'):
        if shutil.which(candidate):
            return candidate
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--native', action='store_true', help='run mmdebstrap natively on this Linux host (with sudo)')
    parser.add_argument('--runtime', choices=('docker', 'podman'))
    parser.add_argument('--arch', choices=sorted(ARCHITECTURES), default='armv7')
    args = parser.parse_args()
    receipt = args.output.with_suffix(args.output.suffix + '.json')
    if args.output.exists() or args.output.is_symlink() or receipt.exists() or receipt.is_symlink():
        parser.error('Choose a new base output path')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    image = pinned(RECIPE)

    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix='.omarchy-base-') as temp:
        work = Path(temp)
        path = work / 'base.tar.gz'
        if args.native or (not args.runtime and shutil.which('mmdebstrap') and shutil.which('arch-test')):
            debroot = work / 'debroot'
            sudo = [] if os.geteuid() == 0 else ['sudo', '-n']
            script = install_script(args.arch, debroot=str(debroot), skip_host_deps=True)
            try:
                subprocess.run([*sudo, '/bin/sh', '-ec', script], check=True)
                command = [*sudo, 'tar', '--numeric-owner', '--one-file-system', '-C', str(debroot), '-cf', '-', '.']
                export(command, path)
            finally:
                subprocess.run([*sudo, 'rm', '-rf', str(debroot)], check=False)
            builder = 'native-mmdebstrap'
        else:
            runtime = detect_runtime(args.runtime)
            if not runtime:
                raise SystemExit('Neither mmdebstrap nor docker/podman available')
            script = (
                'exec 3>&1 1>&2\n'
                + install_script(args.arch)
                + f'\ntar --numeric-owner --one-file-system -C {ROOT} -cf - . >&3\n'
            )
            command = [
                runtime, 'run', '--rm', '--privileged',
                image, '/bin/sh', '-ec', script,
            ]
            export(command, path)
            builder = runtime

        record = {
            'bytes': path.stat().st_size,
            'sha256': sha(path),
            'container_image': image,
            'builder': builder,
            'architecture': args.arch,
            'system': 'omarchy-debian',
            'containerfile_sha256': sha(RECIPE / 'Containerfile'),
            'install_recipe_sha256': sha(RECIPE / 'install-base'),
            'base': ARCHITECTURES[args.arch][1],
        }
        os.rename(path, args.output)
        receipt.write_text(json.dumps(record, indent=2) + '\n')
    print('Base exported:', args.output)


if __name__ == '__main__':
    main()
