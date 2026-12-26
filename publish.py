#!/usr/bin/env python3
"""Stage a root-only Orchard v2 release directory for GitHub Releases hosting.

Rewrites local `file = "..."` receipts in release.toml and index.toml to immutable
`https://github.com/<repo>/releases/download/<tag>/<file>` URLs and validates the
staged manifests against Orchard's JSON schema without importing orchard Python.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import tomllib

PROJECT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT))
from snapshot import command as orchard_command, root as orchard_root, sha  # noqa: E402


def dump_toml(document, prefix=''):
    lines = []
    scalars = []
    tables = []
    for key, value in document.items():
        if isinstance(value, dict):
            tables.append((key, value))
        else:
            scalars.append((key, value))
    if prefix:
        lines.append(f'[{prefix}]')
    for key, value in scalars:
        lines.append(f'{key} = {json.dumps(value)}')
    for key, value in tables:
        sub = f'{prefix}.{key}' if prefix else key
        if lines:
            lines.append('')
        lines.append(dump_toml(value, sub))
    return '\n'.join(lines) + ('\n' if not prefix else '')


def verify_and_stage(directory, receipt, stage, base_url):
    name = receipt['file']
    if '/' in name or '\\' in name or name in ('', '.', '..'):
        raise ValueError(f'Unsafe artifact filename: {name}')
    src = directory / name
    if src.is_symlink() or not src.is_file():
        raise ValueError(f'Missing or symlinked artifact: {src}')
    if src.stat().st_size != receipt['bytes'] or sha(src) != receipt['sha256']:
        raise ValueError(f'Artifact receipt mismatch: {name}')
    dst = stage / name
    if not dst.exists():
        try:
            os.link(src, dst)
        except OSError:
            shutil.copyfile(src, dst)
    return {'url': f'{base_url}/{name}', 'bytes': receipt['bytes'], 'sha256': receipt['sha256']}


def publish(release_dir, repository, tag, output, *, orchard=None):
    release_dir = Path(release_dir)
    output = Path(output)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9._-]*', repository):
        raise ValueError(f'Invalid repository name: {repository}')
    if tag in ('latest', 'main', 'master') or not re.fullmatch(r'v?[A-Za-z0-9][A-Za-z0-9._-]*', tag):
        raise ValueError(f'Invalid release tag: {tag}')
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)

    index_path = release_dir / 'index.toml'
    index = tomllib.loads(index_path.read_text())
    if index.get('schema') != 2 or index.get('kind') != 'orchard.index':
        raise ValueError('Expected schema v2 orchard.index')

    manifest_file = index['release']['file']
    manifest_path = release_dir / manifest_file
    if manifest_path.stat().st_size != index['release']['bytes'] or sha(manifest_path) != index['release']['sha256']:
        raise ValueError('release.toml differs from index.toml receipt')
    manifest = tomllib.loads(manifest_path.read_text())
    if manifest.get('schema') != 2 or manifest.get('kind') != 'orchard.install':
        raise ValueError('Expected schema v2 orchard.install')

    base_url = f'https://github.com/{repository}/releases/download/{tag}'
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.publish-', dir=output.parent) as temp:
        stage = Path(temp) / 'publication'
        stage.mkdir()

        # Stage and rewrite [root] and [root.map] receipts (and [logo] if present).
        root_tbl = dict(manifest['root'])
        if 'map' in root_tbl:
            root_tbl['map'] = verify_and_stage(release_dir, root_tbl['map'], stage, base_url)
        root_staged = verify_and_stage(release_dir, root_tbl, stage, base_url)
        root_tbl.pop('file', None)
        root_tbl['url'] = root_staged['url']
        manifest['root'] = root_tbl

        if 'logo' in manifest:
            manifest['logo'] = verify_and_stage(release_dir, manifest['logo'], stage, base_url)

        published_manifest = stage / manifest_file
        published_manifest.write_text(dump_toml(manifest))

        hosted_index = {
            'schema': 2,
            'kind': 'orchard.index',
            'distro': index['distro'],
            'release': {
                'url': f'{base_url}/{manifest_file}',
                'bytes': published_manifest.stat().st_size,
                'sha256': sha(published_manifest),
            },
        }
        published_index = stage / 'index.toml'
        published_index.write_text(dump_toml(hosted_index))

        if orchard is not None:
            orchard_command(orchard, 'manifests', published_index, published_manifest)

        os.rename(stage, output)
    return output / 'index.toml'


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--release-dir', type=Path, required=True)
    parser.add_argument('--repository', required=True)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--orchard', type=Path)
    args = parser.parse_args()
    orchard = orchard_root(args.orchard)
    print(publish(args.release_dir, args.repository, args.tag, args.output, orchard=orchard))


if __name__ == '__main__':
    main()
