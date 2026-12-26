#!/usr/bin/env python3
"""Cross-compile OrchardLinux/mesa (PowerVR SGX543 + softpipe) and gpu-probe for Debian 13 armhf."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from snapshot import sha  # noqa: E402

MESA_DIR = Path(__file__).resolve().parent
MESA_COMMIT = '73b2de939592cc5ed0b6a051616df2cec567cb20'
MESA_SHA256 = 'e005fd1da36e436ebd825e704815b0eadf7d03fc1a2f745eef6fd5287bc59c87'
WP_VERSION = '1.49'
WP_URL = f'https://gitlab.freedesktop.org/wayland/wayland-protocols/-/archive/{WP_VERSION}/wayland-protocols-{WP_VERSION}.tar.gz'
WP_SHA256 = '8d94eee148db4d8111ccc0d4331de2f82d4b28c38e30eace9f052886480f7d86'
IMAGE = 'localhost/omarchy-debian-mesa-cross:trixie'


def detect_runtime(explicit=None):
    if explicit:
        return explicit
    for candidate in ('podman', 'docker'):
        if shutil.which(candidate):
            return candidate
    raise SystemExit('Neither podman nor docker found in PATH')


def fetch_verified(cache_dir, filename, url, expected_sha256):
    dest = cache_dir / filename
    if not dest.exists() or sha(dest) != expected_sha256:
        print(f'Downloading {url} on host...', flush=True)
        part = dest.with_suffix('.part')
        subprocess.run(['curl', '-fsSL', '--retry', '3', '-o', str(part), url], check=True)
        actual = sha(part)
        if actual != expected_sha256:
            part.unlink(missing_ok=True)
            raise SystemExit(f'{filename} SHA-256 mismatch: expected {expected_sha256}, got {actual}')
        os.rename(part, dest)
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--runtime', choices=('docker', 'podman'))
    args = parser.parse_args()
    receipt = args.output.with_suffix(args.output.suffix + '.json')
    if args.output.exists() or args.output.is_symlink() or receipt.exists() or receipt.is_symlink():
        parser.error('Choose a new Mesa output path')
    runtime = detect_runtime(args.runtime)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    cache_dir = PROJECT / 'out/cache/mesa'
    cache_dir.mkdir(parents=True, exist_ok=True)
    fetch_verified(
        cache_dir,
        f'mesa-{MESA_COMMIT}.tar.gz',
        f'https://github.com/OrchardLinux/mesa/archive/{MESA_COMMIT}.tar.gz',
        MESA_SHA256,
    )
    fetch_verified(cache_dir, f'wayland-protocols-{WP_VERSION}.tar.gz', WP_URL, WP_SHA256)

    print(f'Building cross-compiler image {IMAGE} using {runtime}...', flush=True)
    subprocess.run(
        [runtime, 'build', '-f', str(MESA_DIR / 'Containerfile'), '-t', IMAGE, str(MESA_DIR)],
        check=True,
    )

    with tempfile.TemporaryDirectory(dir=args.output.parent, prefix='.mesa-armhf-') as temp:
        out_dir = Path(temp)
        out_name = 'mesa-sgx-armhf.tar.gz'
        cmd = [
            runtime, 'run', '--rm', '--network=none',
            '-e', f'MESA_COMMIT={MESA_COMMIT}',
            '-e', f'MESA_SHA256={MESA_SHA256}',
            '-e', f'WP_VERSION={WP_VERSION}',
            '-e', f'WP_SHA256={WP_SHA256}',
            '-v', f'{MESA_DIR}:/recipe:ro',
            '-v', f'{cache_dir}:/cache:ro',
            '-v', f'{out_dir}:/out',
            IMAGE,
            '/bin/sh', '-eu', '/recipe/build-inside.sh', f'/out/{out_name}',
        ]
        print('+', ' '.join(cmd), flush=True)
        subprocess.run(cmd, check=True)
        built = out_dir / out_name
        record = {
            'bytes': built.stat().st_size,
            'sha256': sha(built),
            'architecture': 'armv7',
            'debian_arch': 'armhf',
            'mesa_commit': MESA_COMMIT,
            'mesa_source_sha256': MESA_SHA256,
            'wayland_protocols_version': WP_VERSION,
            'wayland_protocols_sha256': WP_SHA256,
            'gpu_probe_sha256': sha(MESA_DIR / 'gpu-probe.c'),
            'containerfile_sha256': sha(MESA_DIR / 'Containerfile'),
            'cross_file_sha256': sha(MESA_DIR / 'armhf-cross.ini'),
            'build_script_sha256': sha(MESA_DIR / 'build-inside.sh'),
            'prefix': '/opt/orchard-mesa',
            'gallium_drivers': ['sgx', 'softpipe'],
        }
        os.rename(built, args.output)
        receipt.write_text(json.dumps(record, indent=2) + '\n')
    print('Mesa SGX543 armhf exported:', args.output)


if __name__ == '__main__':
    main()
