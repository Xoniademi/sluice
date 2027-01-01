"""Replay a single bidirectional session without printing its text."""
import argparse
import json
import sys

from . import Gate
from .fixture import Fixture
from ._input import decode, require


def replay(stream, fixture=None):
    gate = Gate()
    totals = dict(allow=0, review=0, block=0, error=0)
    prior = billed = size = 0
    lags = (0, 16, 64, 256)
    exposure = {k: 0 for k in lags}
    for n in range(1, 250002):
        line = stream.readline(131073)
        if not line:
            break
        size += len(line)
        require(n <= 250000 and len(line) <= 131072 and size <= 64 << 20, "limit")
        event = decode(line)
        require(type(event) is dict and set(event) in ({"send"}, {"receive"}), "bad event")
        turns = gate.send(event["send"]) if "send" in event else gate.receive(event["receive"])
        if fixture is not None:
            fixture.record(event)
        for t in turns:
            totals[t.status] += 1
            billed += t.billed
            prior = max(prior, t.prior_clear)
            for k in lags:
                exposure[k] += max(0, t.prior_clear - k)
    require(gate.finish() == billed, "unreconciled billing")
    return dict(turns=totals, billed=billed, prefix_at_risk_by_holdback=exposure,
                minimum_observed_holdback=prior)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fixture", action="store_true", help="write a shape-only replay instead")
    fixture = Fixture() if p.parse_args().fixture else None
    try:
        report = replay(sys.stdin.buffer, fixture)
        if fixture is not None:
            fixture.buffer.seek(0)
            require(report == replay(fixture.buffer), "replay mismatch")
    except (ValueError, RecursionError, OSError):
        print("Rejected or incomplete session", file=sys.stderr)
        return 2
    if fixture is None:
        print(json.dumps(report, sort_keys=True))
    else:
        sys.stdout.buffer.write(fixture.buffer.getbuffer())
    return 3 if any(report["turns"][s] for s in ("review", "block", "error")) else 0


if __name__ == "__main__":
    sys.exit(main())
