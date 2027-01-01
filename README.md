# Sluice

A turn-sized gate for a stream. By Xoniademi · MIT · Python 3.11+

Suppose the first verdict clears `Plan 🐇`. The next two characters arrive.
The new verdict says BLOCK. It covers those two characters, yet the reason
could be somewhere in the six you've already displayed.

The undo button on a socket has always been disappointing.

Sluice holds each turn until it ends and all its text has an answer. It can
also replay a capture and measure what a range-by-range client would have
let through before a veto. No model calls. No login.

## Run the example

From this directory, with a local Python interpreter, run

```sh
python3 -m unittest discover -s tests -v
python3 -m sluice_turns < examples/late.jsonl
```

The example exits **3** on purpose. One blocked turn, two billed checks, six
previously cleared code points. The number six says how much material was at
risk. It tells you nothing about which characters triggered the policy.

For the installed command, use a virtual environment.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/sluice-turns --help
```

## A regression test a colleague can run

Record one connection as UTF-8 JSON Lines. Wrap each successful client write
in `{"send":FRAME}` and each authenticated server read in `{"receive":FRAME}`.
Preserve their order. Keep handshake headers out of the recording. Follow
[the protocol](https://docs.alice.io/api/evaluate-text-stream) and the
[synthetic session](examples/late.jsonl).

```sh
umask 077
python3 -m sluice_turns --fixture < examples/late.jsonl > shape.jsonl
python3 -m sluice_turns < shape.jsonl
```

Both commands exit 3 here. The exporter rebuilds frames from an allowlist,
replaces identifiers, drops metadata and policy details, preserves whitespace
classes used by the gate and replaces non-BMP characters with a double-unit
stand-in. It replays the result before emitting anything. Both replays must
agree on the aggregate report. Review fixtures before sharing. Lengths,
positions, roles, order, billing and outcomes survive. This is **not anonymity**.
A fixture exercises this gate. Never resubmit one for semantic classification.

For each withheld turn let p be the number of characters covered before the
first objection. A client holding back the last k checked characters would
have shown max(0, p − k), assuming it stops on the first objection and releases
nothing else early. The report sums this over turns for k = 0, 16, 64, 256.
The largest p is the shortest tail that would have sufficed on this recording.
It offers no bound for tomorrow's traffic.

Exit 0 means clean close and all turns allowed. Exit 3 means a complete
recording with at least one withheld turn. Exit 2 means invalid, unsupported,
over budget or incomplete. Replays cap input at 64 MiB, 250,000 events and
128 KiB per line. Default output contains aggregate counters only.

## Use in a gateway

```python
from sluice_turns import Gate

def replay_events(events, publish_response):
    gate = Gate()
    try:
        for direction, frame in events:
            if direction == "send":
                decisions = gate.send(frame)
            elif direction == "receive":
                decisions = gate.receive(frame)
            else:
                raise ValueError("unknown direction")
            for d in decisions:
                if d.track == "agent" and d.status == "allow":
                    publish_response(d.number, d.text)
        return gate.finish()
    finally:
        gate.abort()
```

Use your authenticated transport. Have one owner serialise each successful
write with its call to `send`, and each read with `receive`. Consume the
returned list on **both** paths. A write can close an already checked turn.
Apply backpressure before writing. Abort on disconnect, cancellation, failed
write, malformed frame, unknown control message or timeout. Do not retry a
partially published session as a fresh turn. Keep output sinks idempotent
using a connection identifier and decision number.

Each Decision contains number, track, text, status, characters, prior_clear
and billed. Only allow carries text. A detection or DETECT gives review,
BLOCK gives block, and a ranged evaluation failure gives error. Error takes
precedence over block, which takes precedence over review. Other errors poison
the gate. A later failure cannot recall an earlier turn. If the application
requires whole-session approval, stage all decisions until finish succeeds.
This component neither authorises tool execution nor decides whether the
conversation may continue after a block.

## Boundaries worth testing

- One gate per connection, up to four declared tracks. Answers must be ordered
  per track. Sluice checks contiguous ranges, turn identity and billed totals.
  It drains in input order, so a slow writer can delay another writer.
- Switching writers closes the previous turn. Flush never closes it. The API
  counts ranges by code point and caps turns at 10,240 UTF-16 units. Supply
  explicit boundaries at or before the cap. A frame crossing it is rejected.
  A local turn at the exact cap waits for a boundary. Never silently split a
  single decision into several approvals.
- Only ASCII space, tab, CR and LF are accepted in unbilled verdicts. Other
  whitespace can cause a conservative rejection. Require ready before answers
  and a normal client_stop close after stop. Reconnects need a new gate.
- At most 128 outstanding turns, 100,000 turns per connection and 256
  characters per correlation ID. Bound decoded frame size in the transport
  to the service limit. The library validates release-relevant fields. It
  assumes the server enforces authentication, policy and start settings.
- The price of turn-level assurance is turn-level latency. A classifier miss
  remains a miss. If the UI already buffers complete messages, start with
  replay and measure whether another barrier adds value.

[Deployment and rollback](OPERATIONS.md) · [Security](SECURITY.md).
Contributions are easiest to review with a small synthetic trace, the expected
exit status and the order of decisions. Include one emoji. It earns its keep.
