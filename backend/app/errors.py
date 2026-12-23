"""Errors that explain, in plain words, why an action was refused."""


class DomainError(Exception):
    """A rule said no. `code` is for programs, `message` is for people and agents."""

    status = 400

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class NotFound(DomainError):
    status = 404


class Conflict(DomainError):
    status = 409


class Unauthorized(DomainError):
    status = 401


class TooManyRequests(DomainError):
    status = 429
