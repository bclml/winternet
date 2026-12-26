# Reference

A small Python version of the protocol, written to be read and to check other programs against. Don't run a real network on it.

| File | What it is |
|---|---|
| `winternet.py` | Keys, notices and joining, from [Joining](../JOINING.md) |
| `relay.py` | How a relay chooses a path, from [Relaying](../RELAY.md) |
| `test-values.json` | Made-up keys and every message of one join. Your program should produce or accept the same bytes |
| `try_tower.py` | Joins a tower program written by someone else |

```sh
pip install cryptography
python test_joining.py
python test_relay.py
```

The bytes have been checked against a separate C++ version, the [HopCell core](https://github.com/bclml/hopcell/tree/main/core): the Python radio joins the C++ tower, gets banned, and is let back in.
