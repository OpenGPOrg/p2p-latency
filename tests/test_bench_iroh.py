"""Unit and loopback integration tests for ``bench_iroh.py``."""

from __future__ import annotations

import asyncio
import os
import time
import unittest

import iroh
from iroh import iroh_ffi

import bench_iroh


class TestUniffiBufferPatch(unittest.TestCase):
    """Tests for the ``ctypes.memmove`` UniFFI write patch."""

    def test_patch_is_idempotent(self) -> None:
        self.assertTrue(bench_iroh.patch_uniffi_buffer_write())
        self.assertTrue(bench_iroh.patch_uniffi_buffer_write())

    def test_roundtrip_buffer_variants_and_reallocation(self) -> None:
        bench_iroh.patch_uniffi_buffer_write()
        raw_64k = os.urandom(64 * 1024)
        mv_source = bytearray(b"prefix-" + b"abc123" * 300 + b"-suffix")
        mv_slice = memoryview(mv_source)[7:-7]

        cases: list[tuple[bytes | bytearray | memoryview, bytes]] = [
            (b"", b""),
            (b"hello iroh", b"hello iroh"),
            (raw_64k, raw_64k),
            (bytearray(b"bytearray-payload"), b"bytearray-payload"),
            (mv_slice, bytes(mv_slice)),
        ]

        for inp, expected in cases:
            builder = iroh_ffi._UniffiRustBufferBuilder()
            builder.write(inp)
            rbuf = builder.finalize()
            try:
                stream = iroh_ffi._UniffiRustBufferStream.from_rust_buffer(rbuf)
                actual = stream.read(len(expected))
                self.assertEqual(actual, expected)
                self.assertEqual(stream.remaining(), 0)
            finally:
                rbuf.free()

        # Multiple writes across _reserve() reallocations
        chunks = [b"A" * 8, b"B" * 1024, b"C" * 32768, b"D" * 17]
        builder = iroh_ffi._UniffiRustBufferBuilder()
        for chunk in chunks:
            builder.write(chunk)
        rbuf = builder.finalize()
        try:
            joined = b"".join(chunks)
            stream = iroh_ffi._UniffiRustBufferStream.from_rust_buffer(rbuf)
            self.assertEqual(stream.read(len(joined)), joined)
            self.assertEqual(stream.remaining(), 0)
        finally:
            rbuf.free()

    def test_64k_write_is_fast(self) -> None:
        bench_iroh.patch_uniffi_buffer_write()
        payload = os.urandom(64 * 1024)
        # Warm up once, then measure 10 writes (unpatched took ~19ms per write)
        for _ in range(2):
            b = iroh_ffi._UniffiRustBufferBuilder()
            b.write(payload)
            b.finalize().free()

        t0 = time.perf_counter()
        for _ in range(10):
            b = iroh_ffi._UniffiRustBufferBuilder()
            b.write(payload)
            b.finalize().free()
        per_write_ms = ((time.perf_counter() - t0) * 1000.0) / 10.0
        self.assertLess(per_write_ms, 5.0)


class TestStatsAndParsing(unittest.TestCase):
    """Tests for percentile/stats math and remote target parsing."""

    def test_percentile_and_stats_edge_cases(self) -> None:
        s1 = bench_iroh.compute_stats([12.5])
        self.assertEqual(s1.count, 1)
        self.assertEqual(s1.min_ms, 12.5)
        self.assertEqual(s1.p50_ms, 12.5)
        self.assertEqual(s1.p95_ms, 12.5)
        self.assertEqual(s1.p99_ms, 12.5)
        self.assertEqual(s1.max_ms, 12.5)
        self.assertEqual(s1.mean_ms, 12.5)
        self.assertEqual(s1.stdev_ms, 0.0)

        s2 = bench_iroh.compute_stats([20.0, 10.0])
        self.assertEqual(s2.min_ms, 10.0)
        self.assertEqual(s2.p50_ms, 15.0)
        self.assertEqual(s2.p95_ms, 19.5)
        self.assertEqual(s2.max_ms, 20.0)

        samples = [float(i) for i in range(1, 101)]
        s100 = bench_iroh.compute_stats(samples)
        self.assertEqual(s100.count, 100)
        self.assertAlmostEqual(s100.p50_ms, 50.5)
        self.assertAlmostEqual(s100.p95_ms, 95.05)
        self.assertAlmostEqual(s100.p99_ms, 99.01)

    def test_compute_stats_empty_raises(self) -> None:
        with self.assertRaises(ValueError):
            bench_iroh.compute_stats([])

    def test_parse_remote_addr_rejects_invalid(self) -> None:
        for bad in ("", "   ", "not-a-valid-ticket-or-id", "{}"):
            with self.assertRaises(ValueError):
                bench_iroh.parse_remote_addr(bad)


class TestIrohLoopbackIntegration(unittest.IsolatedAsyncioTestCase):
    """End-to-end loopback echo tests using real ``iroh`` endpoints."""

    async def test_loopback_echo_and_clean_shutdown(self) -> None:
        iroh_ffi.uniffi_set_event_loop(asyncio.get_running_loop())
        self.assertTrue(bench_iroh.patch_uniffi_buffer_write())

        endpoint, ticket, is_online = await bench_iroh.bind_receiver(use_relay=False)
        self.assertFalse(is_online)
        ticket_str = str(ticket)
        id_str = str(endpoint.addr().id())

        # Both ticket and bare endpoint ID must parse cleanly.
        self.assertEqual(str(bench_iroh.parse_remote_addr(ticket_str).id()), id_str)
        self.assertEqual(str(bench_iroh.parse_remote_addr(id_str).id()), id_str)

        server_task = asyncio.create_task(bench_iroh.serve_receiver(endpoint))
        try:
            res_64k = await bench_iroh.run_sender(
                ticket_str,
                payload_bytes=64 * 1024,
                iterations=10,
                warmup=2,
                use_relay=False,
                quiet=True,
            )
            self.assertEqual(res_64k.path_after.mode, "DIRECT")
            self.assertEqual(res_64k.stats.count, 10)
            self.assertLess(res_64k.stats.p50_ms, 25.0)
            self.assertEqual(res_64k.lost_packets, 0)

            formatted = bench_iroh.format_results(res_64k)
            for token in ("DIRECT", "p50", "p95", "p99"):
                self.assertIn(token, formatted)

            # Second sequential client verifies multi-client receiver durability.
            res_64b = await bench_iroh.run_sender(
                ticket_str,
                payload_bytes=64,
                iterations=5,
                warmup=1,
                use_relay=False,
                quiet=True,
            )
            self.assertEqual(res_64b.path_after.mode, "DIRECT")
            self.assertEqual(res_64b.stats.count, 5)
            self.assertEqual(res_64b.lost_packets, 0)
        finally:
            await endpoint.close()
            await asyncio.wait_for(server_task, timeout=5.0)


if __name__ == "__main__":
    unittest.main()
