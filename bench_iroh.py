"""P2P latency and activation-echo benchmark built on ``iroh`` (>=1.2.0)."""

from __future__ import annotations

import argparse
import asyncio
import ctypes
from dataclasses import dataclass
import math
import os
import statistics
import sys
import time

import iroh

ALPN = b"inference-activation-bench/0"

DEFAULT_SIZE_KB = 64.0
DEFAULT_ITERATIONS = 100
DEFAULT_WARMUP = 5
DEFAULT_UPGRADE_TIMEOUT_S = 3.0
DEFAULT_RELAY_TIMEOUT_S = 15.0
DEFAULT_CONNECT_TIMEOUT_S = 20.0
DEFAULT_MAX_PAYLOAD_MB = 64


def patch_uniffi_buffer_write() -> bool:
    """Replace iroh's byte-by-byte Python FFI buffer copy with ``ctypes.memmove``.

    In ``iroh==1.2.0``, UniFFI's generated ``_UniffiRustBufferBuilder.write``
    loops in pure Python over every byte of an outgoing payload (~19 ms per
    64 KiB write, adding ~38 ms of artificial CPU overhead per echo RTT).
    Replacing it with ``ctypes.memmove`` keeps the transfer in C/native memory.

    Returns ``True`` if the fast write path is active (newly patched or already
    patched), or ``False`` if the expected UniFFI internals are unavailable.
    """
    iroh_ffi = getattr(iroh, "iroh_ffi", None)
    builder_cls = getattr(iroh_ffi, "_UniffiRustBufferBuilder", None)
    if builder_cls is None:
        return False

    current_write = getattr(builder_cls, "write", None)
    if getattr(current_write, "_iroh_memmove_patched", False):
        return True
    if not hasattr(builder_cls, "_reserve") or current_write is None:
        return False

    def _fast_write(self: object, value: bytes | bytearray | memoryview) -> None:
        buf = value if isinstance(value, bytes) else bytes(value)
        n = len(buf)
        if n == 0:
            return
        with self._reserve(n):  # type: ignore[attr-defined]
            # Read rbuf.data inside _reserve because reallocation may move the pointer.
            base_addr = ctypes.cast(self.rbuf.data, ctypes.c_void_p).value  # type: ignore[attr-defined]
            if base_addr is None:
                raise RuntimeError("UniFFI RustBuffer data pointer is NULL")
            ctypes.memmove(base_addr + self.rbuf.len, buf, n)  # type: ignore[attr-defined]

    _fast_write._iroh_memmove_patched = True  # type: ignore[attr-defined]
    builder_cls.write = _fast_write
    return True


@dataclass(frozen=True)
class PathInfo:
    """Snapshot of the active transport path for an ``iroh.Connection``."""

    mode: str
    remote_addr: str
    rtt_ms: int | None
    lost_packets: int


@dataclass(frozen=True)
class LatencyStats:
    """Summary statistics (in milliseconds) over measured echo round-trips."""

    count: int
    min_ms: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    mean_ms: float
    stdev_ms: float


@dataclass(frozen=True)
class BenchmarkResult:
    """Complete output of a sender benchmark run."""

    payload_bytes: int
    iterations: int
    warmup: int
    connect_ms: float
    path_before: PathInfo
    path_after: PathInfo
    quic_rtt_ms: int | None
    lost_packets: int
    stats: LatencyStats


def build_endpoint_options(
    *, use_relay: bool, alpns: list[bytes] | None = None
) -> iroh.EndpointOptions:
    """Construct ``iroh.EndpointOptions`` using n0 relay+discovery or minimal preset."""
    preset = iroh.preset_n0() if use_relay else iroh.preset_minimal()
    if alpns is None:
        return iroh.EndpointOptions(preset=preset)
    return iroh.EndpointOptions(preset=preset, alpns=alpns)


async def wait_for_online(endpoint: iroh.Endpoint, timeout_s: float) -> bool:
    """Wait up to ``timeout_s`` seconds for the endpoint's home relay to come online."""
    if timeout_s <= 0:
        return False
    try:
        await asyncio.wait_for(endpoint.online(), timeout=timeout_s)
        return True
    except TimeoutError:
        return False


def parse_remote_addr(target: str) -> iroh.EndpointAddr:
    """Parse an ``EndpointTicket`` string or raw ``EndpointId`` string."""
    cleaned = target.strip()
    if not cleaned:
        raise ValueError("Remote target must not be empty.")

    try:
        return iroh.EndpointTicket.from_string(cleaned).endpoint_addr()
    except iroh.IrohError:
        pass

    try:
        endpoint_id = iroh.EndpointId.from_string(cleaned)
    except iroh.IrohError as exc:
        raise ValueError(
            "Invalid peer target: expected an iroh EndpointTicket or EndpointId."
        ) from exc

    return iroh.EndpointAddr(endpoint_id, None, [])


def inspect_selected_path(conn: iroh.Connection) -> PathInfo:
    """Inspect ``conn.paths()`` and classify the currently selected network path."""
    paths = conn.paths()
    if not paths:
        conn_stats = conn.stats()
        return PathInfo(
            mode="UNKNOWN",
            remote_addr="-",
            rtt_ms=conn.rtt(),
            lost_packets=conn_stats.lost_packets,
        )

    selected = next((p for p in paths if p.is_selected), paths[0])
    if selected.is_ip:
        mode = "DIRECT"
    elif selected.is_relay:
        mode = "RELAY"
    else:
        mode = "UNKNOWN"

    return PathInfo(
        mode=mode,
        remote_addr=selected.remote_addr,
        rtt_ms=selected.rtt_ms,
        lost_packets=selected.stats.lost_packets,
    )


async def echo_once(conn: iroh.Connection, payload: bytes) -> float:
    """Send ``payload`` over a fresh bidirectional QUIC stream and verify its echo.

    Returns the round-trip time in milliseconds measured strictly around stream
    creation, transmission, and full echo reception.
    """
    t0 = time.perf_counter()
    bi = await conn.open_bi()
    send = bi.send()
    recv = bi.recv()
    await send.write_all(payload)
    await send.finish()
    echoed = await recv.read_to_end(len(payload) + 1)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    if echoed != payload:
        raise ValueError(
            f"Echo payload mismatch: sent {len(payload)} bytes, received {len(echoed)} bytes"
        )
    return elapsed_ms


async def wait_for_direct_path(
    conn: iroh.Connection, timeout_s: float
) -> tuple[PathInfo, float]:
    """Wait up to ``timeout_s`` for UDP hole punching to upgrade to a direct IP path.

    Periodically sends small 64-byte echo probes so bidirectional traffic keeps
    path discovery/hole punching active instead of sleeping passively.
    """
    t_start = time.perf_counter()
    info = inspect_selected_path(conn)
    if info.mode == "DIRECT" or timeout_s <= 0:
        return info, 0.0

    deadline = t_start + timeout_s
    next_probe = t_start
    probe_payload = b"p" * 64

    while True:
        now = time.perf_counter()
        if now >= deadline:
            break
        if now >= next_probe:
            await echo_once(conn, probe_payload)
            next_probe = time.perf_counter() + 0.5
        info = inspect_selected_path(conn)
        if info.mode == "DIRECT":
            return info, (time.perf_counter() - t_start) * 1000.0
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            break
        await asyncio.sleep(min(0.1, remaining))

    return inspect_selected_path(conn), (time.perf_counter() - t_start) * 1000.0


def percentile(sorted_values: list[float], p: float) -> float:
    """Compute linear-interpolated percentile ``p`` in ``[0, 100]`` on sorted values."""
    if not sorted_values:
        raise ValueError("Cannot compute percentile of an empty list.")
    if not 0.0 <= p <= 100.0:
        raise ValueError(f"Percentile must be in [0, 100], got {p}.")
    if len(sorted_values) == 1:
        return float(sorted_values[0])

    rank = (p / 100.0) * (len(sorted_values) - 1)
    lo = math.floor(rank)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = rank - lo
    return sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo])


def compute_stats(samples_ms: list[float]) -> LatencyStats:
    """Compute latency summary statistics over one or more RTT samples (ms)."""
    if not samples_ms:
        raise ValueError("Cannot compute stats from an empty sample list.")
    ordered = sorted(samples_ms)
    return LatencyStats(
        count=len(ordered),
        min_ms=ordered[0],
        p50_ms=percentile(ordered, 50.0),
        p95_ms=percentile(ordered, 95.0),
        p99_ms=percentile(ordered, 99.0),
        max_ms=ordered[-1],
        mean_ms=statistics.fmean(ordered),
        stdev_ms=statistics.stdev(ordered) if len(ordered) >= 2 else 0.0,
    )


def _format_size(num_bytes: int) -> str:
    if num_bytes >= 1024 and num_bytes % 1024 == 0:
        return f"{num_bytes // 1024} KiB ({num_bytes} B)"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.2f} KiB ({num_bytes} B)"
    return f"{num_bytes} B"


def format_results(result: BenchmarkResult) -> str:
    """Format a ``BenchmarkResult`` as a concise human-readable report."""
    s = result.stats
    lines = [
        "",
        f"--- iroh P2P Latency Results ({_format_size(result.payload_bytes)} x {result.iterations} hops, warmup={result.warmup}) ---",
        f"Connect time      : {result.connect_ms:.2f} ms",
        f"Path (before)     : {result.path_before.mode} ({result.path_before.remote_addr})",
        f"Path (after)      : {result.path_after.mode} ({result.path_after.remote_addr})",
    ]
    if result.path_after.mode == "RELAY":
        lines.append(
            "  [note] Traffic stayed on relay; RTT includes relay detour rather than direct P2P."
        )
    quic_rtt_str = f"{result.quic_rtt_ms} ms" if result.quic_rtt_ms is not None else "n/a"
    lines.extend(
        [
            f"QUIC path RTT     : {quic_rtt_str} | Lost packets: {result.lost_packets}",
            f"Echo RTT (min)    : {s.min_ms:.2f} ms",
            f"Echo RTT (p50)    : {s.p50_ms:.2f} ms  (est. 1-way: {s.p50_ms / 2.0:.2f} ms)",
            f"Echo RTT (p95)    : {s.p95_ms:.2f} ms",
            f"Echo RTT (p99)    : {s.p99_ms:.2f} ms",
            f"Echo RTT (max)    : {s.max_ms:.2f} ms",
            f"Echo RTT (mean)   : {s.mean_ms:.2f} ms (stdev: {s.stdev_ms:.2f} ms, est. 1-way: {s.mean_ms / 2.0:.2f} ms)",
        ]
    )
    if s.p50_ms > 0:
        one_way_s = s.p50_ms / 2000.0
        mb_per_s = (result.payload_bytes / (1024 * 1024)) / one_way_s
        mbps = (result.payload_bytes * 8.0 / 1_000_000.0) / one_way_s
        lines.append(f"Effective 1-way   : {mb_per_s:.2f} MiB/s ({mbps:.2f} Mbps at p50)")
    return "\n".join(lines)


async def bind_receiver(
    *, use_relay: bool = True, relay_timeout_s: float = DEFAULT_RELAY_TIMEOUT_S
) -> tuple[iroh.Endpoint, iroh.EndpointTicket, bool]:
    """Bind a listening endpoint with ``ALPN`` registered and build its ticket."""
    options = build_endpoint_options(use_relay=use_relay, alpns=[ALPN])
    endpoint = await iroh.Endpoint.bind(options)
    is_online = False
    if use_relay:
        is_online = await wait_for_online(endpoint, relay_timeout_s)
    ticket = iroh.EndpointTicket.from_addr(endpoint.addr())
    return endpoint, ticket, is_online


async def handle_connection(conn: iroh.Connection, max_payload_bytes: int) -> int:
    """Echo all incoming bidirectional streams on ``conn`` until it closes."""
    echoed_count = 0
    while True:
        try:
            bi = await conn.accept_bi()
        except iroh.IrohError as exc:
            if (
                conn.close_reason() is None
                and exc.kind() != iroh.IrohErrorKind.CONNECTION
            ):
                print(
                    f"[receiver] accept_bi error ({exc.kind()}): {exc.message()}",
                    file=sys.stderr,
                    flush=True,
                )
            break

        try:
            data = await bi.recv().read_to_end(max_payload_bytes)
            await bi.send().write_all(data)
            await bi.send().finish()
            echoed_count += 1
        except iroh.IrohError as exc:
            if (
                conn.close_reason() is None
                and exc.kind() != iroh.IrohErrorKind.CONNECTION
            ):
                print(
                    f"[receiver] stream error ({exc.kind()}): {exc.message()}",
                    file=sys.stderr,
                    flush=True,
                )
            break
    return echoed_count


async def _accept_and_serve(
    incoming: iroh.Incoming, max_payload_bytes: int
) -> None:
    try:
        accepting = await incoming.accept()
        conn = await accepting.connect()
    except iroh.IrohError as exc:
        print(
            f"[receiver] handshake failed ({exc.kind()}): {exc.message()}",
            file=sys.stderr,
            flush=True,
        )
        return

    peer_short = conn.remote_id().fmt_short()
    echoed = await handle_connection(conn, max_payload_bytes)
    print(f"[receiver] peer {peer_short} disconnected ({echoed} streams echoed)", flush=True)


async def serve_receiver(
    endpoint: iroh.Endpoint,
    *,
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_MB * 1024 * 1024,
) -> None:
    """Accept incoming connections on ``endpoint`` until ``endpoint.close()``."""
    tasks: set[asyncio.Task[None]] = set()
    try:
        while True:
            incoming = await endpoint.accept_next()
            if incoming is None:
                break
            task = asyncio.create_task(_accept_and_serve(incoming, max_payload_bytes))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
    finally:
        for task in list(tasks):
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if not endpoint.is_closed():
            await endpoint.close()


async def run_receiver(
    *,
    use_relay: bool = True,
    relay_timeout_s: float = DEFAULT_RELAY_TIMEOUT_S,
    max_payload_mb: int = DEFAULT_MAX_PAYLOAD_MB,
) -> None:
    """Start the echo receiver and print the ticket/command for the sender."""
    if max_payload_mb < 1:
        raise ValueError("--max-payload-mb must be at least 1.")

    endpoint, ticket, is_online = await bind_receiver(
        use_relay=use_relay, relay_timeout_s=relay_timeout_s
    )
    addr = endpoint.addr()
    relay_url = addr.relay_url() or ("none (timed out)" if use_relay and not is_online else "disabled")
    direct_addrs = ", ".join(addr.direct_addresses()) or "none"
    ticket_str = str(ticket)
    relay_flag = "" if use_relay else " --no-relay"

    print("Receiver online.", flush=True)
    print(f"  Endpoint ID     : {addr.id()}", flush=True)
    print(f"  Home Relay      : {relay_url}", flush=True)
    print(f"  Direct Addrs    : {direct_addrs}", flush=True)
    print(f"  Endpoint Ticket : {ticket_str}", flush=True)
    print("", flush=True)
    print("Run on sender:", flush=True)
    print(f"  uv run bench_iroh.py bench {ticket_str}{relay_flag}", flush=True)
    print("", flush=True)
    print("Listening for connections (Ctrl+C to stop)...", flush=True)

    await serve_receiver(endpoint, max_payload_bytes=max_payload_mb * 1024 * 1024)


async def run_sender(
    target: str,
    *,
    payload_bytes: int = int(DEFAULT_SIZE_KB) * 1024,
    iterations: int = DEFAULT_ITERATIONS,
    warmup: int = DEFAULT_WARMUP,
    upgrade_timeout_s: float = DEFAULT_UPGRADE_TIMEOUT_S,
    use_relay: bool = True,
    relay_timeout_s: float = DEFAULT_RELAY_TIMEOUT_S,
    connect_timeout_s: float = DEFAULT_CONNECT_TIMEOUT_S,
    quiet: bool = False,
) -> BenchmarkResult:
    """Connect to a receiver and measure echo RTTs over bidirectional QUIC streams."""
    if payload_bytes < 1:
        raise ValueError("Payload size must be at least 1 byte.")
    if iterations < 1:
        raise ValueError("Iterations must be at least 1.")
    if warmup < 0:
        raise ValueError("Warmup count cannot be negative.")
    if upgrade_timeout_s < 0:
        raise ValueError("Upgrade timeout cannot be negative.")
    if connect_timeout_s <= 0:
        raise ValueError("Connect timeout must be positive.")

    remote_addr = parse_remote_addr(target)
    endpoint = await iroh.Endpoint.bind(build_endpoint_options(use_relay=use_relay))

    try:
        if use_relay:
            online = await wait_for_online(endpoint, relay_timeout_s)
            if not online and not quiet:
                print(
                    f"[sender] warning: home relay did not come online within {relay_timeout_s:.1f}s; continuing anyway.",
                    flush=True,
                )

        t_conn = time.perf_counter()
        conn = await asyncio.wait_for(
            endpoint.connect(remote_addr, ALPN),
            timeout=connect_timeout_s,
        )
        connect_ms = (time.perf_counter() - t_conn) * 1000.0
        if not quiet:
            print(
                f"Connected to {conn.remote_id().fmt_short()} in {connect_ms:.2f} ms",
                flush=True,
            )

        try:
            upgraded_path, wait_ms = await wait_for_direct_path(conn, upgrade_timeout_s)
            if not quiet:
                print(
                    f"Initial path: {upgraded_path.mode} ({upgraded_path.remote_addr}) "
                    f"[checked in {wait_ms:.0f} ms]",
                    flush=True,
                )

            payload = os.urandom(payload_bytes)
            for _ in range(warmup):
                await echo_once(conn, payload)

            path_before = inspect_selected_path(conn)
            rtts_ms: list[float] = []
            progress_step = max(1, iterations // 5)

            for idx in range(iterations):
                rtt_ms = await echo_once(conn, payload)
                rtts_ms.append(rtt_ms)
                if not quiet and (
                    (idx + 1) % progress_step == 0 or idx + 1 == iterations
                ):
                    print(
                        f"Progress: {idx + 1}/{iterations} | Last RTT: {rtt_ms:.2f} ms",
                        flush=True,
                    )

            path_after = inspect_selected_path(conn)
            quic_rtt_ms = conn.rtt()
            lost_packets = conn.stats().lost_packets
            stats = compute_stats(rtts_ms)

            return BenchmarkResult(
                payload_bytes=payload_bytes,
                iterations=iterations,
                warmup=warmup,
                connect_ms=connect_ms,
                path_before=path_before,
                path_after=path_after,
                quic_rtt_ms=quic_rtt_ms,
                lost_packets=lost_packets,
                stats=stats,
            )
        finally:
            conn.close(0, b"done")
    finally:
        if not endpoint.is_closed():
            await endpoint.close()


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for ``bench_iroh.py``."""
    parser = argparse.ArgumentParser(
        prog="bench_iroh.py",
        description="Measure P2P QUIC echo latency between two nodes using iroh.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    listen_p = subparsers.add_parser(
        "listen", help="Start echo receiver and print connection ticket."
    )
    listen_p.add_argument(
        "--no-relay",
        action="store_true",
        help="Disable n0 relays/discovery (direct LAN/loopback testing only).",
    )
    listen_p.add_argument(
        "--relay-timeout",
        type=float,
        default=DEFAULT_RELAY_TIMEOUT_S,
        help=f"Seconds to wait for home relay (default: {DEFAULT_RELAY_TIMEOUT_S}).",
    )
    listen_p.add_argument(
        "--max-payload-mb",
        type=int,
        default=DEFAULT_MAX_PAYLOAD_MB,
        help=f"Maximum accepted stream payload in MiB (default: {DEFAULT_MAX_PAYLOAD_MB}).",
    )

    bench_p = subparsers.add_parser(
        "bench", help="Connect to receiver and measure echo RTT."
    )
    bench_p.add_argument(
        "target",
        help="Receiver EndpointTicket or EndpointId printed by `listen`.",
    )
    size_group = bench_p.add_mutually_exclusive_group()
    size_group.add_argument(
        "--size-kb",
        type=float,
        default=None,
        help=f"Payload size in KiB (default: {DEFAULT_SIZE_KB:g}).",
    )
    size_group.add_argument(
        "--bytes",
        type=int,
        default=None,
        help="Exact payload size in bytes (e.g. 64 for wire propagation latency).",
    )
    bench_p.add_argument(
        "-n",
        "--iterations",
        type=int,
        default=DEFAULT_ITERATIONS,
        help=f"Number of timed echo iterations (default: {DEFAULT_ITERATIONS}).",
    )
    bench_p.add_argument(
        "--warmup",
        type=int,
        default=DEFAULT_WARMUP,
        help=f"Number of untimed warmup iterations (default: {DEFAULT_WARMUP}).",
    )
    bench_p.add_argument(
        "--upgrade-timeout",
        type=float,
        default=DEFAULT_UPGRADE_TIMEOUT_S,
        help=f"Max seconds to probe for direct UDP path upgrade (default: {DEFAULT_UPGRADE_TIMEOUT_S}).",
    )
    bench_p.add_argument(
        "--relay-timeout",
        type=float,
        default=DEFAULT_RELAY_TIMEOUT_S,
        help=f"Seconds to wait for home relay (default: {DEFAULT_RELAY_TIMEOUT_S}).",
    )
    bench_p.add_argument(
        "--connect-timeout",
        type=float,
        default=DEFAULT_CONNECT_TIMEOUT_S,
        help=f"Seconds to wait for initial QUIC connection (default: {DEFAULT_CONNECT_TIMEOUT_S}).",
    )
    bench_p.add_argument(
        "--no-relay",
        action="store_true",
        help="Disable n0 relays/discovery (direct LAN/loopback testing only).",
    )

    return parser


async def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint: configure UniFFI event loop, apply FFI patch, and run command."""
    iroh.iroh_ffi.uniffi_set_event_loop(asyncio.get_running_loop())
    patch_uniffi_buffer_write()

    args = build_parser().parse_args(argv)
    use_relay = not args.no_relay

    if args.command == "listen":
        await run_receiver(
            use_relay=use_relay,
            relay_timeout_s=args.relay_timeout,
            max_payload_mb=args.max_payload_mb,
        )
        return 0

    if args.bytes is not None:
        payload_bytes = args.bytes
    else:
        size_kb = DEFAULT_SIZE_KB if args.size_kb is None else args.size_kb
        if size_kb <= 0:
            raise ValueError("--size-kb must be greater than 0.")
        payload_bytes = round(size_kb * 1024)

    result = await run_sender(
        args.target,
        payload_bytes=payload_bytes,
        iterations=args.iterations,
        warmup=args.warmup,
        upgrade_timeout_s=args.upgrade_timeout,
        use_relay=use_relay,
        relay_timeout_s=args.relay_timeout,
        connect_timeout_s=args.connect_timeout,
    )
    print(format_results(result))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        raise SystemExit(130)
    except (ValueError, TimeoutError, iroh.IrohError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
