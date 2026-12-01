"""Qualified names in the IR, such as `OrderApplication.OrderService.create_order`.

Segments are separated by `.`. A `.` or `\\` inside a segment is escaped with a
backslash; any other escape is malformed. `join` produces the canonical spelling,
so two references to the same element always compare equal.

Example:
    assert split('Orders\\\\.v2.Order') == ('Orders.v2', 'Order')
    assert join('Orders.v2', 'Order') == 'Orders\\\\.v2.Order'
"""


def split(name: str) -> tuple[str, ...] | None:
    """The unescaped segments of `name`, or None if it is malformed or has an empty segment."""
    segments, current, escaped = [], [], False
    for character in name:
        if escaped:
            if character not in '.\\':
                return None
            current.append(character)
            escaped = False
        elif character == '\\':
            escaped = True
        elif character == '.':
            segments.append(''.join(current))
            current = []
        else:
            current.append(character)
    if escaped:
        return None
    segments.append(''.join(current))
    return tuple(segments) if all(segments) else None


def join(*segments: str) -> str:
    """The canonical qualified name for `segments`."""
    return '.'.join(segment.replace('\\', '\\\\').replace('.', '\\.') for segment in segments)
