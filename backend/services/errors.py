"""Errors raised by services with a safe, user-facing message and an HTTP status."""


class ServiceError(Exception):
    """A request problem the client can act on. `detail` is shown to users, so it must not leak internals."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail
