"""Run Orchard's producers as commands from a snapshot, never importing orchard Python."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tomllib

PROJECT = Path(__file__).resolve().parent


def root(explicit=None):
    """Locate the Orchard snapshot directory."""
    for candidate in (explicit, os.environ.get('ORCHARD_CHECKOUT'), PROJECT / '.orchard'):
        if candidate and (Path(candidate) / 'src/orchard').is_dir():
            return Path(candidate).resolve()
    raise SystemExit(
        'No orchard snapshot: run under orchard build, set ORCHARD_CHECKOUT, or pass --orchard DIR'
    )


def command(snapshot, module, *argv, **kwargs):
    """Run orchard.<module> from SNAPSHOT as a subprocess."""
    environment = {
        **os.environ,
        'PYTHONPATH': str(Path(snapshot) / 'src'),
        'ORCHARD_CHECKOUT': str(snapshot),
    }
    cmd = [sys.executable, '-m', f'orchard.{module}', *map(str, argv)]
    print('+', ' '.join(cmd), flush=True)
    return subprocess.run(cmd, env=environment, check=True, **kwargs)


ARCHITECTURES = {'arm64': 'aarch64', 'arm': 'armv7'}


def platforms(snapshot):
    """Return {platform: userspace_arch} for platforms declared in SNAPSHOT."""
    result = {}
    for path in sorted((Path(snapshot) / 'platforms').glob('*.toml')):
        kernel = tomllib.loads(path.read_text())['kernel']['arch']
        if kernel not in ARCHITECTURES:
            raise ValueError(f'{path.name}: no root for kernel architecture {kernel}')
        result[path.stem] = ARCHITECTURES[kernel]
    return result


def revision(snapshot):
    """Return {commit, modified} if SNAPSHOT is a git checkout, else None."""
    def git(*argv):
        return subprocess.run(
            ['git', '-C', str(snapshot), *argv],
            capture_output=True,
            text=True,
            timeout=30,
        )
    head = git('rev-parse', 'HEAD')
    if head.returncode != 0 or not re.fullmatch(r'[0-9a-f]{40}', head.stdout.strip()):
        return None
    return {'commit': head.stdout.strip(), 'modified': bool(git('status', '--porcelain').stdout.strip())}


def sha(path):
    """Compute SHA-256 hex digest of PATH."""
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


_NAME = re.compile(r'[a-z0-9][a-z0-9._-]*')


def component(name, inputs, produce, *, artifact, keep=2):
    """Build or reuse a content-addressed component under out/components/NAME/KEY/ARTIFACT."""
    if not _NAME.fullmatch(name) or '/' in artifact or artifact in ('', '.', '..'):
        raise ValueError('Invalid component name or artifact')
    entries = {}
    for relative in inputs:
        top = PROJECT / relative
        if not top.exists():
            continue
        files = [top] if top.is_file() else sorted(
            p for p in top.rglob('*') if p.is_file() and '__pycache__' not in p.parts
        )
        for path in files:
            entries[str(path.relative_to(PROJECT))] = f'{path.stat().st_mode & 0o777}:{sha(path)}'
    if not entries:
        raise ValueError(f'{name}: no input files under {", ".join(inputs)}')
    key = hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
    directory = PROJECT / 'out/components' / name
    target = directory / key[:16]
    if (target / artifact).exists():
        print(f'Reusing {name}: {target.relative_to(PROJECT)}', flush=True)
        os.utime(target)
        return target / artifact
    print(f'Building {name}: {target.relative_to(PROJECT)}', flush=True)
    partial = directory / f'.partial-{key[:16]}'
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    work = PROJECT / 'out/components/.work' / f'{name}-{key[:16]}'
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True, exist_ok=True)
    produce(partial / artifact, work)
    if not (partial / artifact).exists():
        raise ValueError(f'{name}: the build made no {artifact}')
    shutil.rmtree(target, ignore_errors=True)
    os.replace(partial, target)
    older = sorted(
        (p for p in directory.iterdir() if p.is_dir() and p != target and not p.name.startswith('.')),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for path in older[max(keep - 1, 0):]:
        shutil.rmtree(path)
    shutil.rmtree(work, ignore_errors=True)
    return target / artifact
