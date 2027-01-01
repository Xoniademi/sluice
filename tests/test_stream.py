import io
import itertools
import json
import unittest
from pathlib import Path

from sluice_turns import Gate
from sluice_turns.__main__ import replay


def start():
    gate = Gate()
    gate.send(dict(type="start", session_id="s",
                   tracks=[dict(id=t, message_type="response") for t in "ab"]))
    gate.receive(dict(type="ready", session_id="s"))
    return gate


def part(t, s, end=False):
    return dict(type="text", track=t, text=s, turn_end=end)


def answer(t="a", i=0, j=1, action="", key="a1", billed=True):
    return dict(type="verdict", track=t, range_chars=dict(start=i, end=j),
                action=action, correlation_id=key, detections=[], billed=billed)


class TestStream(unittest.TestCase):
    def test_no_partial_release(self):
        for steps in itertools.product(("", "BLOCK", "DETECT", "error"), repeat=4):
            gate = start()
            for i, (c, action) in enumerate(zip("🦉é!", steps)):
                self.assertFalse(gate.send(part("a", c)))
                self.assertFalse(gate.send(dict(type="flush", track="a")))
                frame = answer("a", i, i + 1, action)
                if action == "error":
                    frame = dict(type="error", track="a", code="evaluation_failed",
                                 fatal=False, range_chars=frame["range_chars"])
                self.assertFalse(gate.receive(frame))
            t, = gate.send(dict(type="stop"))
            self.assertEqual(t.text, None if any(steps) else "🦉é!")
            self.assertEqual(t.prior_clear, next((i for i, a in enumerate(steps) if a), 0))
            self.assertNotIn("🦉", repr(t))
            count = 4 - steps.count("error")
            gate.receive(dict(type="closed", evaluations=count, reason="client_stop"))
            self.assertEqual(gate.finish(), count)

    def test_track_permutations(self):
        for order in set(itertools.permutations("aaabbb")):
            gate = start()
            for i, track in enumerate("ababab"):
                gate.send(part(track, str(i), True))
            seen = {"a": 0, "b": 0}
            out = []
            for track in order:
                seen[track] += 1
                out.extend(gate.receive(answer(track, key=track+str(seen[track]))))
            self.assertEqual([d.text for d in out], list("012345"))

    def test_sealed_behind_slow_track(self):
        gate = start()
        gate.send(part("a", "x"))
        gate.send(part("b", "z"))
        gate.receive(answer("b", key="b1"))
        gate.send(dict(type="turn_end", track="b"))
        gate.send(part("b", "q", True))
        self.assertFalse(gate.receive(answer("b", key="b2")))
        self.assertEqual([x.text for x in gate.receive(answer())], ["x", "z", "q"])

    def test_boundaries(self):
        gate = start()
        gate.send(part("a", "🦉"*5120, True))
        self.assertEqual(gate.receive(answer(j=5120))[0].characters, 5120)
        gate.send(part("a", "x"*10239))
        with self.assertRaises(ValueError):
            gate.send(part("a", "🦉"))

    def test_unsafe_billing(self):
        gate = start()
        gate.send(part("a", "a", True))
        with self.assertRaises(ValueError):
            gate.receive(answer(billed=False))
        gate = start()
        gate.send(part("a", " ", True))
        self.assertEqual(gate.receive(answer(billed=False))[0].text, " ")

    def test_bad_frames_poison(self):
        for frame in (answer(i=True), answer(j=2), answer(i=1), answer(action="ok"),
                      answer(billed=1), {}, [], {"type": "going_away"},
                      dict(type="closed", evaluations=0, reason="client_stop")):
            gate = start()
            gate.send(part("a", "x", True))
            with self.assertRaises(ValueError):
                gate.receive(frame)
            with self.assertRaises(ValueError):
                gate.receive(answer())

    def test_correlation(self):
        for end in (True, False):
            gate = start()
            gate.send(part("a", "x", end))
            gate.receive(answer())
            gate.send(part("a", "y", True))
            with self.assertRaises(ValueError):
                gate.receive(answer() if end else answer(i=1, j=2, key="new"))

    def test_nonempty_detections_hold(self):
        gate = start()
        gate.send(part("a", "z", True))
        self.assertIsNone(gate.receive(dict(answer(), detections=[{}]))[0].text)

    def test_replay(self):
        raw = Path("examples/late.jsonl").read_bytes()
        self.assertEqual(replay(io.BytesIO(raw))["minimum_observed_holdback"], 6)
        for bad in (raw.replace(b'"evaluations":2', b'"evaluations":1'),
                    raw[:raw.rfind(b'{"receive":')], b'{"x":1,"x":2}', b'', b'NaN'):
            with self.assertRaises(ValueError):
                replay(io.BytesIO(bad))

    def test_fixture_whitelist(self):
        from sluice_turns.fixture import Fixture
        lines = Path("examples/late.jsonl").read_text().splitlines()
        events = [json.loads(line) for line in lines]
        for event in events:
            f = next(iter(event.values()))
            f["custom_fields"] = ["PRIVATE"]
            if "range_chars" in f:
                f["range_chars"]["unknown"] = "PRIVATE"
            if f.get("detections"):
                f["detections"][0]["type"] = "PRIVATE"
        source = io.BytesIO(b"".join(json.dumps(e).encode()+b"\n" for e in events))
        fixture = Fixture()
        result = replay(source, fixture)
        data = fixture.buffer.getvalue()
        for term in (b"PRIVATE", b"Plan", b"one", b"demo"):
            self.assertNotIn(term, data)
        self.assertIn("🟦".encode(), data)
        self.assertEqual(result, replay(io.BytesIO(data)))

    def test_random_interleavings_against_whole_turn_oracle(self):
        import random
        rng = random.Random(947)
        for _ in range(120):
            gate = start()
            pending = {"a": [], "b": []}
            expected, output = [], []
            bills = 0

            def drain_one():
                available = [k for k, v in pending.items() if v]
                if available:
                    t = rng.choice(available)
                    output.extend(gate.receive(pending[t].pop(0)))

            for i in range(12):
                t = rng.choice("ab")
                parts = rng.choices(["a", "🐇", "ef", "é", "?!"], k=rng.randint(1,5))
                objection = rng.choice([None, None, rng.randrange(len(parts))])
                expected.append((i+1, t, "".join(parts) if objection is None else None))
                offset = 0
                for j, part_text in enumerate(parts):
                    if rng.getrandbits(1):
                        drain_one()
                    output.extend(gate.send(part(t, part_text, j == len(parts)-1)))
                    status = "BLOCK" if j == objection else ""
                    pending[t].append(answer(t, offset, offset+len(part_text), status, str(i)))
                    bills += 1
                    offset += len(part_text)
                    if rng.getrandbits(1):
                        drain_one()
            output.extend(gate.send({"type":"stop"}))
            while any(pending.values()):
                drain_one()
            gate.receive(dict(type="closed", evaluations=bills, reason="client_stop"))
            self.assertEqual(gate.finish(), bills)
            self.assertEqual([(x.number, x.track, x.text) for x in output], expected)
