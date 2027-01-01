# Verification on 1 January 2027

13 unittest methods passed on CPython 3.12.16 using an installed wheel
in a fresh virtual environment with isolated imports. All 13 also passed
from source on CPython 3.13.5. The packaged CLI was invoked outside the
source directory. Its example exit codes and rejection of invalid input
were checked. See tests/test_cli.py for the automated cases.

The suite enumerates 256 four-part combinations of clear, detect, block
and evaluation-error outcomes. It also covers all 20 orderings of two
tracks with three ordered responses each, 120 seeded mixed sessions checked
against a whole-turn oracle, delayed vetoes, invalid ranges, mixed character
widths, queue draining, missing closes and fixture substitution.

There was no live connection. Stage against the service version you deploy
and test cancellation and backpressure in the host transport. In particular,
verify the assumptions around turn boundaries and per-track ordering.

## Repeat locally

From the extracted directory on Linux, using the included wheel, run

```sh
(cd dist && sha256sum -c SHA256SUMS)
python3 -m venv .check
.check/bin/python -I -m pip install --no-index --no-deps dist/*.whl
.check/bin/python -I -m unittest discover -s tests -v
```

The workflow YAML was parsed locally. GitHub-hosted automation, Python
3.11, third-party security review and operation at production load were
not verified. No external account, network service or API key is needed
to reproduce the local tests. The wheel digest is an integrity check.
Authenticate the release through a trusted channel before deployment.

Wheel SHA-256

```
3d9374c3c0676e448c6280b3ebba9bad849a86602f6b3105f40cfed9afb199e4
```
