#!/usr/bin/env python3
"""Assemble an Orchard-compatible Omarchy Debian release (rootfs.tar.gz, block image, manifests)."""
import argparse
import gzip
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import tempfile

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
from snapshot import command as orchard_command, revision as orchard_revision, root as orchard_root, sha  # noqa: E402

OVERLAY = PROJECT / 'overlay'
DISTRO = 'omarchy-debian'
DISPLAY_NAME = 'Omarchy Debian'
ARCHITECTURES = {'aarch64': 'arm64', 'armv7': 'armhf'}
KEYRING = PROJECT / 'keys/orchardlinux-packages.gpg'
KEYRING_PATH = 'usr/share/keyrings/orchardlinux-packages.gpg'
REPOSITORY = 'https://github.com/OrchardLinux/packages/releases/download/debian-{arch}/'
UNITS = ('orchard-platform.service', 'orchard-splash.service', 'orchard-ready.service')
SPLASH_PATH = 'usr/share/orchard/splash'
DEFAULT_THEME = 'tokyo-night'
EXEC_PREFIXES = ('usr/libexec/', 'usr/local/bin/', 'usr/lib/systemd/system-generators/')
EXEC_FILES = {'home/tablet/.config/labwc/autostart'}


def sources(arch):
    return (
        'Types: deb\n'
        + 'URIs: ' + REPOSITORY.format(arch=ARCHITECTURES[arch]) + '\n'
        + 'Suites: ./\n'
        + 'Signed-By: /' + KEYRING_PATH + '\n'
    )


def render_default_theme():
    """Pre-render DEFAULT_THEME into overlay home/tablet paths using omarchy-theme-set."""
    theme_script = OVERLAY / 'usr/local/bin/omarchy-theme-set'
    data_dir = OVERLAY / 'usr/share/omarchy-debian'
    rendered = {}
    with tempfile.TemporaryDirectory(prefix='omarchy-theme-') as temp:
        tmp_home = Path(temp)
        subprocess.run(
            [sys.executable, str(theme_script), DEFAULT_THEME, '--home', str(tmp_home),
             '--data-dir', str(data_dir), '--no-reload'],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        for path in sorted(tmp_home.rglob('*')):
            if path.is_file():
                rel = 'home/tablet/' + path.relative_to(tmp_home).as_posix()
                rendered[rel] = (path.read_bytes(), 0o644)
    return rendered


def overlay_entries(arch, version, splash):
    """Return {posix_path: (bytes, mode)} for everything layered over base (+ Mesa)."""
    result = {}
    for path in sorted(OVERLAY.rglob('*')):
        if path.is_symlink():
            raise ValueError(f'Source overlay must not contain symlinks: {path}')
        if path.is_file():
            name = path.relative_to(OVERLAY).as_posix()
            mode = 0o755 if (name.startswith(EXEC_PREFIXES) or name in EXEC_FILES) else 0o644
            result[name] = (path.read_bytes(), mode)
    result.update(render_default_theme())
    result.update({
        'etc/apt/sources.list.d/orchard.sources': (sources(arch).encode(), 0o644),
        'etc/orchard/release.json': (json.dumps({'protocol': 1, 'release': version}).encode(), 0o644),
        'etc/hostname': (b'omarchy-debian\n', 0o644),
        'etc/hosts': (
            b'127.0.0.1 localhost\n127.0.1.1 omarchy-debian\n::1 localhost ip6-localhost ip6-loopback\n',
            0o644,
        ),
        'etc/resolv.conf': (b'# Managed dynamically by iwd/openresolv; no baked-in host DNS.\n', 0o644),
        KEYRING_PATH: (KEYRING.read_bytes(), 0o644),
        SPLASH_PATH: (Path(splash).read_bytes(), 0o644),
    })
    return result


def owner_for(name):
    if name == 'home/tablet' or name.startswith('home/tablet/'):
        return 1000, 1000
    return 0, 0


def root_archive(base, base_receipt, artwork, output, version, arch='armv7', mesa=None, mesa_receipt=None):
    record = json.loads(Path(base_receipt).read_text())
    if base.is_symlink() or base.stat().st_size != record['bytes'] or sha(base) != record['sha256']:
        raise ValueError('Base rootfs differs from receipt')
    if record.get('system') != DISTRO or record.get('architecture') != arch:
        raise ValueError(f'Base is {record.get("system")} {record.get("architecture")}, expected {DISTRO} {arch}')

    mesa_record = None
    if mesa is not None:
        mesa_record = json.loads(Path(mesa_receipt).read_text())
        if mesa.is_symlink() or mesa.stat().st_size != mesa_record['bytes'] or sha(mesa) != mesa_record['sha256']:
            raise ValueError('Mesa SGX archive differs from receipt')
        if mesa_record.get('architecture') != arch:
            raise ValueError(f'Mesa archive architecture {mesa_record.get("architecture")} != {arch}')

    additions = overlay_entries(arch, version, Path(artwork) / 'splash')
    seen, dirs = set(), set()
    expanded = count = 0
    path = output / 'rootfs.tar.gz'

    with path.open('xb') as raw, gzip.GzipFile(
        fileobj=raw, mode='wb', filename='', mtime=0, compresslevel=1
    ) as compressed:
        with tarfile.open(fileobj=compressed, mode='w|') as target:
            def add(member, data=None):
                nonlocal expanded, count
                if member.name in seen:
                    raise ValueError('Duplicate output member: ' + member.name)
                seen.add(member.name)
                if member.isdir():
                    dirs.add(member.name)
                expanded += member.size
                count += 1
                target.addfile(member, io.BytesIO(data) if data is not None else None)

            def parents(name):
                for parent in reversed(PurePosixPath(name).parents):
                    parent_s = str(parent)
                    if parent_s == '.':
                        continue
                    if parent_s in seen:
                        if parent_s not in dirs:
                            raise ValueError('Non-directory overlay parent: ' + parent_s)
                        continue
                    member = tarfile.TarInfo(parent_s)
                    member.type, member.mode = tarfile.DIRTYPE, 0o755
                    member.uid, member.gid = owner_for(parent_s)
                    add(member)

            # 1. Base rootfs
            with tarfile.open(base, 'r|gz') as source:
                for member in source:
                    name = str(PurePosixPath(member.name))
                    if name == '.':
                        continue
                    if name.startswith('/') or '..' in PurePosixPath(name).parts:
                        raise ValueError('Unsafe base member: ' + name)
                    if name.startswith('usr/lib/modules/'):
                        raise ValueError('Base contains kernel modules; Orchard kernel package supplies them')
                    if name in additions or any(name.startswith(p + '/') for p in ('dev', 'proc', 'sys', 'run')):
                        continue
                    if name.startswith(('root/.ssh/', 'etc/ssh/ssh_host_', '.orchard-')):
                        raise ValueError('Private/reserved input member: ' + name)
                    if not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
                        raise ValueError('Special base member: ' + name)
                    member.name = name
                    if name == 'root':
                        member.mode = 0o700
                    add(member, source.extractfile(member).read() if member.isfile() else None)

            # 2. Optional cross-compiled Mesa SGX543 + gpu-probe
            if mesa is not None:
                with tarfile.open(mesa, 'r|gz') as source:
                    for member in source:
                        name = str(PurePosixPath(member.name))
                        if name == '.':
                            continue
                        if name.startswith('/') or '..' in PurePosixPath(name).parts:
                            raise ValueError('Unsafe Mesa member: ' + name)
                        if name in additions:
                            continue
                        if member.isdir() and name in dirs:
                            continue
                        if not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
                            raise ValueError('Special Mesa member: ' + name)
                        parents(name)
                        member.name = name
                        member.uid, member.gid = 0, 0
                        member.uname, member.gname = '', ''
                        add(member, source.extractfile(member).read() if member.isfile() else None)

            # 3. Overlay + pre-rendered default theme + Orchard contract files
            for name, (data, mode) in sorted(additions.items()):
                parents(name)
                member = tarfile.TarInfo(name)
                member.mode, member.size = mode, len(data)
                member.uid, member.gid = owner_for(name)
                add(member, data)

            # 4. Enable Orchard systemd units
            for unit in UNITS:
                name = 'etc/systemd/system/multi-user.target.wants/' + unit
                if name in seen:
                    continue
                parents(name)
                member = tarfile.TarInfo(name)
                member.type, member.mode = tarfile.SYMTYPE, 0o777
                member.linkname = '/usr/lib/systemd/system/' + unit
                add(member)

    result = {
        'schema': 2,
        'kind': 'rootfs',
        'release': version,
        'architecture': arch,
        'system': DISTRO,
        'bytes': path.stat().st_size,
        'sha256': sha(path),
        'compression': 'gzip',
        'expanded_bytes': expanded,
        'members': count,
        'base_sha256': record['sha256'],
        'mesa_sgx_sha256': mesa_record['sha256'] if mesa_record else None,
    }
    (output / 'rootfs.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def build_block_image(orchard, rootfs, output, *, use_orchard_container=False):
    script = Path(orchard) / 'boot/root-image/build-inside.py'
    if not use_orchard_container and script.is_file() and all(
        shutil.which(tool) for tool in ('mke2fs', 'dumpe2fs', 'e2fsck', 'zstd')
    ):
        sudo = [] if os.geteuid() == 0 else ['sudo', '-n']
        with tempfile.TemporaryDirectory(dir=output.parent, prefix='.root-img-work-') as work:
            cmd = [*sudo, 'env', f'ORCHARD_WORK={work}', sys.executable, str(script), str(rootfs), str(output)]
            print('+', ' '.join(cmd), flush=True)
            subprocess.run(cmd, check=True)
    else:
        orchard_command(orchard, 'image.root_image', rootfs, '--output', output)
    return json.loads((output / 'root-image.json').read_text())


def table(name, row):
    return '\n[' + name + ']\n' + ''.join(k + ' = ' + json.dumps(v) + '\n' for k, v in row.items())


def receipt(path):
    return {'file': path.name, 'bytes': path.stat().st_size, 'sha256': sha(path)}


FIRST_BOOT_ROOM = 512 * 1024 * 1024
STEP = 500_000_000
RECOMMENDED = 4_000_000_000


def space(root_map):
    record = json.loads(Path(root_map).read_text())
    restored, filesystem = record['restored_bytes'], record['blocks'] * record['block_size']
    minimum = -(-max(restored + FIRST_BOOT_ROOM, filesystem) // STEP) * STEP
    return {'minimum_bytes': minimum, 'recommended_bytes': max(RECOMMENDED, minimum)}


def manifests(output, version, root, arch='armv7'):
    document = (
        f'schema = 2\nkind = "orchard.install"\ndistro = "{DISTRO}"\n'
        f'name = "{DISPLAY_NAME}"\nversion = {json.dumps(version)}\n'
        f'architecture = {json.dumps(arch)}\n'
    )
    document += table('install', {
        'default_root': '/omarchy-debian',
        'base': 'dpkg',
        'ready': '/run/orchard-ready',
        **space(output / 'root.map.json'),
    })
    document += table('install.account', {
        'user': 'tablet',
        'password': True,
        'pin': False,
        'passwordless_sudo': False,
    })
    document += table('root', {k: v for k, v in root.items() if k != 'map'})
    document += table('root.map', root['map'])
    # Orchard distribution contract: 32-bit armv7 releases carry NO [logo].
    if arch == 'aarch64':
        document += table('logo', receipt(output / 'logo.bin'))
    path = output / 'release.toml'
    path.write_text(document)
    (output / 'index.toml').write_text(
        f'schema = 2\nkind = "orchard.index"\ndistro = "{DISTRO}"\n'
        + table('release', receipt(path))
    )
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    for name in ('base', 'base-receipt', 'artwork', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--mesa', type=Path)
    parser.add_argument('--mesa-receipt', type=Path)
    parser.add_argument('--version', required=True)
    parser.add_argument('--arch', choices=sorted(ARCHITECTURES), default='armv7')
    parser.add_argument('--orchard', type=Path)
    parser.add_argument('--use-orchard-root-image', action='store_true')
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error('Choose a new output directory')
    if (args.mesa is None) != (args.mesa_receipt is None):
        parser.error('Pass both --mesa and --mesa-receipt together')

    orchard = orchard_root(args.orchard)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.omarchy-build-', dir=args.output.parent) as temp:
        output = Path(temp) / 'release'
        output.mkdir()
        root_archive(
            args.base, args.base_receipt, args.artwork, output, args.version, args.arch,
            mesa=args.mesa, mesa_receipt=args.mesa_receipt,
        )
        root = build_block_image(
            orchard, output / 'rootfs.tar.gz', output,
            use_orchard_container=args.use_orchard_root_image,
        )
        if args.arch == 'aarch64':
            shutil.copyfile(args.artwork / 'logo.bin', output / 'logo.bin')
        manifests(output, args.version, root, args.arch)
        (output / 'build-receipt.json').write_text(json.dumps({
            'distro': DISTRO,
            'system': DISTRO,
            'version': args.version,
            'architecture': args.arch,
            'orchard': orchard_revision(orchard),
            'base': json.loads(args.base_receipt.read_text()),
            'mesa_sgx': json.loads(args.mesa_receipt.read_text()) if args.mesa_receipt else None,
            'artwork': {name: receipt(args.artwork / name) for name in ('splash', 'logo.bin')},
            'physical_device_operations_performed': False,
            'hardware_validated': False,
        }, indent=2) + '\n')
        os.rename(output, args.output)
    print('Candidate release assembled (not hardware-validated):', args.output)


if __name__ == '__main__':
    main()
