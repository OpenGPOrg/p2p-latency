# Experiment 001: Local Wi-Fi (`DIRECT`) vs. Mobile Hotspot (`RELAY`)

## 1. Metadata

| Field | Value |
| --- | --- |
| **Experiment ID** | `001` |
| **Date** | `2026-12-10` |
| **Tool & Runtime** | [`bench_iroh.py`](../bench_iroh.py) (`iroh==1.2.0`, Python `3.12`, `uv`) |
| **Network Topologies** | Run 1: Both peers on same local Wi-Fi AP<br>Run 2: One peer on home Wi-Fi, one peer on mobile cellular hotspot |
| **Payload & Hops** | `64 KiB` (`65,536 B`) × `100` timed echo iterations (`warmup=5`) |
| **Upgrade Timeout** | `3.0 s` (`DEFAULT_UPGRADE_TIMEOUT_S`) |
| **ALPN** | `inference-activation-bench/0` |

## 2. Executive Summary

Two consumer laptops were benchmarked over `iroh` (`preset_n0`) sending `64 KiB` bidirectional QUIC echo payloads. The contrast between a direct UDP path and a relayed cellular path is stark:

- **Same local Wi-Fi (`DIRECT`):** `iroh` upgraded from initial signaling to a direct LAN UDP path in `357 ms`. Median (`p50`) echo RTT was **`35.58 ms`** (~`17.79 ms` estimated one-way), settling to **`31.4–32.5 ms`** once QUIC congestion control finished ramping up.
- **Wi-Fi ↔ Mobile Hotspot (`RELAY`):** Double NAT + carrier CGNAT prevented UDP hole punching within the `3.0 s` probing window (and throughout the entire ~106 s run). Traffic remained on `iroh`'s public Asia-Pacific (`aps1-1`, Singapore) relay, inflating `p50` echo RTT to **`1044.22 ms`** (~`522.11 ms` estimated one-way) — roughly **~29× higher latency** and **~29× lower effective throughput** (`1.00 Mbps` vs. `29.47 Mbps`).

| Metric | Run 1: Same Local Wi-Fi | Run 2: Wi-Fi ↔ Mobile Hotspot | Ratio (Run 2 / Run 1) |
| --- | --- | --- | --- |
| **Selected Path** | `DIRECT (192.168.1.x:<PORT>)` | `RELAY (https://aps1-1.relay.n0.iroh.link./)` | Direct vs. Relay |
| **Path Upgrade Check** | `357 ms` | `3001 ms` (timed out waiting for `DIRECT`) | — |
| **Connect Time** | `268.37 ms` | `177.12 ms` | `0.66×` |
| **QUIC Path RTT** | `11 ms` | `413 ms` | `37.5×` |
| **Lost Packets** | `0` | `0` | — |
| **Echo RTT (min)** | `28.71 ms` | `897.72 ms` | `31.3×` |
| **Echo RTT (p50)** | `35.58 ms` | `1044.22 ms` | `29.3×` |
| **Echo RTT (p95)** | `91.11 ms` | `1283.77 ms` | `14.1×` |
| **Echo RTT (p99)** | `99.09 ms` | `1435.25 ms` | `14.5×` |
| **Echo RTT (max)** | `132.46 ms` | `1543.88 ms` | `11.7×` |
| **Echo RTT (mean ± stdev)** | `44.13 ± 20.26 ms` | `1063.99 ± 115.75 ms` | `24.1×` |
| **Est. 1-Way Hop (p50 / 2)** | `17.79 ms` | `522.11 ms` | `29.3×` |
| **Effective 1-Way (at p50)** | `3.51 MiB/s` (`29.47 Mbps`) | `0.12 MiB/s` (`1.00 Mbps`) | `0.034×` |

## 3. Objective & Experimental Setup

### Objective

Measure baseline end-to-end application echo latency and path selection behavior between two consumer machines across:
1. A best-case local wireless LAN environment (`Run 1`), and
2. A cross-network consumer NAT environment pairing home Wi-Fi with a smartphone cellular hotspot (`Run 2`).

### Nodes & Commands

- **Receiver (`listen`):** Linux laptop running `uv run bench_iroh.py listen`.
- **Sender (`bench`):** macOS laptop running `uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>`.
- **Default parameters used:** `--size-kb 64` (`65,536` random bytes generated once per run), `-n 100` timed hops, `--warmup 5` untimed warmup hops, `--upgrade-timeout 3.0`, and `n0` relays + discovery enabled (`preset_n0()`).

## 4. Methodology & How `iroh` Connections Work

To interpret these results without reading the source code, here is how [`bench_iroh.py`](../bench_iroh.py) establishes connections and measures latency:

### 4.1 Discovery, Relay Signaling, and Hole Punching

1. **Endpoint Binding (`preset_n0`):** Both peers bind an `iroh.Endpoint` using the `n0` production preset. Each endpoint discovers its local LAN/IPv6 socket addresses, contacts its nearest `n0` home relay (`https://aps1-1.relay.n0.iroh.link./`), and waits for `endpoint.online()`.
2. **Ticket Exchange:** The receiver packages its `EndpointId`, home relay URL, and discovered direct socket addresses into an `EndpointTicket` string passed to the sender.
3. **Initial QUIC Handshake:** Calling `endpoint.connect(remote_addr, ALPN)` immediately dials the peer over **both** the relay and any candidate direct addresses in parallel. Because a relay connection already exists and avoids NAT traversal delays, the initial TLS 1.3 / QUIC handshake typically completes quickly (hence `Connect time` was only `268.37 ms` in Run 1 and `177.12 ms` in Run 2).
4. **Active Direct-Path Probing (`wait_for_direct_path`):** After `connect()`, the sender polls `conn.paths()` every `0.1 s` for up to `3.0 s`, sending a `64 B` echo probe every `0.5 s` so bidirectional UDP traffic triggers NAT hole punching / local path validation. It stops polling as soon as a `DIRECT` (`is_ip == True`) path is selected, or after `3.0 s` if traffic remains on `RELAY`.

```text
Run 1 — Same Local Wi-Fi (UDP hole punch / local address validated in 357 ms)

  [macOS Sender] <─── UDP over LAN (192.168.1.x:<PORT>) ───> [Wi-Fi AP] <───> [Linux Receiver]
         (Initial connect via relay/LAN in 268 ms; upgraded to DIRECT path at 357 ms)


Run 2 — Wi-Fi ↔ Mobile Hotspot (Hole punch blocked by Symmetric CGNAT)

  [macOS Sender] ──> [Home Wi-Fi / ISP] ──┐
                                          ▼
                            [aps1-1.relay.n0.iroh.link]  (HTTPS/TCP Relay in Singapore)
                                          ▲
  [Linux Receiver] ──> [Phone Hotspot NAT] ──> [Carrier CGNAT] ──┘
         (Remained on RELAY across the 3.0 s upgrade check and all 105 echo hops)
```

### 4.2 Echo Measurement & UniFFI Write Patch

- **Per-hop measurement (`echo_once`):** Each iteration opens a fresh bidirectional QUIC stream (`conn.open_bi()`), writes the `65,536 B` payload (`write_all` + `finish`), reads the full echoed response (`read_to_end`), and times only that round-trip with `time.perf_counter()`. Payload generation (`os.urandom`) and byte-for-byte integrity verification happen outside the timed region.
- **Native-speed FFI buffer copy (`patch_uniffi_buffer_write`):** `iroh==1.2.0`'s generated Python UniFFI wrapper copies outgoing bytes in a pure-Python `for` loop (`~19.35 ms` per `64 KiB` write). `bench_iroh.py` patches `_UniffiRustBufferBuilder.write` in-process with `ctypes.memmove` (`~0.78 ms` per `1 MiB`), so the latencies below reflect real QUIC and network behavior rather than Python FFI overhead.
- **Path verification:** `conn.paths()` is sampled both immediately before (`Path (before)`) and immediately after (`Path (after)`) the 100 timed iterations, ensuring mid-run path switches would be caught.

## 5. Analysis & Findings

### 5.1 Run 1: Both Peers on the Same Local Wi-Fi (`DIRECT`)

- **Direct P2P upgrade succeeded cleanly:** `Initial path: DIRECT (192.168.1.x:<PORT>) [checked in 357 ms]`. Both `Path (before)` and `Path (after)` confirmed direct LAN IPv4 delivery with `0` lost packets.
- **Why `Echo RTT (p50) = 35.58 ms` is ~3× higher than `QUIC path RTT = 11 ms`:**
  1. **Single-packet RTT vs. 64 KiB bulk transfer:** `QUIC path RTT` (`11 ms`) measures a single QUIC packet exchange across the Wi-Fi AP (`Sender → AP → Receiver → AP → Sender`). Transferring `64 KiB` requires ~46–55 UDP datagrams (~1,200–1,452 B MTU each) in **both** directions over shared half-duplex Wi-Fi airtime.
  2. **QUIC slow-start (`cwnd` ramp-up) across early iterations:** Look at the progress checkpoints:
     - Hop 20: **`51.88 ms`**
     - Hop 40: **`38.54 ms`**
     - Hop 60: **`32.54 ms`**
     - Hop 80: **`32.54 ms`**
     - Hop 100: **`31.40 ms`**
     QUIC begins with a small initial congestion window (`~12 KB`), so sending `64 KiB` initially takes multiple round-trips per direction (`~3–4 × 11 ms`) until `cwnd` opens enough to fit the entire `64 KiB` burst in one flight. Five warmup hops (`warmup=5`) were not enough to finish `cwnd` growth, which pulled `mean` (`44.13 ms`) above `p50` (`35.58 ms`).
  3. **Consumer Wi-Fi tail jitter:** `p95` (`91.11 ms`), `p99` (`99.09 ms`), and `max` (`132.46 ms`) with `stdev = 20.26 ms` reflect normal Wi-Fi contention (CSMA/CA airtime sharing, AP buffering, and periodic macOS background Wi-Fi/AWDL scans).
- **Steady-state takeaway:** Once warmed up (`hops 60–100`), local Wi-Fi `64 KiB` echo RTT stabilizes at **`~31–32 ms` (`~15–16 ms` one-way)**.

### 5.2 Run 2: Home Wi-Fi ↔ Mobile Hotspot (`RELAY`)

- **UDP hole punching failed:** After `3001 ms` of active probing, `conn.paths()` remained on `RELAY (https://aps1-1.relay.n0.iroh.link./)`, and stayed relayed through all 100 timed iterations.
- **Root cause of relay lock-in:** Tethering through a smartphone hotspot puts the tethered node behind **double NAT** (laptop → phone NAT → mobile carrier CGNAT). Cellular CGNAT gateways typically enforce **Symmetric NAT** (randomizing external UDP source ports per destination IP/port), which defeats standard UDP hole punching when the peer is also behind residential NAT without a publicly reachable UDP port or IPv6 path.
- **Why `Echo RTT (p50) = 1044.22 ms` is ~29× worse than Run 1:**
  1. **Geographic relay detour + cellular/TCP bufferbloat (`QUIC path RTT = 413 ms`):** Instead of travelling locally, every packet traversed `Home ISP ↔ aps1-1 (Singapore) ↔ Cellular Carrier ↔ Phone Hotspot`. Notice that the idle handshake completed in `177.12 ms`, yet under `64 KiB` echo traffic the QUIC smoothed path RTT more than doubled to **`413 ms`** due to cellular radio scheduling latency and relay/TCP queue buildup (bufferbloat).
  2. **Multi-RTT stop-and-wait over a rate-limited relay (`1044.22 ms ≈ 2.5 × 413 ms`):** Public `n0` relays run over HTTPS/TCP and are designed for lightweight signaling and fallback connectivity rather than high-throughput streaming. Because `echo_once` waits for each `64 KiB` request + echo before starting the next, each iteration experienced multiple `413 ms` flights and stayed flat at `~1.0–1.15 s` (`1.00 Mbps` effective 1-way throughput) across all 100 hops.

## 6. Takeaways & Follow-up Experiments

### Key Takeaways

- **P2P viability hinges on achieving `DIRECT`:** `~18 ms` one-way (Direct Wi-Fi) vs. `~522 ms` one-way (Public Relayed Hotspot) is the difference between usable distributed inference hops and unusable stalls.
- **Do not generalize mobile-hotspot NAT failure to broadband P2P:** A phone hotspot CGNAT is the hardest consumer NAT case. Two residential fiber/broadband connections (or broadband ↔ IPv6 / cloud peer) have much higher hole-punching success rates.
- **Use more warmup for multi-packet payloads:** For `64 KiB`+ bursts over `iroh`, `warmup=5` still includes `cwnd` ramp-up; `--warmup 30` better isolates steady-state latency.

### Suggested Follow-up Experiments

1. **Experiment 002 — Isolate base RTT vs. payload serialization (`--bytes 64` vs. `--size-kb 64 --warmup 30`):**
   ```bash
   uv run bench_iroh.py bench <TICKET> --bytes 64 -n 100
   uv run bench_iroh.py bench <TICKET> --size-kb 64 --warmup 30 -n 100
   ```
2. **Experiment 003 — Two separate home broadband ISPs:** Test hole-punching success rate, upgrade time, and `DIRECT` WAN latency between two distinct residential routers (no phone hotspot).
3. **Experiment 004 — Consumer broadband ↔ regional cloud VM / self-hosted `iroh-relay`:** Quantify how much latency is saved for symmetric-NAT peers when using a local relay instead of a shared distant public relay.

## 7. Raw Output (Sanitized)

> **PII Redaction Note:**
> - Shell prompts (`user@host dir %`) were normalized to `$`.
> - `EndpointTicket` strings were replaced with `<REDACTED_ENDPOINT_TICKET>` because `iroh` tickets encode public and private socket IP addresses in base32.
> - Ephemeral peer short IDs were replaced with `<REDACTED_PEER_ID>`.
> - Private LAN IPv4 address/port `192.168.x.y:port` was masked to `192.168.1.x:<PORT>`.
> - Public `n0` relay URL (`https://aps1-1.relay.n0.iroh.link./`) is retained verbatim as shared public infrastructure.

### Run 1: Same Local Wi-Fi (`DIRECT`)

```text
$ uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
Connected to <REDACTED_PEER_ID> in 268.37 ms
Initial path: DIRECT (192.168.1.x:<PORT>) [checked in 357 ms]
Progress: 20/100 | Last RTT: 51.88 ms
Progress: 40/100 | Last RTT: 38.54 ms
Progress: 60/100 | Last RTT: 32.54 ms
Progress: 80/100 | Last RTT: 32.54 ms
Progress: 100/100 | Last RTT: 31.40 ms

--- iroh P2P Latency Results (64 KiB (65536 B) x 100 hops, warmup=5) ---
Connect time      : 268.37 ms
Path (before)     : DIRECT (192.168.1.x:<PORT>)
Path (after)      : DIRECT (192.168.1.x:<PORT>)
QUIC path RTT     : 11 ms | Lost packets: 0
Echo RTT (min)    : 28.71 ms
Echo RTT (p50)    : 35.58 ms  (est. 1-way: 17.79 ms)
Echo RTT (p95)    : 91.11 ms
Echo RTT (p99)    : 99.09 ms
Echo RTT (max)    : 132.46 ms
Echo RTT (mean)   : 44.13 ms (stdev: 20.26 ms, est. 1-way: 22.07 ms)
Effective 1-way   : 3.51 MiB/s (29.47 Mbps at p50)
```

### Run 2: Home Wi-Fi ↔ Mobile Hotspot (`RELAY`)

```text
$ uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
Connected to <REDACTED_PEER_ID> in 177.12 ms
Initial path: RELAY (https://aps1-1.relay.n0.iroh.link./) [checked in 3001 ms]
Progress: 20/100 | Last RTT: 1096.67 ms
Progress: 40/100 | Last RTT: 1092.17 ms
Progress: 60/100 | Last RTT: 1159.19 ms
Progress: 80/100 | Last RTT: 1019.48 ms
Progress: 100/100 | Last RTT: 1079.82 ms

--- iroh P2P Latency Results (64 KiB (65536 B) x 100 hops, warmup=5) ---
Connect time      : 177.12 ms
Path (before)     : RELAY (https://aps1-1.relay.n0.iroh.link./)
Path (after)      : RELAY (https://aps1-1.relay.n0.iroh.link./)
  [note] Traffic stayed on relay; RTT includes relay detour rather than direct P2P.
QUIC path RTT     : 413 ms | Lost packets: 0
Echo RTT (min)    : 897.72 ms
Echo RTT (p50)    : 1044.22 ms  (est. 1-way: 522.11 ms)
Echo RTT (p95)    : 1283.77 ms
Echo RTT (p99)    : 1435.25 ms
Echo RTT (max)    : 1543.88 ms
Echo RTT (mean)   : 1063.99 ms (stdev: 115.75 ms, est. 1-way: 531.99 ms)
Effective 1-way   : 0.12 MiB/s (1.00 Mbps at p50)
```
