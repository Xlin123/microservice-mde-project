"""Errors raised by the generator."""


class IRError(Exception):
    """The IR is malformed or violates a modelling rule.

    `location` points at the offending part of the IR, either as a dotted key path
    such as `classes.orders_router.prefix` or as a YAML line and column.

    Example:
        try:
            load_system(text)
        except IRError as error:
            print(error.location, error.message)
    """

    def __init__(self, location: str, message: str):
        super().__init__(f'{location}: {message}')
        self.location = location
        self.message = message
