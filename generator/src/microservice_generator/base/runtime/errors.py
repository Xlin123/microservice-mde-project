"""Error handling shared by every generated service.

Copied verbatim from microservice_generator.base.runtime; do not edit the copy.

Example:
    raise NotImplementedOperation('OrderService.createOrder')
"""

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


def install_error_handlers(app: fastapi.FastAPI) -> None:
    """Answer 501, naming the operation, for every `NotImplementedOperation`."""
    app.add_exception_handler(NotImplementedOperation, _not_implemented)
