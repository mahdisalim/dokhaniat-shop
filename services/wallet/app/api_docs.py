"""Disable public API documentation in deployed wallet containers."""


def docs_kwargs() -> dict:
    return {"docs_url": None, "redoc_url": None, "openapi_url": None}
