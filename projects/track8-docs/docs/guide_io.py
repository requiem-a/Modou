from pathlib import Path


def read_nonempty_text(path, label):
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise ValueError(f"{label} could not be read: {error}") from error
    if not text.strip():
        raise ValueError(f"{label} is empty")
    return text
