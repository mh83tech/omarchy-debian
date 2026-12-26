#!/usr/bin/env python3
"""Build Orchard OSPL boot splash and m1n1 custom logo binary."""
import argparse
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGO_MAGIC = b'm1n1_logo_256128'


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), HERE / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        parser.error('Choose a new output directory')
    logo, splash = load('generate-logo'), load('splash')
    size = json.loads((HERE / 'artwork/presentation.json').read_text())['size']
    args.output.mkdir(parents=True)
    (args.output / 'splash').write_bytes(splash.splash(logo.rgba(size)))
    (args.output / 'logo.bin').write_bytes(LOGO_MAGIC + logo.rgba(256) + logo.rgba(128))
    print(f'Built {args.output}/splash and {args.output}/logo.bin')


if __name__ == '__main__':
    main()
