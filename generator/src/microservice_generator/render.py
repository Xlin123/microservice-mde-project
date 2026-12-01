"""Render templates and read runtime files from the base package.

Example:
    source = render('generated/__init__.py.j2', service=service_view(application))
"""

import json
from importlib import resources
from pathlib import PurePosixPath

import jinja2

_BASE = 'microservice_generator.base'

# autoescape is off because the output is Python source, not HTML. Model strings
# placed in literals must go through the `pyrepr` filter instead.
_ENVIRONMENT = jinja2.Environment(
    loader=jinja2.PackageLoader('microservice_generator', 'base/templates'),
    undefined=jinja2.StrictUndefined,
    autoescape=False,
    keep_trailing_newline=True,
    trim_blocks=True,
    lstrip_blocks=True,
)
_ENVIRONMENT.filters['pyrepr'] = repr
# A JSON string is a valid YAML scalar, so model strings cannot break out of YAML.
_ENVIRONMENT.filters['yamlstr'] = json.dumps
# Must match `line-length` in the ruff configuration generated code is checked with.
_ENVIRONMENT.globals['line_length'] = 110


def render(template: str, **context: object) -> str:
    """Render `template` (relative to `base/templates/`) with `context`.

    A variable the template uses but `context` lacks raises `jinja2.UndefinedError`.
    """
    return _ENVIRONMENT.get_template(template).render(**context)


def runtime_files() -> dict[PurePosixPath, str]:
    """Every `.py` file in `base/runtime/`, keyed by its path relative to that directory."""
    runtime = resources.files(_BASE).joinpath('runtime')
    return {
        PurePosixPath(entry.name): entry.read_text(encoding='utf-8')
        for entry in sorted(runtime.iterdir(), key=lambda entry: entry.name)
        if entry.name.endswith('.py')
    }
