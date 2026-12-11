"""Audio playback on just_playback (miniaudio), as in Elysian Player.

A machine with no audio device must not stop the window opening, so an
initialisation failure is captured and shown instead of raised.
"""
from .logs import get as _get_logger

log = _get_logger("player")


class PlayerError(RuntimeError):
    pass


class Player:
    def __init__(self):
        self._backend = None
        self._path: str | None = None
        self._volume = 0.8
        self.error: str | None = None
        try:
            from just_playback import Playback

            self._backend = Playback()
            self._backend.set_volume(self._volume)
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            log.error("audio engine failed to start: %s", self.error)

    @property
    def available(self) -> bool:
        return self._backend is not None

    @property
    def path(self) -> str | None:
        return self._path

    @property
    def playing(self) -> bool:
        return bool(self._backend and self._backend.playing)

    @property
    def paused(self) -> bool:
        return bool(self._backend and self._backend.paused)

    @property
    def active(self) -> bool:
        return bool(self._backend and self._backend.active)

    @property
    def position(self) -> float:
        if not self._backend or not self._backend.active:
            return 0.0
        try:
            return float(self._backend.curr_pos)
        except Exception:
            return 0.0

    @property
    def duration(self) -> float:
        if not self._backend or self._path is None:
            return 0.0
        try:
            return float(self._backend.duration)
        except Exception:
            return 0.0

    def set_volume(self, volume: float) -> None:
        self._volume = min(1.0, max(0.0, float(volume)))
        if self._backend:
            self._backend.set_volume(self._volume)

    def play(self, path: str) -> None:
        """Load `path` and play it from the start."""
        if not self._backend:
            raise PlayerError(self.error or "no audio device")
        try:
            self._backend.load_file(path)
        except Exception as exc:
            self._path = None
            raise PlayerError(f"Could not open the audio: {exc}") from exc
        self._path = path
        self._backend.set_volume(self._volume)
        self._backend.play()

    def pause(self) -> None:
        if self._backend and self._backend.playing:
            self._backend.pause()

    def resume(self) -> None:
        if self._backend and self._backend.paused:
            self._backend.resume()

    def seek(self, seconds: float) -> None:
        if self._backend and self._backend.active:
            try:
                self._backend.seek(max(0.0, float(seconds)))
            except Exception:
                log.debug("seek failed", exc_info=True)

    def stop(self) -> None:
        if self._backend:
            try:
                self._backend.stop()
            except Exception:
                log.debug("stop() raised", exc_info=True)
