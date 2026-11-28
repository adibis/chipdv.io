#!/usr/bin/env python3
"""Draw the reset-assertion window figure for the boundary-assertions article.

Two writes to the same register, stacked: a cold write whose property needs
reset_n low on some cycle of its window, and a warm write whose property
needs analog_reset_n unchanged on every cycle, with the one-cycle glitch
drawn on the waveform so the three checks can be read against it.

Run from anywhere: python3 svg/build/reset_window.py
"""
from csr_flows import BLUE, INK, MUTED, REPO, SUB, Svg

RED, GREEN, AMBER = "#b91c1c", "#15803d", "#b45309"
X0, X1 = 250, 770          # window: cycle 1 to cycle 200
TICK = (X1 - X0) / 20      # one tick per ten cycles; the glitch is drawn one tick wide


def wave(s, d, colour):
    s.out.append(f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="2"/>')


def window(s, y, h, label, colour):
    s.out.append(f'<rect x="{X0}" y="{y}" width="{X1 - X0}" height="{h}" fill="{colour}" '
                 f'fill-opacity="0.06" stroke="{colour}" stroke-width="1" stroke-dasharray="4,3"/>')
    s.text(X0 + 10, y + 18, label, 13, colour, anchor="start")


def strobe(s, y, label):
    s.out.append(f'<circle cx="{X0 - 20}" cy="{y}" r="5" fill="{BLUE}"/>')
    s.text(30, y + 5, label, 14, BLUE, 500, "start")


def ticks(s, y):
    for i in range(21):
        x = X0 + i * TICK
        s.out.append(f'<line x1="{x:.0f}" y1="{y}" x2="{x:.0f}" y2="{y + 5}" stroke="{MUTED}" stroke-width="1"/>')
    s.text(X0, y + 19, "1", 11, MUTED)
    s.text(X1, y + 19, "200", 11, MUTED)
    s.text((X0 + X1) // 2, y + 19, "cycles after the write", 11, MUTED)


def main():
    s = Svg(1020, 470, "arr06")
    # Cold write
    strobe(s, 34, "write CHIPLET_COLD")
    window(s, 50, 96, "##[1:200]: low on some cycle", BLUE)
    s.text(30, 112, "reset_n", 14, INK, 500, "start")
    fall = X0 + 4 * TICK
    wave(s, f"M{X0 - 20},88 H{fall:.0f} V122 H{X1 + 20}", BLUE)
    s.text(X1 + 34, 110, "low at cycle ~40: pass", 13, GREEN, anchor="start")
    ticks(s, 150)

    # Warm write
    strobe(s, 214, "write CHIPLET_WARM")
    window(s, 230, 96, "[*200]: unchanged on every cycle", AMBER)
    s.text(30, 292, "analog_reset_n", 14, INK, 500, "start")
    g0, g1 = X0 + 13 * TICK, X0 + 14 * TICK
    wave(s, f"M{X0 - 20},268 H{g0:.0f} V302 H{g1:.0f} V268 H{X1 + 20}", GREEN)
    s.out.append(f'<rect x="{g0 - 4:.0f}" y="262" width="{g1 - g0 + 8:.0f}" height="46" rx="3" '
                 f'fill="none" stroke="{RED}" stroke-width="1.5"/>')
    s.text((g0 + g1) / 2, 256, "one-cycle glitch", 12, RED)
    ticks(s, 330)

    rows = [
        (RED, "|=> $stable(analog_reset_n) [*200]", "fails at the glitch"),
        (AMBER, "##[1:200] $stable(analog_reset_n)", "passes on cycle 1, never sees it"),
        (AMBER, "directed check at cycle 200", "reads 1, passes"),
    ]
    for i, (c, check, verdict) in enumerate(rows):
        y = 384 + i * 26
        s.text(30, y, check, 13, INK, anchor="start")
        s.text(450, y, verdict, 13, c, anchor="start")
    s.text(30, 384 + 3 * 26, "only a check on every cycle catches the glitch", 12, SUB, anchor="start")
    s.write(REPO / "static/images/reuse/06-reset-assertion-window.svg")


if __name__ == "__main__":
    main()
