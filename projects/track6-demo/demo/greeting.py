"""Tiny real feature exercised by the demo worker."""


def greet(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be non-empty text")
    return f"Hello, {name.strip()}!"
