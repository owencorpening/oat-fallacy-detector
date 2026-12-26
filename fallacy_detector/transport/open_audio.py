import os

import av

from fallacy_detector.transport.base import SourceError


def open_audio(address: str, name: str, options: dict[str, str] | None = None):
    """An av container with sound in it. name is what an error message calls it: an address may hold a password."""
    try:
        container = av.open(address, options=options or {})
    except av.error.InvalidDataError:
        raise SourceError(f"can't read {name} as audio") from None
    except (av.error.FFmpegError, OSError) as e:
        raise SourceError(f"can't read {name}: {_reason(e)}") from None
    if not container.streams.audio:
        container.close()
        raise SourceError(f"there is no sound in {name}")
    return container


def _reason(e: OSError) -> str:
    reason = e.strerror or type(e).__name__
    if reason.startswith("Error number") and e.errno:  # FFmpeg doesn't know Windows' network errors; Windows does
        reason = os.strerror(e.errno)
    return reason
