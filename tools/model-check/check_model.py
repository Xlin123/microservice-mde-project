#!/usr/bin/env python3
"""Check that saved Papyrus models keep their MicroservicesProfile data, without a GUI.

Example:
    python3 tools/model-check/check_model.py MicroServiceModels/*.uml

Exits 0 when every model passes and 1 otherwise. Models are only read, never written.
"""
import argparse
import subprocess
from pathlib import Path

import papyrus


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('models', nargs='+', type=Path, help='.uml application models to check')
    parser.add_argument('--plugins', type=Path, help='Papyrus plugins directory containing the EMF and UML2 jars')
    args = parser.parse_args()
    try:
        jars = papyrus.jars(papyrus.plugins_dir(args.plugins))
    except FileNotFoundError as error:
        parser.error(str(error))
    source = Path(__file__).resolve().parent / 'ModelSerializationCheck.java'
    return papyrus.compile_and_run([source], 'ModelSerializationCheck', [str(m) for m in args.models], jars)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
