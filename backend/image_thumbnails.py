"""Small derived image previews in the ship's existing thumbnail cache."""
import hashlib
import os
import threading
from pathlib import Path
from PIL import Image, ImageOps
import storage_resolver as storage

_lock = threading.Lock()
_PREVIEW_VERSION = "2"


def preview(source):
    source = Path(source)
    stat = source.stat()
    # Include the renderer version so old previews (including RGB conversions
    # that turned transparent pixels black) are regenerated automatically.
    key = hashlib.sha256((_PREVIEW_VERSION + ':' + str(source) + ':' + str(stat.st_mtime_ns) + ':' + str(stat.st_size)).encode()).hexdigest()
    root = storage.resolve('video_thumbnails', writing=True)
    target = storage.child(root, 'images/' + key + '.jpg', writing=True)
    with _lock:
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix('.partial')
            try:
                with Image.open(source) as image:
                    image = ImageOps.exif_transpose(image)
                    image.thumbnail((480, 320))
                    if image.mode in ("RGBA", "LA") or "transparency" in image.info:
                        rgba = image.convert("RGBA")
                        matte = Image.new("RGB", rgba.size, "white")
                        matte.paste(rgba, mask=rgba.getchannel("A"))
                        image = matte
                    else:
                        image = image.convert("RGB")
                    image.save(partial, format='JPEG', quality=78)
                os.replace(partial, target)
            finally:
                partial.unlink(missing_ok=True)
    return target
