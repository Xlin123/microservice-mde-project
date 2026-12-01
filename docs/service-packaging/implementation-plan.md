# Generated service packaging

Built in #33, #34 and #35; decisions 39–47 in `docs/python-generator/decisions.md`.

## Gates before an image exists

1. EVL (`ant validate`): model errors, including UML-only rules.
2. Generator: IR errors; nothing written on failure.
3. `uv run ruff check . && uv run ty check .` in the project, before `docker build`.

## Left out

- Dependency vulnerability audit: decided against.
- Dockerfile linting, image scanning: #17 or #18 if wanted.
- The orchestrator: #18.
- Automatic version bumps.
