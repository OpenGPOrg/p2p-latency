# Experiment Reports

Chronological series of P2P latency and transport benchmarks conducted with [`bench_iroh.py`](../bench_iroh.py) (`iroh==1.2.0`). Each report is self-contained and preserves sanitized raw terminal outputs alongside topology context and technical analysis.

> **Start here:** Read [`SUMMARY.md`](SUMMARY.md) for a cross-experiment synthesis and visual charts comparing all runs so far.

## Experiment Index

| ID | Date | Topology | Payload & Hops | Path Outcomes | Echo p50 RTT | Key Takeaway | Report |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 001 | 2026-12-10 | Local Wi-Fi vs. Mobile Hotspot | 64 KiB × 100 (`warmup=5`) | `DIRECT` vs. `RELAY` | `35.58 ms` vs. `1044.22 ms` | Direct LAN upgrades in 357 ms (~18 ms 1-way); mobile hotspot CGNAT forces `aps1-1` relay detour (~30× slower). | [001-local-wifi-vs-mobile-hotspot.md](001-local-wifi-vs-mobile-hotspot.md) |
| 002 | 2026-12-11 | University Server: SoftEther VPN vs. No VPN (bidirectional) | 64 KiB × 100 (`warmup=5`) | `DIRECT` (VPN) vs. `RELAY` | `220.56–225.25 ms` vs. `899.83–979.35 ms` | UDP-accelerated VPN (~4.2× faster) beats `aps1-1` relay caused by campus firewall, but server→client bursts lost `871` packets (`MTU 1500` > `MSS 1309`). | [002-university-server-vpn-vs-no-vpn.md](002-university-server-vpn-vs-no-vpn.md) |

## Naming Convention

Reports use a zero-padded three-digit sequence prefix followed by a short hyphenated slug:

```text
reports/
├── README.md
├── SUMMARY.md
├── TEMPLATE.md
├── assets/                    # Reproducible SVGs generated via scripts/generate_charts.py
└── NNN-short-description.md   # e.g., 003-home-fiber-to-home-broadband.md
```

## Adding a New Report

1. Copy [`TEMPLATE.md`](TEMPLATE.md) to `reports/NNN-short-description.md`.
2. Record the exact command flags, software versions, hardware/OS roles, and network conditions.
3. Include sanitized raw command outputs so every claim in the analysis can be verified directly against recorded numbers.
4. Scrub all PII using the checklist below before committing.
5. Add a summary row to the **Experiment Index** table above.

## PII Redaction Checklist

Before committing any report or raw output, verify all of the following are redacted:

- **Endpoint Tickets (`endpoint...`)**: `iroh` `EndpointTicket` strings embed the node's cryptographic ID **plus all observed public and private IPv4/IPv6 socket addresses** in base32. Always replace the full ticket string with `<REDACTED_ENDPOINT_TICKET>`.
- **Endpoint / Peer IDs**: Replace ephemeral or persistent `EndpointId` strings and short peer IDs (e.g., `Connected to <id>`) with `<REDACTED_ENDPOINT_ID>` / `<REDACTED_PEER_ID>` unless intentionally documenting a public test fixture.
- **Public & Private IP Addresses / Ports**: Replace any public IP address with `<REDACTED_PUBLIC_IP>:<PORT>`. Mask specific local host octets and ports (e.g., `192.168.1.42:51234` → `192.168.1.x:<PORT>`) while preserving whether the address is RFC1918 private, CGNAT, or IPv6.
- **Shell Prompts, Usernames & Hostnames**: Replace shell prompts such as `user@hostname dir %` with `$`, and remove local usernames, machine names, or Wi-Fi SSIDs.
- **Keep Public Infrastructure Identifiers**: Retaining public `n0` relay URLs (such as `https://aps1-1.relay.n0.iroh.link./`) is safe and helpful for diagnosing regional routing detours.
