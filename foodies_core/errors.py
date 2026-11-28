"""Error types raised by repositories and services.

The agent maps `code` to an HTTP status: not_found 404, not_allowed 403, invalid_input 422,
conflict 409, upstream_error 502.
"""


class FoodiesError(Exception):
    code: str = "error"

    def __init__(self, message: str = ""):
        self.message = message or self.code.replace("_", " ")
        super().__init__(self.message)


class NotFound(FoodiesError):
    code = "not_found"


class NotAllowed(FoodiesError):
    code = "not_allowed"


class InvalidInput(FoodiesError):
    code = "invalid_input"


class Conflict(FoodiesError):
    code = "conflict"


class UpstreamError(FoodiesError):
    code = "upstream_error"
