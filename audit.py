#!/usr/bin/env python3
"""Audit an Omarchy Debian release bundle and verify Orchard schema + local receipts."""
import argparse
import json
from pathlib import Path, PurePosixPath
import struct
import sys
import tarfile
import tomllib

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
from snapshot import command as orchard_command, root as orchard_root, sha  # noqa: E402

DISTRO = 'omarchy-debian'
ORCHARDS = {'platforms', 'install_tools', 'pongo', 'm1n1', 'cascadia', 'board_data'}
ARCHITECTURES = {'aarch64': {'class': 2, 'machine': 183}, 'armv7': {'class': 1, 'machine': 40}}
DEBIAN_SOURCES = (
    'Types: deb\n'
    'URIs: https://github.com/OrchardLinux/packages/releases/download/debian-{arch}/\n'
    'Suites: ./\n'
    'Signed-By: /usr/share/keyrings/orchardlinux-packages.gpg\n'
)
DEBIAN_ARCH = {
    'aarch64': {'debian': 'arm64', 'loader': 'usr/lib/ld-linux-aarch64.so.1'},
    'armv7': {'debian': 'armhf', 'loader': 'usr/lib/ld-linux-armhf.so.3'},
}
WANTS = 'etc/systemd/system/'
LOGO_MAGIC, LOGO_BYTES = b'm1n1_logo_256128', 16 + (256 * 256 + 128 * 128) * 4
BOOT_ENTRIES_COMMANDS = (
    'sh', 'awk', 'tr', 'cat', 'cp', 'mv', 'rm', 'mkdir', 'rmdir', 'od', 'dd', 'cmp',
    'sha256sum', 'wc', 'head', 'sort', 'sync', 'printf', 'uname', 'mount', 'dpkg',
)
REQUIRED_PACKAGES = (
    'systemd', 'openssh-server', 'python3', 'e2fsprogs', 'dosfstools', 'sudo',
    'iwd', 'openresolv', 'bluez', 'greetd', 'labwc', 'waybar', 'fuzzel', 'wvkbd',
    'foot', 'mako-notifier', 'swaybg', 'systemd-zram-generator', 'earlyoom',
    'brightnessctl', 'iio-sensor-proxy', 'neovim', 'tmux', 'btop', 'lf', 'dillo',
)
OMARCHY_BINARIES = (
    'omarchy-theme-set', 'omarchy-menu', 'omarchy-wifi', 'omarchy-bluetooth',
    'omarchy-display', 'omarchy-kbd', 'omarchy-autorotate', 'omarchy-agent', 'omarchy-sysinfo',
)
THEMES = ('tokyo-night', 'catppuccin-mocha', 'gruvbox-dark', 'nord', 'kanagawa', 'obsidian-mono')


def check_elf_arch(data, arch):
    if data[:4] != b'\x7fELF':
        return False
    target = ARCHITECTURES[arch]
    assert data[4] == target['class'], f'ELF class mismatch: got {data[4]}, expected {target["class"]}'
    machine = struct.unpack_from('<H', data, 18)[0]
    assert machine == target['machine'], f'ELF machine mismatch: got {machine}, expected {target["machine"]}'
    return True


def audit(directory, orchard):
    directory = Path(directory)
    index = tomllib.loads((directory / 'index.toml').read_text())
    assert index['schema'] == 2 and index['kind'] == 'orchard.index' and index['distro'] == DISTRO
    manifest = tomllib.loads((directory / 'release.toml').read_text())
    assert manifest['schema'] == 2 and manifest['kind'] == 'orchard.install' and manifest['distro'] == DISTRO

    record = json.loads((directory / 'rootfs.json').read_text())
    arch = record['architecture']
    rootfile = directory / 'rootfs.tar.gz'
    assert rootfile.stat().st_size == record['bytes'] and sha(rootfile) == record['sha256']
    assert manifest['architecture'] == arch and not (ORCHARDS & manifest.keys())
    assert manifest['install']['base'] == 'dpkg'
    assert manifest['install']['ready'] == '/run/orchard-ready'
    assert manifest['install']['account'] == {
        'user': 'tablet', 'password': True, 'pin': False, 'passwordless_sudo': False,
    }

    rows = [manifest['root'], manifest['root']['map']]
    if arch == 'aarch64':
        rows.append(manifest['logo'])
        logo = (directory / manifest['logo']['file']).read_bytes()
        assert logo.startswith(LOGO_MAGIC) and len(logo) == LOGO_BYTES
    else:
        assert 'logo' not in manifest, '32-bit armv7 release must not include [logo]'
    for row in rows:
        path = directory / row['file']
        assert path.stat().st_size == row['bytes'] and sha(path) == row['sha256'], row['file']

    entries = {}
    size = elf_files = 0
    with tarfile.open(rootfile, 'r|gz') as archive:
        for m in archive:
            assert m.name not in entries, f'duplicate member {m.name}'
            assert not m.name.startswith('/') and '..' not in PurePosixPath(m.name).parts, m.name
            assert m.isfile() or m.isdir() or m.issym() or m.islnk(), m.name
            is_home = m.name == 'home/tablet' or m.name.startswith('home/tablet/')
            assert (m.uid < 1000 and m.gid < 1000) or (is_home and (m.uid, m.gid) == (1000, 1000)), (
                f'bad owner {m.uid}:{m.gid} on {m.name}'
            )
            assert not m.name.startswith((
                'usr/lib/modules/', 'boot/vmlinuz', 'etc/initramfs-tools',
                'etc/ssh/ssh_host_', 'root/.ssh/', 'home/tablet/.ssh',
            )), m.name
            assert not m.name.startswith('usr/bin/qemu-'), f'qemu leaked into rootfs: {m.name}'
            data = archive.extractfile(m).read() if m.isfile() else None
            if data is not None:
                elf_files += check_elf_arch(data, arch)
            entries[m.name] = (data, m.mode, m.linkname)
            size += m.size

    assert len(entries) == record['members'] and size == record['expanded_bytes']
    debian = DEBIAN_ARCH[arch]
    for name, target in (('lib', 'usr/lib'), ('bin', 'usr/bin'), ('sbin', 'usr/sbin')):
        assert entries[name][2] == target, name
    assert entries['usr/sbin/init'][2].endswith('lib/systemd/systemd')
    assert entries[debian['loader']][2] or entries[debian['loader']][0].startswith(b'\x7fELF')
    assert entries['etc/debian_version'][0].startswith(b'13.')
    assert b'trixie' in entries['etc/apt/sources.list.d/debian.sources'][0]

    status = entries['var/lib/dpkg/status'][0].decode()
    arches = {line.split(': ', 1)[1] for line in status.splitlines() if line.startswith('Architecture: ')}
    assert arches <= {debian['debian'], 'all'}, arches
    for pkg in REQUIRED_PACKAGES:
        assert f'Package: {pkg}\n' in status, f'missing package {pkg}'
    assert 'Package: wireless-regdb\n' not in status
    assert not any(line.startswith('Package: linux-image') for line in status.splitlines())

    assert entries['etc/apt/sources.list.d/orchard.sources'][0].decode() == DEBIAN_SOURCES.format(arch=debian['debian'])
    assert entries['usr/share/keyrings/orchardlinux-packages.gpg'][0] == (PROJECT / 'keys/orchardlinux-packages.gpg').read_bytes()
    for name in BOOT_ENTRIES_COMMANDS:
        assert ('usr/bin/' + name in entries) or ('usr/sbin/' + name in entries), name
    assert not [n for n in entries if 'orchard-buttons' in n]
    assert not [n for n in entries if 'orchard-keyboard' in n]
    assert 'usr/bin/loginctl' in entries

    assert entries[WANTS + 'getty.target.wants/serial-getty@ttyGS0.service'][2].endswith('serial-getty@.service')
    assert WANTS + 'multi-user.target.wants/ssh.service' in entries
    assert entries[WANTS + 'multi-user.target.wants/systemd-networkd.service'][2].endswith('systemd-networkd.service')
    assert entries[WANTS + 'multi-user.target.wants/iwd.service'][2].endswith('iwd.service')
    assert entries['usr/lib/systemd/system/default.target'][2] == 'graphical.target'
    assert entries[WANTS + 'display-manager.service'][2].endswith('greetd.service')
    assert entries[WANTS + 'bluetooth.target.wants/bluetooth.service'][2].endswith('bluetooth.service')
    assert entries[WANTS + 'multi-user.target.wants/earlyoom.service'][2].endswith('earlyoom.service')
    assert b'Name=usb0' in entries['usr/lib/systemd/network/50-orchard-usb.network'][0]
    assert b'ssh-keygen -A' in entries['usr/lib/systemd/system/ssh.service.d/orchard.conf'][0]
    assert b'PasswordAuthentication no' in entries['etc/ssh/sshd_config.d/orchard.conf'][0]
    iwd = entries['etc/iwd/main.conf'][0].decode().splitlines()
    assert 'EnableNetworkConfiguration=true' in iwd and 'NameResolvingService=resolvconf' in iwd

    for unit in ('orchard-platform.service', 'orchard-splash.service', 'orchard-ready.service'):
        assert entries[WANTS + 'multi-user.target.wants/' + unit][2] == '/usr/lib/systemd/system/' + unit
    for exe in (
        'usr/libexec/orchard-ready', 'usr/libexec/orchard-check-platform',
        'usr/libexec/orchard-clear-splash', 'usr/libexec/orchard-console',
        'usr/libexec/omarchy-session', 'usr/lib/systemd/system-generators/omarchy-small-ram',
    ):
        assert exe in entries and (entries[exe][1] & 0o111), exe

    for name in OMARCHY_BINARIES:
        p = 'usr/local/bin/' + name
        assert p in entries and (entries[p][1] & 0o111), p
    for theme in THEMES:
        assert f'usr/share/omarchy-debian/themes/{theme}/colors.toml' in entries, theme
    for cfg in (
        'etc/sysctl.d/90-omarchy-memory.conf',
        'etc/systemd/journald.conf.d/90-omarchy-memory.conf',
        'etc/systemd/zram-generator.conf',
        'etc/default/earlyoom',
        'etc/greetd/config.toml',
        'usr/lib/systemd/system/user@.service.d/20-omarchy-oom-score.conf',
        'usr/lib/udev/rules.d/60-omarchy-apple-nand.rules',
        'usr/lib/udev/rules.d/70-omarchy-backlight.rules',
        'home/tablet/.config/labwc/rc.xml',
        'home/tablet/.config/waybar/config.jsonc',
        'home/tablet/.local/share/themes/Omarchy-Current/openbox-3/themerc',
    ):
        assert cfg in entries, cfg

    gallium_paths = [
        n for n in entries
        if n.startswith('opt/orchard-mesa/lib/arm-linux-gnueabihf/libgallium-') and n.endswith('.so')
    ]
    has_mesa_sgx = bool(gallium_paths) and any(
        entries[n][0] is not None and b'apple_sgx' in entries[n][0] for n in gallium_paths
    )
    if record.get('mesa_sgx_sha256'):
        assert has_mesa_sgx, 'missing libgallium-*.so containing apple_sgx'
        for mesa_lib in (
            'opt/orchard-mesa/lib/arm-linux-gnueabihf/libEGL_mesa.so.0',
            'opt/orchard-mesa/lib/arm-linux-gnueabihf/libgbm.so.1',
            'opt/orchard-mesa/lib/arm-linux-gnueabihf/gbm/dri_gbm.so',
        ):
            assert mesa_lib in entries, f'missing {mesa_lib}'
        assert 'usr/lib/omarchy-debian/gpu-probe' in entries, 'missing gpu-probe'
        vendor = json.loads(entries['opt/orchard-mesa/share/glvnd/egl_vendor.d/50_mesa.json'][0])
        assert vendor['ICD']['library_path'] == '/opt/orchard-mesa/lib/arm-linux-gnueabihf/libEGL_mesa.so.0'

    shadow = entries['etc/shadow'][0].decode().splitlines()
    assert any(row.startswith(('root:*:', 'root:!')) for row in shadow)
    assert any(row.startswith(('tablet:!:', 'tablet:*:', 'tablet:!*:')) for row in shadow)
    assert entries['etc/shadow'][1] & 0o007 == 0
    assert entries['etc/machine-id'][0] == b''
    groups = {row.split(':')[0]: row.split(':')[3].split(',') for row in entries['etc/group'][0].decode().splitlines()}
    assert 'tablet' in groups['sudo']
    for grp in ('video', 'audio', 'input', 'render'):
        assert 'tablet' in groups.get(grp, []), grp

    splash = entries['usr/share/orchard/splash'][0]
    width, height = struct.unpack_from('<II', splash, 4)
    assert splash[:4] == b'OSPL' and 0 < width <= 2048 and 0 < height <= 2048
    assert len(splash) == 12 + width * height * 4
    assert json.loads(entries['etc/orchard/release.json'][0])['release'] == record['release']
    users = [line.split(':') for line in entries['etc/passwd'][0].decode().splitlines()]
    assert [row[0] for row in users if 1000 <= int(row[2]) < 60000] == ['tablet']

    # Validate manifests and local receipts using Orchard's official schema validator.
    orchard_command(
        orchard, 'manifests',
        directory / 'index.toml', directory / 'release.toml',
        '--verify-local',
    )

    return {
        'system': DISTRO,
        'architecture': arch,
        'elf_files': elf_files,
        'mesa_sgx_included': has_mesa_sgx,
        'root_sha256': record['sha256'],
        'root_bytes': record['bytes'],
        'block_image_bytes': manifest['root']['bytes'],
        'minimum_bytes': manifest['install']['minimum_bytes'],
        'recommended_bytes': manifest['install']['recommended_bytes'],
        'expanded_bytes': size,
        'root_members': len(entries),
        'splash': [width, height],
        'debian_version': entries['etc/debian_version'][0].decode().strip(),
        'init': 'systemd',
        'libc': 'glibc',
        'display_manager': 'greetd',
        'compositor': 'labwc',
        'physical_device_operations_performed': False,
        'hardware_validated': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--orchard', type=Path)
    args = parser.parse_args()
    result = audit(args.directory, orchard_root(args.orchard))
    (args.directory / 'audit.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
