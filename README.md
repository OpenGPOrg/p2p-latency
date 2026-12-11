# p2p-latency

Minimal P2P QUIC latency benchmark between two consumer nodes using [`iroh`](https://iroh.computer) (`iroh>=1.2.0`).

## Quick Start

Install dependencies on both machines with [`uv`](https://docs.astral.sh/uv/):

```bash
uv sync
```

### 1. Start the receiver (Machine A)

```bash
uv run bench_iroh.py listen
```

The receiver prints its `Endpoint ID`, `Home Relay`, `Direct Addrs`, `Endpoint Ticket`, and the exact command to run on the sender.

### 2. Run the benchmark (Machine B)

Paste the printed ticket into the sender:

```bash
uv run bench_iroh.py bench <ENDPOINT_TICKET>
```

Common options:

```bash
# Measure raw wire/QUIC propagation latency with a small 64-byte payload
uv run bench_iroh.py bench <ENDPOINT_TICKET> --bytes 64 -n 100

# Measure activation-sized echo latency (64 KiB, default)
uv run bench_iroh.py bench <ENDPOINT_TICKET> --size-kb 64 -n 100

# Localhost / offline LAN benchmark without n0 relay servers
uv run bench_iroh.py listen --no-relay
uv run bench_iroh.py bench <ENDPOINT_TICKET> --no-relay
```

Run `uv run bench_iroh.py --help`, `uv run bench_iroh.py listen --help`, or `uv run bench_iroh.py bench --help` for all flags.

## What Was Fixed & Engineering Decisions

The initial `bench_iroh.py` draft targeted an older/non-existent `iroh` Python API and had a severe hidden FFI performance bug plus several measurement flaws.

### 1. Updated to the `iroh==1.2.0` Python API

| Broken / Old API | `iroh 1.2.0` API Used Now | Why |
| --- | --- | --- |
| `iroh.Endpoint.bind()` | `iroh.Endpoint.bind(iroh.EndpointOptions(preset=..., alpns=...))` | `bind()` requires an `EndpointOptions` instance, and the receiver must register `alpns=[ALPN]` or the QUIC TLS handshake fails. |
| `NodeAddr` / `node_id()` / `to_json()` / `from_json()` | `EndpointAddr`, `EndpointId`, `EndpointTicket` | `NodeAddr` does not exist in `iroh 1.2.0`; `EndpointTicket` provides compact base32 serialization of ID + relay + direct addresses, with fallback to bare `EndpointId`. |
| `await endpoint.accept()` -> `await incoming.accept()` | `await endpoint.accept_next()` -> `await incoming.accept()` -> `await accepting.connect()` | `accept_next()` returns `Incoming`; `incoming.accept()` produces `Accepting`, and `accepting.connect()` completes the QUIC handshake. |
| `send, recv = await conn.open_bi()` / `accept_bi()` | `bi = await conn.open_bi()` (`bi.send()`, `bi.recv()`) | `open_bi()` / `accept_bi()` return a `BiStream` object rather than a tuple. |

### 2. Fixed the UniFFI `ctypes.memmove` Write Bottleneck

In `iroh==1.2.0`, the generated UniFFI helper `_UniffiRustBufferBuilder.write()` copies outgoing byte payloads in a pure-Python byte-by-byte loop (`self.rbuf.data[self.rbuf.len + i] = byte`).

Measured on this machine:
- **Unpatched**: writing 64 KiB took **19.35 ms** in Python CPU time per send, adding ~38 ms of fake latency to every echo round-trip (**40.61 ms** median 64 KiB loopback echo RTT).
- **Patched (`patch_uniffi_buffer_write`)**: replacing `_UniffiRustBufferBuilder.write` in-process with `ctypes.memmove` (while leaving `.venv` untouched) writes 1 MiB in **0.78 ms**, dropping 64 KiB loopback echo RTT to **~1.9 ms** median.

### 3. Path Inspection (`DIRECT` vs `RELAY`) & Active Hole-Punch Probing

Instead of a blind `asyncio.sleep(1.5)`, `bench_iroh.py` inspects `conn.paths()` (`PathSnapshot`) and sends periodic 64-byte echo probes (up to `--upgrade-timeout`, default `3.0s`) until `is_ip` becomes selected (`DIRECT`) or the timeout expires. If traffic remains on a relay, the report flags it clearly so relayed numbers are never mistaken for direct P2P latency.

### 4. Measurement Hygiene & Lifecycle Cleanup

- **Warmup hops (`--warmup`, default `5`)**: stabilizes QUIC congestion window (`cwnd`) and path state before recording timed iterations.
- **Strict timing boundary**: `time.perf_counter()` wraps only `open_bi()` -> `write_all()` -> `finish()` -> `read_to_end()`, excluding payload generation and verification.
- **Percentiles & summary**: linear-interpolated `p50`, `p95`, `p99`, plus `min`, `max`, `mean`, `stdev`, QUIC `conn.rtt()`, `lost_packets`, and effective 1-way throughput at `p50`.
- **Safe timeouts & shutdown**: `endpoint.online()` (`--relay-timeout`) and `endpoint.connect()` (`--connect-timeout`) are bounded, `--no-relay` uses `preset_minimal()` and skips `online()` (which otherwise waits indefinitely without relays), receiver connection tasks are tracked and cancelled cleanly, and `conn.close()` / `endpoint.close()` always run in `finally`.

### 5. Fresh Stream per Echo vs Reused Stream

Each echo opens a fresh bidirectional QUIC stream (`open_bi()`) rather than adding custom length-prefixed framing on a single long-lived stream. Loopback benchmarks after the `memmove` patch showed ~0.2–0.3 ms median difference (`1.14 ms` vs `0.81 ms` at 64 B; `1.88 ms` vs `1.68 ms` at 64 KiB), so keeping one stream per echo keeps the protocol simple without materially distorting internet RTTs.

## Interpreting Results

- **Path (`DIRECT` vs `RELAY`)**: check `Path (before)` and `Path (after)`. `DIRECT` means UDP hole punching succeeded and packets flow directly peer-to-peer; `RELAY` means packets traversed an n0 relay server.
- **QUIC path RTT**: the transport-layer smoothed RTT observed by `noq`/QUIC on the selected path (reported at integer millisecond granularity) — closest to single-packet wire propagation / TTFB latency.
- **Echo RTT (`p50`, `p95`, `p99`)**: full-message store-and-forward round-trip (**Time-to-Last-Byte / TTLB**), not Time-to-First-Byte. For symmetric links, `p50 / 2` estimates one-way transfer time for the tested payload size. Use `--bytes 64` to isolate baseline propagation latency from payload serialization/congestion-window effects.

### What Is Measured (TTLB vs. TTFB) & Why `64 KiB`

- **Store-and-forward full message (TTLB):** `echo_once()` times `open_bi()` → sending all bytes + `FIN` → the receiver buffering the entire payload via `read_to_end()` before echoing → the sender reading the final echoed byte + `FIN` (`128 KiB` total on the wire for the `64 KiB` default; payload generation and verification stay outside the timer).
- **Why `64 KiB` (`65,536 B`):** In LLM decode (`seq_len = 1`, `FP16`/`BF16`), a single hidden-state tensor is `8–16 KiB` (`hidden_dim = 4096–8192`), so small decode batches (`batch = 4–8`) or `FP32` / micro-batch activations land around `64 KiB` — and downstream layers must receive the full tensor before running compute. On the network, `64 KiB` spans `~46–55` UDP datagrams each way (larger than QUIC's `~12 KiB` initial `cwnd`), exposing congestion-window ramp-up, MTU fragmentation, burst loss, and relay throttling that tiny pings hide.

## Running Tests

Run the unit and loopback integration test suite (uses Python's stdlib `unittest`):

```bash
uv run python -m unittest discover -s tests -v
```

## Experiment Reports

Benchmark findings, topology analyses, and sanitized raw outputs live in [`reports/`](reports/README.md):

- [Summary of Key Findings & Charts](reports/SUMMARY.md)
- [Reports Index & PII Redaction Guide](reports/README.md)
- [Experiment 001: Local Wi-Fi (`DIRECT`) vs. Mobile Hotspot (`RELAY`)](reports/001-local-wifi-vs-mobile-hotspot.md)
- [Experiment 002: University Server — SoftEther VPN (`DIRECT` Overlay) vs. No VPN (`RELAY`)](reports/002-university-server-vpn-vs-no-vpn.md)
- [Report Template](reports/TEMPLATE.md)
