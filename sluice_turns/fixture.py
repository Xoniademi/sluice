"""Project accepted frames onto the fields needed for deterministic gate replay."""
import io
import json

from ._input import require


class Fixture:
    """Use only after Gate validation. Shape and outcomes remain sensitive."""

    def __init__(self):
        self.buffer = io.BytesIO()
        self._tracks = {}
        self._ids = {}

    def record(self, event):
        direction, f = next(iter(event.items()))
        kind = f["type"]
        out = {"type": kind}
        if kind == "start":
            self._tracks = {track["id"]: f"t{i}" for i, track in enumerate(f["tracks"])}
            out.update(session_id="test", user_id="test", app_id="test", tracks=[
                dict(id=self._tracks[t["id"]], message_type=t["message_type"])
                for t in f["tracks"]])
        elif kind == "ready":
            out.update(session_id="test")
        elif kind == "closed":
            out.update(reason="client_stop", evaluations=f["evaluations"])
        elif kind != "stop":
            out.update(track=self._tracks[f["track"]])
            if kind == "text":
                # Preserve the two coordinate systems and unchecked whitespace.
                out["text"] = "".join(" " if ch in " \t\n\r" else
                                      "X" if ord(ch) < 65536 else "🟦" for ch in f["text"])
                out["turn_end"] = f.get("turn_end", False)
            elif kind in ("verdict", "error"):
                out["range_chars"] = {k: f["range_chars"][k] for k in ("start", "end")}
                if kind == "error":
                    out.update(code="evaluation_failed", fatal=False)
                else:
                    number = self._ids.setdefault(f["correlation_id"], len(self._ids))
                    out.update(action=f["action"], billed=f["billed"], correlation_id=f"v{number}",
                               detections=[{"type":"sample","score":1}] if f["detections"] else [])
        line = json.dumps({direction: out}, ensure_ascii=False, separators=(",", ":")).encode()+b"\n"
        require(len(line) <= 131072 and self.buffer.tell() + len(line) <= 64 << 20, "limit")
        self.buffer.write(line)
