# P2P Latency Findings Summary (`iroh==1.2.0`)

Cross-experiment synthesis across **Experiments 001–002** (`6` real-world `64 KiB × 100` echo runs + loopback software baseline), measured with [`bench_iroh.py`](../bench_iroh.py) (`warmup=5`, `upgrade-timeout=3.0 s`).

## Headline Takeaways

1. **Three distinct performance tiers (~30× end-to-end spread):**
   - **Direct Local LAN (`35.58 ms` p50, `~17.8 ms` 1-way, `29.47 Mbps`):** Local Wi-Fi upgrades to `DIRECT` UDP in `357 ms` with `0` packet loss.
   - **In-Country UDP-Accelerated VPN (`220.56–225.25 ms` p50, `~110–113 ms` 1-way, `4.66–4.75 Mbps`):** SoftEther's UDP Acceleration reaches the university server over an in-country tunnel, beating public relay fallback by **~4.1–4.4×**.
   - **Public Relay Fallback (`899.83–1044.22 ms` p50, `~450–522 ms` 1-way, `1.00–1.17 Mbps`):** Both mobile hotspots and university campus firewalls block direct UDP hole punching, forcing traffic through `n0`'s Singapore relay (`aps1-1`) over HTTPS/TCP.
2. **NAT and enterprise firewalls are the dominant bottleneck:** Neither a mobile cellular hotspot (double NAT + Symmetric CGNAT in [Exp 001](001-local-wifi-vs-mobile-hotspot.md)) nor a university campus server (IPv4-only behind an enterprise firewall in [Exp 002](002-university-server-vpn-vs-no-vpn.md)) could complete UDP hole punching within `3.0 s`.
3. **`64 KiB` echo RTT is `2.1×–3.6×` single-packet `QUIC path RTT`:** A `64 KiB` payload splits across ~46–55 UDP datagrams each way. On top of wire RTT, QUIC `cwnd` slow-start (`51.88 → 31.40 ms` across hops in Exp 001), Wi-Fi contention, and `~100 ms` relay pacing steps (`Exp 002 Run 2B`) multiply application echo RTT.
4. **VPN overlays trade relay detours for MTU/queue packet loss:** When the `i7-13700` university server sent `64 KiB` bursts back through the SoftEther VPN (`Exp 002 Run 1B`), `iroh` logged **`871` lost packets** (vs. `27` in `Run 1A`), inflating `p95` (`325.89 ms`) and `max` (`505.03 ms`). The virtual NIC (`MTU 1500`) exceeds SoftEther's `UDPAccel_MSS=1309`.
5. **Python FFI & TLS 1.3 are NOT the bottleneck:** Fixing `iroh==1.2.0`'s pure-Python UniFFI write loop with `ctypes.memmove` (`patch_uniffi_buffer_write`) dropped the `64 KiB` loopback software floor from `40.61 ms` to **`1.76 ms`** (`594.53 Mbps`). Meanwhile, consumer CPUs with AES-NI / ARMv8 Crypto run TLS 1.3 AES-GCM at ~4–11 GB/s (`~0.01 ms` per `64 KiB`).

---

## Methodology: What Is Measured & Why `64 KiB`

### Full-Message Completion Time (TTLB), Not Time-to-First-Byte (TTFB)

Each echo iteration in [`echo_once()`](../bench_iroh.py) measures **full-message store-and-forward round-trip completion time (Time-to-Last-Byte / TTLB)** rather than Time-to-First-Byte (TTFB):

1. Sender opens a fresh bidirectional QUIC stream (`conn.open_bi()`) and transmits **all `65,536` bytes + stream `FIN`**.
2. Receiver buffers the **entire `65,536` bytes until `FIN`** (`recv.read_to_end(...)`) before echoing anything back — modeling a pipeline stage that needs the complete activation tensor before executing compute.
3. Receiver writes back **all `65,536` bytes + `FIN`**.
4. Sender stops `time.perf_counter()` only after receiving the **final byte + `FIN`** (`128 KiB` transferred end-to-end on the wire). Payload generation and byte-equality verification happen outside the timer.

By contrast, **`QUIC path RTT`** reflects QUIC's single-packet transport RTT (closest to baseline propagation/TTFB latency), whereas **`Echo RTT`** captures propagation + multi-packet serialization + congestion-window (`cwnd`) and retransmission costs.

### Why `64 KiB` (`65,536 B`)

- **Distributed inference tensor sizing:** During autoregressive LLM decode (`seq_len = 1`, `FP16`/`BF16` at `2 B/elem`), one token's hidden-state vector is `8 KiB` for `hidden_dim = 4096` (8B-class) or `16 KiB` for `hidden_dim = 8192` (70B-class). Small inference batches (`batch = 4–8`) or `FP32` / micro-batch activations put per-hop payloads right around **`64 KiB`**.
- **Transport realism:** `64 KiB` exceeds both a single UDP MTU (`~1.2–1.4 KiB`) and QUIC's initial `cwnd` (`~12 KiB`), spanning `~46–55` datagrams per direction and exposing `cwnd` ramp-up, MTU fragmentation, burst loss, and relay throttling that tiny pings hide.

---

## Visual Comparison

### 1. Echo RTT Distribution (`p50`, `p95`, and `min–max`)

![64 KiB Echo RTT Distribution Across Network Topologies](assets/latency_distribution.svg)

### 2. Single-Packet QUIC Path RTT vs. `64 KiB` Application Echo RTT

![Single-Packet QUIC Path RTT vs. 64 KiB Application Echo RTT](assets/quic_vs_echo_rtt.svg)

### 3. Effective 1-Way Throughput & Packet Loss

![Effective 1-Way Throughput and Packet Loss](assets/throughput_and_loss.svg)

---

## Master Comparison Table (`64 KiB` Echo, `iroh==1.2.0`)

| Scenario | Report | Path Mode | Connect | QUIC RTT | Lost Pkts | Echo p50 | Echo p95 | Echo max | Est. 1-Way | 1-Way Speed (p50) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Loopback baseline** (`--no-relay`, `n=20`) | [README](../README.md) | `DIRECT` (`[::1]`) | `2.39 ms` | `0 ms` | `0` | `1.76 ms` | `1.87 ms` | `1.91 ms` | `0.88 ms` | `594.53 Mbps` |
| **Same Local Wi-Fi** | [Exp 001](001-local-wifi-vs-mobile-hotspot.md) | `DIRECT` (LAN) | `268.37 ms` | `11 ms` | `0` | `35.58 ms` | `91.11 ms` | `132.46 ms` | `17.79 ms` | `29.47 Mbps` |
| **Campus VPN (Client → Server)** | [Exp 002 · 1A](002-university-server-vpn-vs-no-vpn.md) | `DIRECT` (VPN) | `61.75 ms` | `103 ms` | `27` | `220.56 ms` | `273.37 ms` | `346.88 ms` | `110.28 ms` | `4.75 Mbps` |
| **Campus VPN (Server → Client)** | [Exp 002 · 1B](002-university-server-vpn-vs-no-vpn.md) | `DIRECT` (VPN) | `125.89 ms` | `90 ms` | `871` | `225.25 ms` | `325.89 ms` | `505.03 ms` | `112.62 ms` | `4.66 Mbps` |
| **Campus No-VPN (Server → Client)** | [Exp 002 · 2B](002-university-server-vpn-vs-no-vpn.md) | `RELAY` (`aps1-1`) | `172.02 ms` | `290 ms` | `0` | `899.83 ms` | `999.91 ms` | `1199.83 ms` | `449.92 ms` | `1.17 Mbps` |
| **Campus No-VPN (Client → Server)** | [Exp 002 · 2A](002-university-server-vpn-vs-no-vpn.md) | `RELAY` (`aps1-1`) | `299.81 ms` | `273 ms` | `0` | `979.35 ms` | `1088.30 ms` | `1145.00 ms` | `489.67 ms` | `1.07 Mbps` |
| **Wi-Fi ↔ Mobile Hotspot** | [Exp 001](001-local-wifi-vs-mobile-hotspot.md) | `RELAY` (`aps1-1`) | `177.12 ms` | `413 ms` | `0` | `1044.22 ms` | `1283.77 ms` | `1543.88 ms` | `522.11 ms` | `1.00 Mbps` |

---

## Next Experiments Roadmap

1. **VPN MTU Tuning (`Exp 003` candidate):** Clamp `vpn_vpn_se` MTU to `1280` (below SoftEther's `UDPAccel_MSS=1309`) and re-run `Server → Client` to test if the `871` lost packets drop toward `0`.
2. **Small-Payload & Warmup Sweep:** Pair `--bytes 64` with `--size-kb 64 --warmup 30` to separate base propagation RTT from QUIC `cwnd` slow-start.
3. **Home Broadband ↔ Home Broadband (Two Separate ISPs):** Measure consumer WAN UDP hole-punching success rate without cellular CGNAT or campus firewalls.
4. **Self-Hosted Regional `iroh-relay` vs. Public `n0` Relay (`aps1-1`):** Add `--relay-url` support to `bench_iroh.py` to quantify how much a local VPS relay recovers when `DIRECT` traversal is blocked.

## Regenerating the Charts

The SVGs in `reports/assets/` are generated deterministically using stdlib Python only:

```bash
uv run scripts/generate_charts.py
```
