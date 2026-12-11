# Experiment 002: University Server — SoftEther VPN (`DIRECT` Overlay) vs. No VPN (`RELAY`)

## 1. Metadata

| Field | Value |
| --- | --- |
| **Experiment ID** | `002` |
| **Date** | `2026-12-11` |
| **Tool & Runtime** | [`bench_iroh.py`](../bench_iroh.py) (`iroh==1.2.0`, Python `3.12`, `uv`) |
| **University Server** | `Ubuntu 24.04.3 LTS`, Linux kernel `7.0.0-42-generic`, `13th Gen Intel(R) Core(TM) i7-13700` (`24` CPUs), IPv4 campus NAT (no IPv6) |
| **Client Peers** | Two consumer laptops on the same home Wi-Fi network:<br>• **Home Linux Laptop (VPN):** SoftEther VPN Client `v4.44 Build 9807` ↔ Server `v4.19 Build 9599`<br>• **Home macOS Laptop (No VPN):** Direct residential ISP Wi-Fi (IPv4 + global IPv6) |
| **VPN Tunnel Profile** | SoftEther TCP `443` control + **UDP Acceleration active** (`IPv4 UDPAccel_Ver=1`, `UDPAccel_MSS=1309`), virtual NIC `vpn_vpn_se` (`MTU 1500`) |
| **Payload & Hops** | `64 KiB` (`65,536 B`) × `100` timed echo iterations (`warmup=5`), tested bidirectionally (`4` runs total) |
| **Upgrade Timeout** | `3.0 s` (`DEFAULT_UPGRADE_TIMEOUT_S`) |
| **ALPN** | `inference-activation-bench/0` |

## 2. Executive Summary

We measured bidirectional `64 KiB` echo latency between consumer laptops on a residential Wi-Fi network and a university `i7-13700` server under two connectivity regimes: **through the university's SoftEther VPN** (`Runs 1A & 1B`) vs. **over the open internet without a VPN** (`Runs 2A & 2B`).

- **With SoftEther VPN (`DIRECT` over virtual tunnel, `220.56–225.25 ms` p50):** Even though `iroh` traversed a VPN tunnel, SoftEther's **UDP Acceleration** routed packets directly over in-country IPv4 UDP between the home ISP and the campus VPN gateway. `iroh` treated the routed `vpn_vpn_se` interface as `DIRECT`, achieving **`220.56 ms` / `225.25 ms` echo `p50` (`~110–113 ms` est. 1-way, `4.66–4.75 Mbps`)** — **4.1–4.4× lower latency** than the non-VPN runs.
- **Without VPN (`RELAY` via `aps1-1`, `899.83–979.35 ms` p50):** Despite both endpoints advertising public IPv4 addresses (and the macOS client having global IPv6), the university server lacked IPv6 and sits behind a campus firewall/NAT that drops external UDP hole-punch attempts. Both directions fell back to `n0`'s public Singapore relay (`https://aps1-1.relay.n0.iroh.link./`), slowing echo `p50` to **`899.83–979.35 ms` (`~450–490 ms` est. 1-way, `1.07–1.17 Mbps`)**.
- **VPN burst-loss asymmetry (`871` vs. `27` lost packets):** When the high-bandwidth university server blasted `64 KiB` QUIC bursts *into* the VPN (`Run 1B`), `iroh` logged **`871` lost packets** and high tail jitter (`p95 = 325.89 ms`, `max = 505.03 ms`, `stdev = 50.79 ms`), compared to `27` lost packets in the reverse direction (`Run 1A`), pointing to an MTU mismatch (`vpn_vpn_se` `1500` > `UDPAccel_MSS=1309`) and downlink tunnel queue drops.

| Metric | Run 1A: VPN<br>Linux → Server | Run 1B: VPN<br>Server → Linux | Run 2A: No VPN<br>macOS → Server | Run 2B: No VPN<br>Server → macOS |
| --- | --- | --- | --- | --- |
| **Selected Path** | `DIRECT (10.x.x.x:<PORT>)` | `DIRECT (192.168.240.x:<PORT>)` | `RELAY (aps1-1)` | `RELAY (aps1-1)` |
| **Path Check** | `0 ms` | `355 ms` | `3002 ms` (timed out) | `3001 ms` (timed out) |
| **Streams Echoed** | `105` (`0` probes) | `106` (`1` probe) | `109` (`4` probes) | `110` (`5` probes) |
| **Connect Time** | `61.75 ms` | `125.89 ms` | `299.81 ms` | `172.02 ms` |
| **QUIC Path RTT** | `103 ms` | `90 ms` | `273 ms` | `290 ms` |
| **Lost Packets** | `27` | `871` | `0` | `0` |
| **Echo RTT (min)** | `182.64 ms` | `174.96 ms` | `881.10 ms` | `799.33 ms` |
| **Echo RTT (p50)** | `220.56 ms` | `225.25 ms` | `979.35 ms` | `899.83 ms` |
| **Echo RTT (p95)** | `273.37 ms` | `325.89 ms` | `1088.30 ms` | `999.91 ms` |
| **Echo RTT (p99)** | `314.36 ms` | `391.11 ms` | `1112.52 ms` | `1100.99 ms` |
| **Echo RTT (max)** | `346.88 ms` | `505.03 ms` | `1145.00 ms` | `1199.83 ms` |
| **Echo RTT (mean ± stdev)** | `223.64 ± 27.64 ms` | `240.94 ± 50.79 ms` | `963.99 ± 63.42 ms` | `892.94 ± 71.37 ms` |
| **Est. 1-Way (p50 / 2)** | `110.28 ms` | `112.62 ms` | `489.67 ms` | `449.92 ms` |
| **Effective 1-Way (at p50)** | `0.57 MiB/s` (`4.75 Mbps`) | `0.55 MiB/s` (`4.66 Mbps`) | `0.13 MiB/s` (`1.07 Mbps`) | `0.14 MiB/s` (`1.17 Mbps`) |

## 3. Objective & Experimental Setup

### Objective

Determine how an institutional campus firewall/NAT affects consumer-to-server P2P connectivity over `iroh`, and quantify the latency/loss trade-offs of traversing a university SoftEther VPN vs. falling back to a public `n0` relay. Each setup was run **in both directions** (`Client → Server` and `Server → Client`) to verify whether NAT traversal or burst packet loss depended on which peer initiated the connection.

### Nodes & Configuration

- **University Linux Server (`Ubuntu 24.04.3 LTS`, `i7-13700`):** Connected to campus internal LAN (`10.x.x.x`) behind campus NAT (`<REDACTED_UNI_PUBLIC_IP>`), with no external IPv6 connectivity.
- **Home Linux Laptop (VPN runs `1A & 1B`):** Connected to the same residential Wi-Fi network and authenticated to the university's SoftEther VPN (`TCP Port 443` control + **UDP Acceleration active**, `UDPAccel_MSS=1309`). Virtual interface `vpn_vpn_se` received DHCP lease `192.168.240.x/20` (`mtu 1500`) plus an explicit host route to the server's internal IP (`ip route add 10.x.x.x/32 via 192.168.255.x`).
  - **Idle ICMP baseline across VPN (`ping -c 4 10.x.x.x`):** `3/4` packets received (`seq=1` dropped during initial ARP/route setup; `seq=2..4` = `51.6 ms`, `42.1 ms`, `50.7 ms`; `min/avg/max/mdev = 42.116 / 48.150 / 51.602 / 4.281 ms`, `ttl=61`).
- **Home macOS Laptop (No-VPN runs `2A & 2B`):** Connected directly to the same residential Wi-Fi network without any VPN (ISP IPv4 + global IPv6).
- **Commands executed:** Standard `uv run bench_iroh.py listen` on the receiver and `uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>` on the sender (`64 KiB`, `100` hops, `warmup=5`, `upgrade-timeout=3.0 s`).

## 4. Network & Protocol Mechanics

All runs used [`bench_iroh.py`](../bench_iroh.py) (`iroh==1.2.0` with `preset_n0()` and the in-process `ctypes.memmove` UniFFI buffer patch). After `endpoint.connect()`, the sender runs `wait_for_direct_path()` for up to `3.0 s`, sending a `64 B` echo probe every `0.5 s` until `conn.paths()` reports `DIRECT` (`is_ip == True`). The receiver's `streams echoed` counter directly reveals how many probes ran before the `5` warmup + `100` timed streams (`105` = `0` probes, `106` = `1` probe, `109` = `4` probes, `110` = `5` probes).

```text
Runs 1A & 1B — With SoftEther VPN (iroh sees DIRECT IP over virtual NIC vpn_vpn_se)

  [Home Linux Laptop] (192.168.240.x, vpn_vpn_se MTU 1500)
          │
          ▼  (QUIC UDP encapsulated inside SoftEther UDPAccel, MSS 1309)
  [Home Wi-Fi / ISP] ──> [Campus SoftEther VPN Gateway] ──> [University Server (10.x.x.x)]
          ▲                                                           │
          └─────── Bidirectional echo returns through VPN tunnel ─────┘


Runs 2A & 2B — Without VPN (Campus firewall blocks UDP hole punch; stays on RELAY)

  [Home macOS Laptop] (ISP IPv4 + IPv6) ──> [Home Wi-Fi / ISP] ──┐
                                                                  ▼
                                               [aps1-1.relay.n0.iroh.link]  (Singapore TCP Relay)
                                                                  ▲
  [University Server] (10.x.x.x, IPv4-only) ──> [Campus NAT/FW] ──┘
                                                (Drops external UDP hole-punch packets)
```

## 5. Analysis & Findings

### 5.1 Why the VPN Path Was ~4.2× Faster Than No-VPN (`~220–225 ms` vs. `~900–980 ms`)

- Without a VPN, the campus firewall prevented direct UDP traversal, forcing all traffic out of the country to `n0`'s public Singapore relay (`https://aps1-1.relay.n0.iroh.link./`) over HTTPS/TCP (`QUIC path RTT = 273–290 ms`).
- With the SoftEther VPN connected, **UDP Acceleration was active** (`UDPAccel_Ver=1`), so SoftEther carried the encapsulated QUIC packets over **direct in-country UDP** between the home ISP and the campus VPN gateway rather than falling back to TCP port 443.
- Consequently, the VPN's idle RTT (`~48.15 ms` ICMP) and loaded QUIC RTT (`90–103 ms`) stayed roughly **3× lower** than the Singapore relay RTT (`273–290 ms`), translating into **`220.56–225.25 ms` echo `p50`** vs. **`899.83–979.35 ms`** without the VPN.

### 5.2 Why Non-VPN UDP Hole Punching Failed in Both Directions

- Even though the university server exposed a campus public IPv4 (`<REDACTED_UNI_PUBLIC_IP>`) and the home macOS laptop had both ISP IPv4 and global IPv6, **neither `Run 2A` nor `Run 2B` upgraded to `DIRECT`** across the full `3.0 s` probing window (`4` and `5` probes sent) or any of the `105` subsequent streams.
- **Root cause:** The university server has **no IPv6** (preventing a direct IPv6 fallback to the home macOS laptop) and sits behind an enterprise campus firewall/NAT that restricts inbound/unsolicited UDP state or enforces symmetric port mapping. From a P2P reachability standpoint, strict institutional firewalls behave just like mobile carrier CGNAT.

### 5.3 VPN Asymmetric Packet Loss (`871` vs. `27` Lost Packets) & MTU Pressure

- **Striking loss asymmetry:** `Run 1A` (`Linux → Server`) lost **`27`** packets (`stdev = 27.64 ms`, `max = 346.88 ms`), whereas `Run 1B` (`Server → Linux`) lost **`871`** packets (roughly `~15–16%` of outgoing ~1.3 KB datagrams across `106` streams, pushing `p95` up to `325.89 ms`, `p99 = 391.11 ms`, `max = 505.03 ms`, `stdev = 50.79 ms`).
- **Two likely contributors:**
  1. **MTU mismatch (`1500` vs. `1309`):** `vpn_vpn_se` advertises `mtu 1500`, while SoftEther's UDP accelerator reports `UDPAccel_MSS=1309`. Because `iroh`/QUIC runs PMTUD up toward the interface MTU, inner packets exceeding `1309` bytes either fragment or drop/fall back across the SoftEther tunnel when encapsulated.
  2. **Sender pacing & buffer depth (`i7-13700` on campus fiber vs. laptop on Wi-Fi):** When the 24-CPU server initiates (`Run 1B`), it writes `64 KiB` bursts rapidly into campus Ethernet; those bursts hit the SoftEther server's UDP-accel queue and the residential Wi-Fi downlink buffer simultaneously, causing tail drops and QUIC retransmissions (which explains why `Run 1B`'s `mean` was `240.94 ms` vs. `p50 = 225.25 ms` even though its steady-state `QUIC path RTT` was slightly lower at `90 ms`).
- **Initial handshake difference (`1A` vs. `1B`):** In `Run 1A`, the Linux laptop already had an explicit `/32` route to `10.x.x.x`, so `iroh` dialed the server's `10.x.x.x` ticket address immediately (`Connect time = 61.75 ms`, `checked in 0 ms`). In `Run 1B`, the server initially lacked a direct route back to `192.168.1.x` and first completed the QUIC handshake via relay (`Connect time = 125.89 ms`), then validated the VPN interface address `192.168.240.x` in `355 ms` on the first probe.

### 5.4 `100 ms` Stepping & Zero Packet Loss in Non-VPN Relay Runs (`2A` & `2B`)

- Both `Run 2A` (`macOS → Server`) and `Run 2B` (`Server → macOS`) reported **`0` lost packets** because the `aps1-1` relay leg runs over reliable HTTPS/TCP.
- Notably, `Run 2B` shows **distinct ~100 ms quantization** across its checkpoints and percentiles: `799.33 ms` (min) → `899.83 ms` (p50) → `999.91 ms` (p95) → `1100.99 ms` (p99) → `1199.83 ms` (max), while `Run 2A` stepped similarly (`~900–1000 ms`, `p50 = 979.35 ms`) with additional Wi-Fi uplink variance (`~80 ms` slower at `p50`). That regular `100 ms` cadence on top of a `273–290 ms` path RTT points to TCP/relay pacing or campus egress shaping intervals throttling burst transfers to `~1.07–1.17 Mbps`.

## 6. Takeaways & Follow-up Experiments

### Key Takeaways

- **Institutional firewalls mirror CGNAT for P2P:** Without IPv6 or UDP-friendly NAT on the campus edge, external consumer nodes cannot punch `DIRECT` to a university server and fall back to public relays (`~900–980 ms` RTT).
- **An in-country UDP tunnel beats a distant public relay by >4×:** Even with encapsulation overhead, routing through SoftEther's UDP-accelerated campus VPN dropped one-way latency from `~450–490 ms` down to `~110–113 ms`.
- **Watch tunnel MTU and burst loss on VPN overlays:** A `1500` virtual NIC MTU riding over a `1309` UDP tunnel MSS combined with unthrottled server bursts caused `871` lost packets (`~326 ms` `p95`) despite a `90 ms` base QUIC RTT.

### Suggested Follow-up Experiments

1. **Clamp VPN interface MTU below `UDPAccel_MSS` (`1309`)** and re-run `1A`/`1B` to test whether `Lost packets` drops from `871` toward `0`:
   ```bash
   sudo ip link set dev vpn_vpn_se mtu 1280
   uv run bench_iroh.py bench <TICKET> --size-kb 64 --warmup 20 -n 100
   ```
2. **Isolate pure VPN propagation RTT from burst loss** using 64-byte payloads:
   ```bash
   uv run bench_iroh.py bench <TICKET> --bytes 64 -n 100
   ```
3. **Compare SoftEther VPN against a self-hosted in-country `iroh-relay`** (requires adding `--relay-url` to [`bench_iroh.py`](../bench_iroh.py)) to measure whether a regional `iroh-relay` achieves similar ~200 ms latency without needing VPN credentials or custom `/32` routing.

## 7. Raw Output (Sanitized)

> **PII Redaction Note:**
> - Usernames, machine hostnames, working directory paths, and shell prompts were replaced with `server$`, `laptop-linux$`, and `laptop-mac$`.
> - VPN profile name, hostname, and hub were replaced with `<REDACTED_VPN_PROFILE>`, `<REDACTED_VPN_HOST>`, and `<REDACTED_VPN_HUB>`.
> - Public IPs, specific local/VPN host octets, port numbers, MAC addresses, and link-local IPv6 addresses were masked (`<REDACTED_UNI_PUBLIC_IP>`, `<REDACTED_HOME_PUBLIC_IP>`, `<REDACTED_HOME_IPV6_*>`, `10.x.x.x`, `192.168.240.x`, `192.168.255.x`, `192.168.1.x`, `<PORT>`).
> - `EndpointTicket`, `EndpointId`, and peer short ID strings were replaced with `<REDACTED_ENDPOINT_TICKET>`, `<REDACTED_ENDPOINT_ID>`, and `<REDACTED_PEER_ID>`.
> - Public `n0` relay URL (`https://aps1-1.relay.n0.iroh.link./`) and local Docker bridge subnets (`172.17.0.1`..`172.23.0.1`) are non-identifying and retained.

### VPN Setup, Tunnel Status, and Idle ICMP Baseline (Linux Laptop)

```text
laptop-linux$ ./vpncmd localhost /CLIENT /CMD AccountConnect <REDACTED_VPN_PROFILE>
AccountConnect command - Start Connection to VPN Server using VPN Connection Setting
The command completed successfully.

laptop-linux$ ./vpncmd localhost /CLIENT /CMD AccountList
Item                        |Value
----------------------------+---------------------------------------------
VPN Connection Setting Name |<REDACTED_VPN_PROFILE>
Status                      |Connected
VPN Server Hostname         |<REDACTED_VPN_HOST>:443 (Direct TCP/IP Connection)
Virtual Hub                 |<REDACTED_VPN_HUB>
Virtual Network Adapter Name|vpn_se
The command completed successfully.

laptop-linux$ ./vpncmd localhost /CLIENT /CMD AccountStatusGet <REDACTED_VPN_PROFILE> | grep -iE "UDP|TCP|Protocol|Cipher|Server"
Server Name                               |<REDACTED_VPN_HOST>
Port Number                               |TCP Port 443
Server Product Name                       |SoftEther VPN Server (64 bit)
Server Version                            |4.19
Server Build                              |Build 9599
Half Duplex TCP Connection Mode           |No (Full Duplex Mode)
Number of TCP Connections                 |2
Maximum Number of TCP Connections         |2
Physical Underlay Protocol                |Standard TCP/IP (IPv4)
                                          |IPv4 UDPAccel_Ver=1 UDPAccel_MSS=1309
UDP Acceleration is Supported             |Yes
UDP Acceleration is Active                |Yes

laptop-linux$ sudo dhclient vpn_vpn_se
laptop-linux$ sudo ip route add 10.x.x.x/32 via 192.168.255.x
# Interface summary (from ifconfig):
#   vpn_vpn_se: inet 192.168.240.x netmask 255.255.240.0 mtu 1500
#   wlp4s0    : inet 192.168.1.x netmask 255.255.255.0 mtu 1500 (+ ISP IPv6)

laptop-linux$ ping -c 4 10.x.x.x
PING 10.x.x.x (10.x.x.x) 56(84) bytes of data.
64 bytes from 10.x.x.x: icmp_seq=2 ttl=61 time=51.6 ms
64 bytes from 10.x.x.x: icmp_seq=3 ttl=61 time=42.1 ms
64 bytes from 10.x.x.x: icmp_seq=4 ttl=61 time=50.7 ms

--- 10.x.x.x ping statistics ---
4 packets transmitted, 3 received, 25% packet loss, time 3019ms
rtt min/avg/max/mdev = 42.116/48.150/51.602/4.281 ms
```

### Run 1A: With SoftEther VPN — Linux Laptop (Sender) → University Server (Receiver)

```text
server$ uv run bench_iroh.py listen
Receiver online.
  Endpoint ID     : <REDACTED_ENDPOINT_ID>
  Home Relay      : https://aps1-1.relay.n0.iroh.link./
  Direct Addrs    : 10.x.x.x:<PORT>, 172.17.0.1:<PORT>, <REDACTED_UNI_PUBLIC_IP>:<PORT>
  Endpoint Ticket : <REDACTED_ENDPOINT_TICKET>

Run on sender:
  uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>

Listening for connections (Ctrl+C to stop)...
[receiver] peer <REDACTED_PEER_ID> disconnected (105 streams echoed)
^C
Interrupted.
```

```text
laptop-linux$ uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
Connected to <REDACTED_PEER_ID> in 61.75 ms
Initial path: DIRECT (10.x.x.x:<PORT>) [checked in 0 ms]
Progress: 20/100 | Last RTT: 240.08 ms
Progress: 40/100 | Last RTT: 227.27 ms
Progress: 60/100 | Last RTT: 233.96 ms
Progress: 80/100 | Last RTT: 220.71 ms
Progress: 100/100 | Last RTT: 266.56 ms

--- iroh P2P Latency Results (64 KiB (65536 B) x 100 hops, warmup=5) ---
Connect time      : 61.75 ms
Path (before)     : DIRECT (10.x.x.x:<PORT>)
Path (after)      : DIRECT (10.x.x.x:<PORT>)
QUIC path RTT     : 103 ms | Lost packets: 27
Echo RTT (min)    : 182.64 ms
Echo RTT (p50)    : 220.56 ms  (est. 1-way: 110.28 ms)
Echo RTT (p95)    : 273.37 ms
Echo RTT (p99)    : 314.36 ms
Echo RTT (max)    : 346.88 ms
Echo RTT (mean)   : 223.64 ms (stdev: 27.64 ms, est. 1-way: 111.82 ms)
Effective 1-way   : 0.57 MiB/s (4.75 Mbps at p50)
```

### Run 1B: With SoftEther VPN — University Server (Sender) → Linux Laptop (Receiver)

```text
laptop-linux$ uv run bench_iroh.py listen
Receiver online.
  Endpoint ID     : <REDACTED_ENDPOINT_ID>
  Home Relay      : https://aps1-1.relay.n0.iroh.link./
  Direct Addrs    : <REDACTED_HOME_PUBLIC_IP>:<PORT>, 172.17.0.1:<PORT>, 172.18.0.1:<PORT>, 172.19.0.1:<PORT>, 172.20.0.1:<PORT>, 172.21.0.1:<PORT>, 172.22.0.1:<PORT>, 172.23.0.1:<PORT>, 192.168.1.x:<PORT>, 192.168.240.x:<PORT>, [<REDACTED_HOME_IPV6_A>]:<PORT>, [<REDACTED_HOME_IPV6_B>]:<PORT>
  Endpoint Ticket : <REDACTED_ENDPOINT_TICKET>

Run on sender:
  uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>

Listening for connections (Ctrl+C to stop)...
[receiver] peer <REDACTED_PEER_ID> disconnected (106 streams echoed)
```

```text
server$ uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
Connected to <REDACTED_PEER_ID> in 125.89 ms
Initial path: DIRECT (192.168.240.x:<PORT>) [checked in 355 ms]
Progress: 20/100 | Last RTT: 209.95 ms
Progress: 40/100 | Last RTT: 265.33 ms
Progress: 60/100 | Last RTT: 184.74 ms
Progress: 80/100 | Last RTT: 225.07 ms
Progress: 100/100 | Last RTT: 225.30 ms

--- iroh P2P Latency Results (64 KiB (65536 B) x 100 hops, warmup=5) ---
Connect time      : 125.89 ms
Path (before)     : DIRECT (192.168.240.x:<PORT>)
Path (after)      : DIRECT (192.168.240.x:<PORT>)
QUIC path RTT     : 90 ms | Lost packets: 871
Echo RTT (min)    : 174.96 ms
Echo RTT (p50)    : 225.25 ms  (est. 1-way: 112.62 ms)
Echo RTT (p95)    : 325.89 ms
Echo RTT (p99)    : 391.11 ms
Echo RTT (max)    : 505.03 ms
Echo RTT (mean)   : 240.94 ms (stdev: 50.79 ms, est. 1-way: 120.47 ms)
Effective 1-way   : 0.55 MiB/s (4.66 Mbps at p50)
```

### Run 2A: Without VPN — macOS Laptop (Sender) → University Server (Receiver)

```text
server$ uv run bench_iroh.py listen
Receiver online.
  Endpoint ID     : <REDACTED_ENDPOINT_ID>
  Home Relay      : https://aps1-1.relay.n0.iroh.link./
  Direct Addrs    : 10.x.x.x:<PORT>, 172.17.0.1:<PORT>, <REDACTED_UNI_PUBLIC_IP>:<PORT>
  Endpoint Ticket : <REDACTED_ENDPOINT_TICKET>

Run on sender:
  uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>

Listening for connections (Ctrl+C to stop)...
[receiver] peer <REDACTED_PEER_ID> disconnected (109 streams echoed)
^C
Interrupted.
```

```text
laptop-mac$ uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
Connected to <REDACTED_PEER_ID> in 299.81 ms
Initial path: RELAY (https://aps1-1.relay.n0.iroh.link./) [checked in 3002 ms]
Progress: 20/100 | Last RTT: 1004.50 ms
Progress: 40/100 | Last RTT: 914.62 ms
Progress: 60/100 | Last RTT: 903.80 ms
Progress: 80/100 | Last RTT: 1003.58 ms
Progress: 100/100 | Last RTT: 995.58 ms

--- iroh P2P Latency Results (64 KiB (65536 B) x 100 hops, warmup=5) ---
Connect time      : 299.81 ms
Path (before)     : RELAY (https://aps1-1.relay.n0.iroh.link./)
Path (after)      : RELAY (https://aps1-1.relay.n0.iroh.link./)
  [note] Traffic stayed on relay; RTT includes relay detour rather than direct P2P.
QUIC path RTT     : 273 ms | Lost packets: 0
Echo RTT (min)    : 881.10 ms
Echo RTT (p50)    : 979.35 ms  (est. 1-way: 489.67 ms)
Echo RTT (p95)    : 1088.30 ms
Echo RTT (p99)    : 1112.52 ms
Echo RTT (max)    : 1145.00 ms
Echo RTT (mean)   : 963.99 ms (stdev: 63.42 ms, est. 1-way: 481.99 ms)
Effective 1-way   : 0.13 MiB/s (1.07 Mbps at p50)
```

### Run 2B: Without VPN — University Server (Sender) → macOS Laptop (Receiver)

```text
laptop-mac$ uv run bench_iroh.py listen
Receiver online.
  Endpoint ID     : <REDACTED_ENDPOINT_ID>
  Home Relay      : https://aps1-1.relay.n0.iroh.link./
  Direct Addrs    : <REDACTED_HOME_PUBLIC_IP>:<PORT>, 192.168.1.x:<PORT>, [<REDACTED_HOME_IPV6_C>]:<PORT>, [<REDACTED_HOME_IPV6_D>]:<PORT>, [<REDACTED_HOME_IPV6_E>]:<PORT>
  Endpoint Ticket : <REDACTED_ENDPOINT_TICKET>

Run on sender:
  uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>

Listening for connections (Ctrl+C to stop)...
[receiver] peer <REDACTED_PEER_ID> disconnected (110 streams echoed)
^C
Interrupted.
```

```text
server$ uv run bench_iroh.py bench <REDACTED_ENDPOINT_TICKET>
Connected to <REDACTED_PEER_ID> in 172.02 ms
Initial path: RELAY (https://aps1-1.relay.n0.iroh.link./) [checked in 3001 ms]
Progress: 20/100 | Last RTT: 799.96 ms
Progress: 40/100 | Last RTT: 899.26 ms
Progress: 60/100 | Last RTT: 999.78 ms
Progress: 80/100 | Last RTT: 900.20 ms
Progress: 100/100 | Last RTT: 799.91 ms

--- iroh P2P Latency Results (64 KiB (65536 B) x 100 hops, warmup=5) ---
Connect time      : 172.02 ms
Path (before)     : RELAY (https://aps1-1.relay.n0.iroh.link./)
Path (after)      : RELAY (https://aps1-1.relay.n0.iroh.link./)
  [note] Traffic stayed on relay; RTT includes relay detour rather than direct P2P.
QUIC path RTT     : 290 ms | Lost packets: 0
Echo RTT (min)    : 799.33 ms
Echo RTT (p50)    : 899.83 ms  (est. 1-way: 449.92 ms)
Echo RTT (p95)    : 999.91 ms
Echo RTT (p99)    : 1100.99 ms
Echo RTT (max)    : 1199.83 ms
Echo RTT (mean)   : 892.94 ms (stdev: 71.37 ms, est. 1-way: 446.47 ms)
Effective 1-way   : 0.14 MiB/s (1.17 Mbps at p50)
```
