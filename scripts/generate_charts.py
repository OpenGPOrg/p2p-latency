"""Generate self-contained, dark-mode-safe SVG summary charts for ``reports/SUMMARY.md``."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape


@dataclass(frozen=True)
class RunMetric:
    """Measured benchmark metrics for one 64 KiB x 100-hop iroh run."""

    label: str
    experiment: str
    tier: str  # "direct_lan" | "direct_vpn" | "relay"
    quic_rtt_ms: int
    min_ms: float
    p50_ms: float
    p95_ms: float
    max_ms: float
    mean_ms: float
    stdev_ms: float
    one_way_ms: float
    mbps: float
    lost_packets: int


RUNS: tuple[RunMetric, ...] = (
    RunMetric(
        label="Same Local Wi-Fi",
        experiment="Exp 001 · Run 1 (DIRECT)",
        tier="direct_lan",
        quic_rtt_ms=11,
        min_ms=28.71,
        p50_ms=35.58,
        p95_ms=91.11,
        max_ms=132.46,
        mean_ms=44.13,
        stdev_ms=20.26,
        one_way_ms=17.79,
        mbps=29.47,
        lost_packets=0,
    ),
    RunMetric(
        label="Campus VPN (Client -> Server)",
        experiment="Exp 002 · Run 1A (DIRECT overlay)",
        tier="direct_vpn",
        quic_rtt_ms=103,
        min_ms=182.64,
        p50_ms=220.56,
        p95_ms=273.37,
        max_ms=346.88,
        mean_ms=223.64,
        stdev_ms=27.64,
        one_way_ms=110.28,
        mbps=4.75,
        lost_packets=27,
    ),
    RunMetric(
        label="Campus VPN (Server -> Client)",
        experiment="Exp 002 · Run 1B (DIRECT overlay)",
        tier="direct_vpn",
        quic_rtt_ms=90,
        min_ms=174.96,
        p50_ms=225.25,
        p95_ms=325.89,
        max_ms=505.03,
        mean_ms=240.94,
        stdev_ms=50.79,
        one_way_ms=112.62,
        mbps=4.66,
        lost_packets=871,
    ),
    RunMetric(
        label="Campus No-VPN (Server -> Client)",
        experiment="Exp 002 · Run 2B (RELAY aps1-1)",
        tier="relay",
        quic_rtt_ms=290,
        min_ms=799.33,
        p50_ms=899.83,
        p95_ms=999.91,
        max_ms=1199.83,
        mean_ms=892.94,
        stdev_ms=71.37,
        one_way_ms=449.92,
        mbps=1.17,
        lost_packets=0,
    ),
    RunMetric(
        label="Campus No-VPN (Client -> Server)",
        experiment="Exp 002 · Run 2A (RELAY aps1-1)",
        tier="relay",
        quic_rtt_ms=273,
        min_ms=881.10,
        p50_ms=979.35,
        p95_ms=1088.30,
        max_ms=1145.00,
        mean_ms=963.99,
        stdev_ms=63.42,
        one_way_ms=489.67,
        mbps=1.07,
        lost_packets=0,
    ),
    RunMetric(
        label="Wi-Fi <-> Mobile Hotspot",
        experiment="Exp 001 · Run 2 (RELAY aps1-1)",
        tier="relay",
        quic_rtt_ms=413,
        min_ms=897.72,
        p50_ms=1044.22,
        p95_ms=1283.77,
        max_ms=1543.88,
        mean_ms=1063.99,
        stdev_ms=115.75,
        one_way_ms=522.11,
        mbps=1.00,
        lost_packets=0,
    ),
)

TIER_COLORS = {
    "direct_lan": "#16a34a",
    "direct_vpn": "#2563eb",
    "relay": "#dc2626",
}

QUIC_COLOR = "#64748b"
TEXT_PRIMARY = "#0f172a"
TEXT_SECONDARY = "#475569"
TEXT_MUTED = "#64748b"
GRID_COLOR = "#e2e8f0"
ROW_ALT_BG = "#f8fafc"
FONT_STACK = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def _svg_header(width: int, height: int, title: str, subtitle: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" font-family="{FONT_STACK}">',
        f'  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="10" '
        f'fill="#ffffff" stroke="{GRID_COLOR}" stroke-width="1.5"/>',
        f'  <text x="28" y="34" font-size="18.5" font-weight="700" fill="{TEXT_PRIMARY}">'
        f"{escape(title)}</text>",
        f'  <text x="28" y="54" font-size="12.5" fill="{TEXT_SECONDARY}">'
        f"{escape(subtitle)}</text>",
    ]


def _draw_row_label(
    lines: list[str], x_right: int, cy: float, metric: RunMetric
) -> None:
    lines.append(
        f'  <text x="{x_right}" y="{cy - 3:.1f}" text-anchor="end" font-size="12.5" '
        f'font-weight="600" fill="{TEXT_PRIMARY}">{escape(metric.label)}</text>'
    )
    lines.append(
        f'  <text x="{x_right}" y="{cy + 12:.1f}" text-anchor="end" font-size="11" '
        f'fill="{TEXT_MUTED}">{escape(metric.experiment)}</text>'
    )


def build_latency_distribution_svg() -> str:
    """Build Chart 1: Echo RTT p50 bars + min-max whiskers + p95 diamonds."""
    w, h = 980, 470
    x0, x1 = 290, 770
    plot_w = x1 - x0
    axis_max = 1600.0
    y_top, row_h = 108, 52
    y_bot = y_top + len(RUNS) * row_h

    def sx(val: float) -> float:
        return x0 + (val / axis_max) * plot_w

    lines = _svg_header(
        w,
        h,
        "64 KiB Echo RTT Distribution Across Network Topologies",
        "iroh 1.2.0 | 100 timed hops, warmup=5 | Bar = p50 median, Whisker = min-max, Diamond = p95",
    )

    # Legend
    ly = 77
    legend_items = [
        (28, TIER_COLORS["direct_lan"], "DIRECT (Local LAN)"),
        (188, TIER_COLORS["direct_vpn"], "DIRECT (SoftEther VPN Overlay)"),
        (428, TIER_COLORS["relay"], "RELAY (aps1-1 Singapore)"),
    ]
    for lx, color, text in legend_items:
        lines.append(
            f'  <rect x="{lx}" y="{ly - 10}" width="12" height="12" rx="2.5" fill="{color}"/>'
        )
        lines.append(
            f'  <text x="{lx + 18}" y="{ly}" font-size="11.5" fill="{TEXT_SECONDARY}">'
            f"{escape(text)}</text>"
        )
    # Whisker & diamond legend indicators
    lines.append(
        f'  <line x1="632" y1="{ly - 4}" x2="648" y2="{ly - 4}" stroke="{TEXT_PRIMARY}" stroke-width="2"/>'
    )
    lines.append(
        f'  <line x1="632" y1="{ly - 8}" x2="632" y2="{ly}" stroke="{TEXT_PRIMARY}" stroke-width="2"/>'
    )
    lines.append(
        f'  <line x1="648" y1="{ly - 8}" x2="648" y2="{ly}" stroke="{TEXT_PRIMARY}" stroke-width="2"/>'
    )
    lines.append(
        f'  <text x="654" y="{ly}" font-size="11.5" fill="{TEXT_SECONDARY}">min-max</text>'
    )
    dx, dy = 735, ly - 4
    lines.append(
        f'  <polygon points="{dx},{dy - 5.5} {dx + 5.5},{dy} {dx},{dy + 5.5} {dx - 5.5},{dy}" '
        f'fill="{TEXT_PRIMARY}" stroke="#ffffff" stroke-width="1.2"/>'
    )
    lines.append(
        f'  <text x="746" y="{ly}" font-size="11.5" fill="{TEXT_SECONDARY}">p95</text>'
    )

    # Alternating row shading and gridlines
    for idx in range(len(RUNS)):
        if idx % 2 == 1:
            ry = y_top + idx * row_h
            lines.append(
                f'  <rect x="{x0}" y="{ry}" width="{plot_w}" height="{row_h}" fill="{ROW_ALT_BG}"/>'
            )

    for tick in range(0, 1601, 200):
        tx = sx(tick)
        stroke = "#94a3b8" if tick == 0 else GRID_COLOR
        lines.append(
            f'  <line x1="{tx:.1f}" y1="{y_top}" x2="{tx:.1f}" y2="{y_bot}" '
            f'stroke="{stroke}" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{tx:.1f}" y="{y_bot + 16}" text-anchor="middle" font-size="11" '
            f'fill="{TEXT_MUTED}">{tick}</text>'
        )
    lines.append(
        f'  <line x1="{x0}" y1="{y_bot}" x2="{x1}" y2="{y_bot}" stroke="#94a3b8" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{(x0 + x1) / 2:.1f}" y="{y_bot + 35}" text-anchor="middle" font-size="11.5" '
        f'font-weight="600" fill="{TEXT_SECONDARY}">Echo Round-Trip Latency (ms)</text>'
    )

    # Data rows
    for idx, m in enumerate(RUNS):
        cy = y_top + idx * row_h + row_h / 2
        color = TIER_COLORS[m.tier]
        _draw_row_label(lines, x0 - 15, cy, m)

        bar_w = max(2.0, sx(m.p50_ms) - x0)
        lines.append(
            f'  <rect x="{x0}" y="{cy - 10:.1f}" width="{bar_w:.1f}" height="20" rx="4" '
            f'fill="{color}" fill-opacity="0.85"/>'
        )

        xmin, xmax, xp95 = sx(m.min_ms), sx(m.max_ms), sx(m.p95_ms)
        lines.append(
            f'  <line x1="{xmin:.1f}" y1="{cy:.1f}" x2="{xmax:.1f}" y2="{cy:.1f}" '
            f'stroke="{TEXT_PRIMARY}" stroke-width="2"/>'
        )
        for cap_x in (xmin, xmax):
            lines.append(
                f'  <line x1="{cap_x:.1f}" y1="{cy - 5.5:.1f}" x2="{cap_x:.1f}" y2="{cy + 5.5:.1f}" '
                f'stroke="{TEXT_PRIMARY}" stroke-width="2"/>'
            )
        lines.append(
            f'  <polygon points="{xp95:.1f},{cy - 5.5:.1f} {xp95 + 5.5:.1f},{cy:.1f} '
            f'{xp95:.1f},{cy + 5.5:.1f} {xp95 - 5.5:.1f},{cy:.1f}" '
            f'fill="{TEXT_PRIMARY}" stroke="#ffffff" stroke-width="1.5"/>'
        )

        lines.append(
            f'  <text x="{x1 + 15}" y="{cy - 3:.1f}" font-size="12" font-weight="700" '
            f'fill="{TEXT_PRIMARY}">p50: {m.p50_ms:.2f} ms</text>'
        )
        lines.append(
            f'  <text x="{x1 + 15}" y="{cy + 12:.1f}" font-size="10.5" fill="{TEXT_SECONDARY}">'
            f"p95: {m.p95_ms:.2f} | max: {m.max_ms:.2f} ms</text>"
        )

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def build_quic_vs_echo_svg() -> str:
    """Build Chart 2: Paired single-packet QUIC path RTT vs 64 KiB Echo RTT (p50)."""
    w, h = 980, 460
    x0, x1 = 290, 780
    plot_w = x1 - x0
    axis_max = 1150.0
    y_top, row_h = 108, 50
    y_bot = y_top + len(RUNS) * row_h

    def sx(val: float) -> float:
        return x0 + (val / axis_max) * plot_w

    lines = _svg_header(
        w,
        h,
        "Single-Packet QUIC Path RTT vs. 64 KiB Application Echo RTT (p50)",
        "64 KiB spans ~46-55 datagrams each way, multiplying single-packet RTT by 2.1x-3.6x",
    )

    ly = 77
    legend_items = [
        (28, QUIC_COLOR, "QUIC Path RTT (single packet)"),
        (248, TIER_COLORS["direct_lan"], "Echo p50 (Local LAN)"),
        (418, TIER_COLORS["direct_vpn"], "Echo p50 (VPN Overlay)"),
        (598, TIER_COLORS["relay"], "Echo p50 (Relay aps1-1)"),
    ]
    for lx, color, text in legend_items:
        lines.append(
            f'  <rect x="{lx}" y="{ly - 10}" width="12" height="12" rx="2.5" fill="{color}"/>'
        )
        lines.append(
            f'  <text x="{lx + 18}" y="{ly}" font-size="11.5" fill="{TEXT_SECONDARY}">'
            f"{escape(text)}</text>"
        )

    for idx in range(len(RUNS)):
        if idx % 2 == 1:
            ry = y_top + idx * row_h
            lines.append(
                f'  <rect x="{x0}" y="{ry}" width="{plot_w}" height="{row_h}" fill="{ROW_ALT_BG}"/>'
            )

    for tick in range(0, 1001, 200):
        tx = sx(tick)
        stroke = "#94a3b8" if tick == 0 else GRID_COLOR
        lines.append(
            f'  <line x1="{tx:.1f}" y1="{y_top}" x2="{tx:.1f}" y2="{y_bot}" '
            f'stroke="{stroke}" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{tx:.1f}" y="{y_bot + 16}" text-anchor="middle" font-size="11" '
            f'fill="{TEXT_MUTED}">{tick}</text>'
        )
    lines.append(
        f'  <line x1="{x1}" y1="{y_top}" x2="{x1}" y2="{y_bot}" stroke="{GRID_COLOR}" stroke-width="1"/>'
    )
    lines.append(
        f'  <line x1="{x0}" y1="{y_bot}" x2="{x1}" y2="{y_bot}" stroke="#94a3b8" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{(x0 + x1) / 2:.1f}" y="{y_bot + 35}" text-anchor="middle" font-size="11.5" '
        f'font-weight="600" fill="{TEXT_SECONDARY}">Latency (ms)</text>'
    )

    for idx, m in enumerate(RUNS):
        cy = y_top + idx * row_h + row_h / 2
        color = TIER_COLORS[m.tier]
        _draw_row_label(lines, x0 - 15, cy, m)

        quic_w = max(2.0, sx(m.quic_rtt_ms) - x0)
        echo_w = max(2.0, sx(m.p50_ms) - x0)
        lines.append(
            f'  <rect x="{x0}" y="{cy - 14:.1f}" width="{quic_w:.1f}" height="11" rx="3" '
            f'fill="{QUIC_COLOR}"/>'
        )
        lines.append(
            f'  <rect x="{x0}" y="{cy + 1:.1f}" width="{echo_w:.1f}" height="15" rx="3" '
            f'fill="{color}"/>'
        )

        ratio = m.p50_ms / m.quic_rtt_ms
        lines.append(
            f'  <text x="{x1 + 15}" y="{cy - 3:.1f}" font-size="12" font-weight="700" '
            f'fill="{TEXT_PRIMARY}">Echo/QUIC: {ratio:.1f}x</text>'
        )
        lines.append(
            f'  <text x="{x1 + 15}" y="{cy + 12:.1f}" font-size="10.5" fill="{TEXT_SECONDARY}">'
            f"Echo {m.p50_ms:.2f} vs QUIC {m.quic_rtt_ms} ms</text>"
        )

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def build_throughput_and_loss_svg() -> str:
    """Build Chart 3: Two-panel comparison of 1-way throughput (Mbps) and packet loss."""
    w, h = 980, 440
    lx0, lx1 = 265, 535
    rx0, rx1 = 665, 885
    l_w = lx1 - lx0
    r_w = rx1 - rx0
    y_top, row_h = 104, 48
    y_bot = y_top + len(RUNS) * row_h
    l_max = 32.0
    r_max = 950.0

    def slx(val: float) -> float:
        return lx0 + (val / l_max) * l_w

    def srx(val: float) -> float:
        return rx0 + (val / r_max) * r_w

    lines = _svg_header(
        w,
        h,
        "Effective 1-Way Throughput (at p50) and Packet Loss",
        "VPN overlay yields ~4.2x throughput over public relay, but exposes UDP burst loss (MTU 1500 > MSS 1309)",
    )

    lines.append(
        f'  <text x="{lx0}" y="86" font-size="12.5" font-weight="700" fill="{TEXT_PRIMARY}">'
        "Effective 1-Way Throughput (Mbps)</text>"
    )
    lines.append(
        f'  <text x="{rx0}" y="86" font-size="12.5" font-weight="700" fill="{TEXT_PRIMARY}">'
        "Lost Packets (100+ hops)</text>"
    )

    for idx in range(len(RUNS)):
        if idx % 2 == 1:
            ry = y_top + idx * row_h
            lines.append(
                f'  <rect x="{lx0}" y="{ry}" width="{l_w}" height="{row_h}" fill="{ROW_ALT_BG}"/>'
            )
            lines.append(
                f'  <rect x="{rx0}" y="{ry}" width="{r_w}" height="{row_h}" fill="{ROW_ALT_BG}"/>'
            )

    # Left panel grid
    for tick in (0, 10, 20, 30):
        tx = slx(tick)
        stroke = "#94a3b8" if tick == 0 else GRID_COLOR
        lines.append(
            f'  <line x1="{tx:.1f}" y1="{y_top}" x2="{tx:.1f}" y2="{y_bot}" '
            f'stroke="{stroke}" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{tx:.1f}" y="{y_bot + 16}" text-anchor="middle" font-size="11" '
            f'fill="{TEXT_MUTED}">{tick}</text>'
        )
    lines.append(
        f'  <line x1="{lx0}" y1="{y_bot}" x2="{lx1}" y2="{y_bot}" stroke="#94a3b8" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{(lx0 + lx1) / 2:.1f}" y="{y_bot + 35}" text-anchor="middle" font-size="11.5" '
        f'font-weight="600" fill="{TEXT_SECONDARY}">Mbps (at p50)</text>'
    )

    # Right panel grid
    for tick in (0, 300, 600, 900):
        tx = srx(tick)
        stroke = "#94a3b8" if tick == 0 else GRID_COLOR
        lines.append(
            f'  <line x1="{tx:.1f}" y1="{y_top}" x2="{tx:.1f}" y2="{y_bot}" '
            f'stroke="{stroke}" stroke-width="1"/>'
        )
        lines.append(
            f'  <text x="{tx:.1f}" y="{y_bot + 16}" text-anchor="middle" font-size="11" '
            f'fill="{TEXT_MUTED}">{tick}</text>'
        )
    lines.append(
        f'  <line x1="{rx0}" y1="{y_bot}" x2="{rx1}" y2="{y_bot}" stroke="#94a3b8" stroke-width="1"/>'
    )
    lines.append(
        f'  <text x="{(rx0 + rx1) / 2:.1f}" y="{y_bot + 35}" text-anchor="middle" font-size="11.5" '
        f'font-weight="600" fill="{TEXT_SECONDARY}">Packets Lost</text>'
    )

    for idx, m in enumerate(RUNS):
        cy = y_top + idx * row_h + row_h / 2
        color = TIER_COLORS[m.tier]
        _draw_row_label(lines, lx0 - 15, cy, m)

        # Left bar: throughput
        tw = max(3.0, slx(m.mbps) - lx0)
        lines.append(
            f'  <rect x="{lx0}" y="{cy - 9:.1f}" width="{tw:.1f}" height="18" rx="3.5" fill="{color}"/>'
        )
        lines.append(
            f'  <text x="{lx1 + 8}" y="{cy + 4:.1f}" font-size="11.5" font-weight="600" '
            f'fill="{TEXT_PRIMARY}">{m.mbps:.2f} Mbps</text>'
        )

        # Right bar: packet loss
        if m.lost_packets > 0:
            lw = max(4.0, srx(m.lost_packets) - rx0)
            loss_color = "#dc2626" if m.lost_packets > 100 else "#2563eb"
            lines.append(
                f'  <rect x="{rx0}" y="{cy - 9:.1f}" width="{lw:.1f}" height="18" rx="3.5" '
                f'fill="{loss_color}"/>'
            )
            lines.append(
                f'  <text x="{rx1 + 8}" y="{cy + 4:.1f}" font-size="11.5" font-weight="700" '
                f'fill="{loss_color}">{m.lost_packets} pkts</text>'
            )
        else:
            lines.append(
                f'  <text x="{rx1 + 8}" y="{cy + 4:.1f}" font-size="11.5" fill="{TEXT_MUTED}">'
                "0 pkts</text>"
            )

    lines.append("</svg>")
    return "\n".join(lines) + "\n"


def main() -> None:
    """Write all SVG charts into ``reports/assets/``."""
    repo_root = Path(__file__).resolve().parent.parent
    assets_dir = repo_root / "reports" / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    outputs = {
        assets_dir / "latency_distribution.svg": build_latency_distribution_svg(),
        assets_dir / "quic_vs_echo_rtt.svg": build_quic_vs_echo_svg(),
        assets_dir / "throughput_and_loss.svg": build_throughput_and_loss_svg(),
    }
    for path, content in outputs.items():
        path.write_text(content, encoding="utf-8")
        print(f"Wrote {path.relative_to(repo_root)} ({len(content)} bytes)")


if __name__ == "__main__":
    main()
