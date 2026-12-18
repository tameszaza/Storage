"""On-demand HEIF stills. Call only after normal file or share authorization."""
import fcntl
import hashlib
import io
import os
from pathlib import Path


EXTENSIONS = {".heic", ".heif"}
MAX_BYTES = 64 * 1024 * 1024
SIZES = {"thumb": 512, "full": 2560}


def preview_variant(name, size):
    return size if Path(name).suffix.lower() in EXTENSIONS else None


def heic_preview(path):
    from flask import Response, request
    size = SIZES.get(request.args.get("preview"))
    if not size or Path(path).suffix.lower() not in EXTENSIONS:
        return None
    from PIL import Image, ImageOps
    try:
        stat = os.stat(path)
        key = f"heic1:{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{size}"
        etag = hashlib.sha256(key.encode()).hexdigest()
        if request.if_none_match.contains_weak(etag):
            response = Response(status=304)
        else:
            if stat.st_size > MAX_BYTES:
                raise ValueError
            # Serialize full-frame decoding across web workers on the 2 GiB container.
            with open("/tmp/tamestorage-heic.lock", "ab") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                # The application's Obsidian image route registers pillow-heif.
                with Image.open(path, formats=["HEIF"]) as image:
                    if image.width * image.height > 52_000_000:
                        raise ValueError
                    image.thumbnail((size, size), Image.Resampling.LANCZOS)
                    ImageOps.exif_transpose(image, in_place=True)
                    rgb = image.convert("RGB")
                    rgb.info.clear()
                    output = io.BytesIO()
                    rgb.save(output, "JPEG", quality=87)
            response = Response(output.getvalue(), mimetype="image/jpeg")
        response.set_etag(etag)
        response.headers["Cache-Control"] = "private, no-cache"
        return response
    except (OSError, ValueError, RuntimeError, SyntaxError, Image.DecompressionBombError):
        return Response(
            '<svg xmlns="http://www.w3.org/2000/svg" width="480" height="180">'
            '<rect width="100%" height="100%" fill="#25282f"/>'
            '<text x="50%" y="52%" text-anchor="middle" fill="#edf0f5" '
            'font-family="sans-serif">HEIC preview unavailable</text></svg>',
            mimetype="image/svg+xml", headers={"Cache-Control": "no-store"})
