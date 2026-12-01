"""Error handling shared by every generated service.

Copied verbatim from microservice_generator.base.runtime; do not edit the copy.

Example:
    raise NotImplementedOperation('OrderService.createOrder')
"""

from collections.abc import Callable

import fastapi
from fastapi import responses


class NotImplementedOperation(NotImplementedError):
    """Raised by a scaffolded method that has not been implemented yet.

    Only this type answers 501. Any other `NotImplementedError` stays a 500, so a
    library's internal message never reaches the client.
    """

    def __init__(self, operation: str) -> None:
        super().__init__(f'{operation} is not implemented')
        self.operation = operation


async def _not_implemented(
    request: fastapi.Request, error: NotImplementedOperation
) -> responses.JSONResponse:
    return responses.JSONResponse(status_code=501, content={'detail': str(error)})


def found_or_404[**P, T](operation: Callable[P, T | None], /, *args: P.args, **kwargs: P.kwargs) -> T:
    """The result of `operation`, or a 404 if it is None: how a 0..1 route result answers.

    `operation` is positional-only, so no keyword argument of the model can collide
    with it.

    Example:
        return errors.found_or_404(implementation.find_order, order_id=order_id)
    """
    result = operation(*args, **kwargs)
    if result is None:
        raise fastapi.HTTPException(status_code=404)
    return result


def install_error_handlers(app: fastapi.FastAPI) -> None:
    """Answer 501, naming the operation, for every `NotImplementedOperation`."""
    app.add_exception_handler(NotImplementedOperation, _not_implemented)
