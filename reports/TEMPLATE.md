# Experiment NNN: <Short Title>

## 1. Metadata

| Field | Value |
| --- | --- |
| **Experiment ID** | `NNN` |
| **Date** | `YYYY-MM-DD` |
| **Tool & Runtime** | `bench_iroh.py` (`iroh==1.2.0`, Python `3.12`, `uv`) |
| **Network Topology** | `<e.g. Home Fiber ↔ Home Cable ISP>` |
| **Payload & Hops** | `<e.g. 64 KiB (65,536 B) × 100 iterations, warmup=5>` |
| **Upgrade Timeout** | `<e.g. 3.0 s>` |
| **ALPN** | `inference-activation-bench/0` |

## 2. Executive Summary

> Brief 2–3 sentence summary of the headline outcome and key takeaway.

| Metric | Run A (`<Label>`) | Run B (`<Label>`) |
| --- | --- | --- |
| **Selected Path** | `<DIRECT / RELAY>` | `<DIRECT / RELAY>` |
| **Connect Time** | `... ms` | `... ms` |
| **QUIC Path RTT** | `... ms` | `... ms` |
| **Lost Packets** | `...` | `...` |
| **Echo RTT (min / p50 / p95 / max)** | `... / ... / ... / ... ms` | `... / ... / ... / ... ms` |
| **Echo RTT (mean ± stdev)** | `... ± ... ms` | `... ± ... ms` |
| **Est. 1-Way Hop (at p50)** | `... ms` | `... ms` |
| **Effective 1-Way Throughput (at p50)** | `... MiB/s (... Mbps)` | `... MiB/s (... Mbps)` |

## 3. Objective & Experimental Setup

- **Goal:** `<What network condition, NAT type, or transport parameter this experiment isolates.>`
- **Nodes:**
  - **Receiver (`listen`):** `<OS / device class, network connection, NAT characteristics>`
  - **Sender (`bench`):** `<OS / device class, network connection, NAT characteristics>`
- **Commands executed:**
  ```bash
  # Receiver
  uv run bench_iroh.py listen

  # Sender
  uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
  ```

## 4. Network & Protocol Mechanics

```text
<Optional topology / packet-flow ASCII diagram showing NATs, relays, and direct paths>
```

- Explain any experiment-specific connection or protocol behavior (e.g., whether hole punching succeeded, which relay region was selected, or stream/payload behavior).

## 5. Analysis & Findings

### Run A: `<Label>`

- `<Path establishment, steady-state vs. slow-start progression, jitter, and comparison against QUIC path RTT.>`

### Run B: `<Label>`

- `<Path establishment, failure modes or relay overhead, bufferbloat/loss observations.>`

## 6. Takeaways & Follow-up Experiments

- **Key conclusions:**
  - `<Actionable finding 1>`
  - `<Actionable finding 2>`
- **Next experiments to run:**
  - `<Follow-up command or topology>`

## 7. Raw Output (Sanitized)

> **PII Redaction Note:** Shell prompts (`$`), `EndpointTicket` strings (`<REDACTED_ENDPOINT_TICKET>`), ephemeral peer IDs (`<REDACTED_PEER_ID>`), and host-identifying IPs/ports have been redacted.

### Run A: `<Label>`

```text
$ uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
...
```

### Run B: `<Label>`

```text
$ uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
...
```
