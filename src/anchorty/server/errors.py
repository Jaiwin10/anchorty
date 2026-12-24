"""Errors the interface can act on: a stable code to pick its own words from, and a plain message for everyone else."""

from __future__ import annotations


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **details: object):
        super().__init__(message)
        self.status, self.code, self.message, self.details = status, code, message, details

    def body(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, **({"details": self.details} if self.details else {})}}


def not_found(what: str = "agent") -> ApiError:
    """Also the answer for things that belong to someone else, so nobody can find out that they exist."""
    return ApiError(404, "not_found", f"This {what} does not exist, or it is not yours.")
