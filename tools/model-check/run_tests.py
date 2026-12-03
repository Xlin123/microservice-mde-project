#!/usr/bin/env python3
"""Run the model serialization check tests against a local Papyrus installation.

Example:
    python3 tools/model-check/run_tests.py

Fixtures are written to a temporary directory beside a copy of the shared profile;
repository application models are never loaded.
"""
import argparse
import subprocess
from pathlib import Path

import papyrus


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--plugins', type=Path, help='Papyrus plugins directory containing the EMF and UML2 jars')
    args = parser.parse_args()
    try:
        jars = papyrus.jars(papyrus.plugins_dir(args.plugins))
    except FileNotFoundError as error:
        parser.error(str(error))
    here = Path(__file__).resolve().parent
    sources = [here / 'ModelSerializationCheck.java', here / 'tests/ModelSerializationCheckTest.java']
    return papyrus.compile_and_run(sources, 'ModelSerializationCheckTest', [str(here.parent.parent)], jars)


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        raise SystemExit(error.returncode) from None
