"""Generate Python microservices from a system IR file.

Example:
    uv run microservice-generator ../documentation/examples/shop.yaml out

Each application gets a project directory in the output directory, named like
`order-application/`, holding two packages: `order_application_generated/`, replaced on
every run, and `order_application/`, where only missing files are created. Client files
that already exist are never changed.

Exits 0 on success and 1 if the IR is invalid or the output directory is unusable.
Nothing is written if the IR is invalid.
"""

import argparse
from pathlib import Path

from microservice_generator.errors import IRError
from microservice_generator.layout import plan, plan_root_files
from microservice_generator.loader import load_system
from microservice_generator.writer import OutputDirectoryError, write_output
from microservice_generator.yaml_source import MAX_IR_BYTES


def read_ir(path: Path) -> str:
    """Read at most `MAX_IR_BYTES` of UTF-8 text from `path`."""
    with path.open('rb') as handle:
        data = handle.read(MAX_IR_BYTES + 1)
    if len(data) > MAX_IR_BYTES:
        raise IRError(str(path), f'IR is larger than {MAX_IR_BYTES} bytes')
    try:
        return data.decode('utf-8')
    except UnicodeDecodeError as error:
        raise IRError(str(path), f'IR is not valid UTF-8 at byte {error.start}') from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='microservice-generator',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('ir', type=Path, help='system IR YAML file')
    parser.add_argument('output', type=Path, help='output directory; created if missing')
    args = parser.parse_args(argv)
    try:
        text = read_ir(args.ir)
    except FileNotFoundError:
        parser.exit(1, f'{parser.prog}: error: IR file not found: {args.ir}\n')
    except IRError as error:
        parser.exit(1, f'{parser.prog}: error: {error}\n')
    try:
        system = load_system(text)
        services = plan(system)
        root_files = plan_root_files(system)
        created = write_output(args.output, services, root_files)
    except IRError as error:
        parser.exit(1, f'{parser.prog}: error: {args.ir}: {error}\n')
    except OutputDirectoryError as error:
        parser.exit(1, f'{parser.prog}: error: {error}\n')
    for relative in root_files:
        print(f'generated {args.output / relative}')
    for service in services:
        print(f'generated {args.output / service.project / service.generated_package}/')
    for relative in created:
        print(f'created   {args.output / relative}')
    return 0
