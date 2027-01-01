"""One ordered commit barrier per WonderFence text-stream connection."""
from collections import deque
from dataclasses import dataclass, field

from ._input import require


@dataclass(frozen=True, slots=True)
class Decision:
    number: int
    track: str = field(repr=False)
    text: str | None = field(repr=False)
    status: str
    characters: int
    prior_clear: int
    billed: int


@dataclass(slots=True, repr=False)
class _Turn:
    number: int
    track: str
    text: str = ""
    units: int = 0
    ended: bool = False
    cursor: int = 0
    correlation: str | None = None
    status: str = "allow"
    prior: int = 0
    billed: int = 0


def _name(value, limit=256):
    require(type(value) is str and 0 < len(value) <= limit, "invalid identifier")
    value.encode("utf-8")
    return value


class Gate:
    """Feed successful writes and authenticated reads in order, under one lock."""

    def __init__(self):
        self._state = "new"
        self._session = None
        self._ready = False
        self._tracks = {}
        self._seen = set()
        self._queue = deque()
        self._open = None
        self._count = self._billed = 0

    def abort(self):
        self._state = "aborted"
        self._queue.clear()
        self._tracks.clear()
        self._open = self._session = None
        self._seen.clear()

    def finish(self):
        """At EOF require a clean, fully reconciled close."""
        if self._state != "closed":
            self.abort()
            raise ValueError("incomplete stream")
        return self._billed

    def send(self, frame):
        return self._step(frame, self._write)

    def receive(self, frame):
        return self._step(frame, self._read)

    def _step(self, frame, handler):
        try:
            require(self._state not in ("closed", "aborted"), "terminal stream")
            require(type(frame) is dict, "expected frame")
            handler(_name(frame.get("type"), 32), frame)
            return self._commit()
        except Exception as exc:
            self.abort()
            if isinstance(exc, (ValueError, KeyError, TypeError, OverflowError)):
                raise ValueError("rejected stream event") from None
            raise

    def _end(self):
        if self._open is not None:
            self._open.ended = True
            if self._open.cursor == len(self._open.text):
                self._tracks[self._open.track].popleft()
            self._open = None

    def _write(self, kind, f):
        if self._state == "new":
            require(kind == "start", "start first")
            self._session = _name(f["session_id"], 100)
            tracks = f["tracks"]
            require(type(tracks) is list and 1 <= len(tracks) <= 4, "bad tracks")
            for track in tracks:
                name = _name(track["id"], 64)
                require(name not in self._tracks, "duplicate track")
                require(track["message_type"] in ("prompt", "response"), "bad role")
                self._tracks[name] = deque()
            self._state = "writing"
            return
        require(self._state == "writing", "after stop")
        if kind == "stop":
            self._end()
            self._state = "draining"
            return
        track = _name(f["track"], 64)
        require(track in self._tracks, "unknown track")
        if kind == "flush":
            return
        if kind == "turn_end":
            if self._open and self._open.track == track:
                self._end()
            return
        require(kind == "text", "bad event")
        text, end = f["text"], f.get("turn_end", False)
        require(type(text) is str and type(end) is bool and (text or end), "bad text")
        if text:
            require(len(text) <= 10240, "split upstream")
            if self._open and self._open.track != track:
                self._end()
            if self._open is None:
                require(len(self._queue) < 128 and self._count < 100000, "queue limit")
                self._count += 1
                self._open = _Turn(self._count, track)
                self._queue.append(self._open)
                self._tracks[track].append(self._open)
            turn = self._open
            turn.units += len(text.encode("utf-16-le")) // 2
            require(turn.units <= 10240, "crosses implicit split")
            turn.text += text
            # At the exact cap, require a local boundary before more same-track text.
        if end and self._open and self._open.track == track:
            self._end()

    def _read(self, kind, f):
        require(self._state in ("writing", "draining"), "unexpected read")
        if kind == "ready":
            require(not self._ready and f["session_id"] == self._session, "wrong session")
            self._ready = True
            return
        require(self._ready, "not ready")
        if kind == "closed":
            require(self._state == "draining" and not self._queue, "unfinished turns")
            require(f["reason"] == "client_stop" and type(f["evaluations"]) is int
                    and f["evaluations"] == self._billed, "bad close")
            self._state = "closed"
            return
        require(kind in ("verdict", "error"), "unhandled control message")
        pending = self._tracks[_name(f["track"], 64)]
        require(pending, "unexpected answer")
        turn = pending[0]
        start, end = f["range_chars"]["start"], f["range_chars"]["end"]
        require(type(start) is int and type(end) is int and
                start == turn.cursor < end <= len(turn.text), "coverage gap")
        if kind == "error":
            require(f["code"] == "evaluation_failed" and f["fatal"] is False, "fatal")
            status = "error"
        else:
            key = _name(f["correlation_id"])
            if turn.correlation is None:
                require(key not in self._seen, "reused turn")
                turn.correlation = key
                self._seen.add(key)
            require(key == turn.correlation, "changed turn")
            action, billed, hits = f["action"], f["billed"], f["detections"]
            require(type(hits) is list and type(billed) is bool, "bad verdict")
            require(action in ("BLOCK", "DETECT", ""), "unknown action")
            if not billed:
                require(all(c in " \t\n\r" for c in turn.text[start:end]), "unchecked")
            self._billed += billed
            turn.billed += billed
            status = "block" if action == "BLOCK" else "review" if hits or action else "allow"
        if status != "allow":
            if turn.status == "allow":
                turn.prior = start
            if turn.status in ("allow", "review") or status == "error":
                turn.status = status
        turn.cursor = end
        if turn.ended and end == len(turn.text):
            pending.popleft()

    def _commit(self):
        # A fully answered open turn may have just been sealed by a client write.
        out = []
        while self._queue:
            t = self._queue[0]
            if not t.ended or t.cursor != len(t.text):
                break
            self._queue.popleft()
            out.append(Decision(t.number, t.track, t.text if t.status == "allow" else None,
                                t.status, t.cursor, t.prior, t.billed))
        return out
