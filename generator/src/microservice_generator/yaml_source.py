"""Parse IR text into plain Python data, rejecting YAML features the IR never needs.

Example:
    data = parse_yaml('version: "1.0"\\n')
    assert data == {'version': '1.0'}
"""

import yaml

from microservice_generator.errors import IRError

MAX_IR_BYTES = 1024 * 1024


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects aliases and duplicate keys.

    Aliases allow exponential expansion ("billion laughs"), and PyYAML silently keeps
    the last of several duplicate keys, which would hide a mistake in the IR.
    """

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            mark = self.peek_event().start_mark
            raise IRError(_position(mark), 'YAML aliases are not allowed in the IR')
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in seen:
                raise IRError(_position(key_node.start_mark), f'duplicate key {key!r}')
            seen.add(key)
        return super().construct_mapping(node, deep=deep)


def _position(mark) -> str:
    return f'line {mark.line + 1}, column {mark.column + 1}'


def parse_yaml(text: str) -> object:
    """Parse one YAML document of at most `MAX_IR_BYTES` UTF-8 bytes.

    Raises `IRError` for oversized input, malformed YAML, aliases and duplicate keys.
    """
    size_bytes = len(text.encode('utf-8'))
    if size_bytes > MAX_IR_BYTES:
        raise IRError('<document>', f'IR is {size_bytes} bytes; the limit is {MAX_IR_BYTES}')
    try:
        return yaml.load(text, Loader=_StrictLoader)  # noqa: S506 -- _StrictLoader extends SafeLoader.
    except yaml.MarkedYAMLError as error:
        mark = error.problem_mark or error.context_mark
        location = _position(mark) if mark else '<document>'
        raise IRError(location, f'malformed YAML: {error.problem or error.context}') from error
    except yaml.YAMLError as error:
        raise IRError('<document>', f'malformed YAML: {error}') from error
