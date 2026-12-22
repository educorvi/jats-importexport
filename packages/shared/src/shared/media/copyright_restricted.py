from pathlib import Path

IMAGE_PATH = Path(__file__).parent / "copyright_restricted.png"

_cached_content = None


def get_copyright_restricted_image():
    global _cached_content
    if _cached_content is None:
        with open(IMAGE_PATH, "rb") as f:
            _cached_content = f.read()
    return _cached_content, "image/png"
