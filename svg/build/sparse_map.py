#!/usr/bin/env python3
"""Draw the sparse side-channel map figure for the SBUS/SMBus article.

The full AXI map and the sparse SMBus map share register objects; one
32-bit write through the SMBus map is split by the map, not the adapter,
into four byte accesses at consecutive addresses, and only then does the
adapter turn each into one SMBus transaction.

Run from anywhere: python3 svg/build/sparse_map.py
"""
from csr_flows import AMBER, BLUE, INK, MUTED, REPO, SUB, Svg

AMBER_INK = "#b45309"


def cell(s, x, y, w, label, hot):
    if hot:
        s.rect(x, y, w, 36, "#fffbeb", AMBER, rx=4)
    s.text(x + w // 2, y + 23, label, 15, AMBER_INK if hot else BLUE)


def arrow(s, d):
    s.out.append(f'<path d="{d}" fill="none" stroke="{BLUE}" stroke-width="1.5" '
                 f'marker-end="url(#{s.mk})"/>')


def main():
    s = Svg(960, 440, "arr12")
    s.text(20, 26, "axi_map: 4-byte bus, all 40 registers", 17, INK, 500, "start")
    s.rect(20, 38, 600, 36, "#f0f9ff", BLUE, rx=4, sw=1)
    cell(s, 30, 38, 90, "ctrl", False)
    cell(s, 130, 38, 120, "status", True)
    cell(s, 260, 38, 150, "therm_limit", True)
    s.text(510, 61, "... 37 more", 15, MUTED)

    s.text(20, 112, "smbus_map: 1-byte bus, only the 2 it can reach", 17, INK, 500, "start")
    s.rect(20, 124, 220, 36, "#fffbeb", AMBER, rx=4)
    s.text(130, 147, "therm_limit @ 'h10", 15, AMBER_INK)
    s.rect(250, 124, 170, 36, "#fffbeb", AMBER, rx=4)
    s.text(335, 147, "status @ 'h14", 15, AMBER_INK)
    s.text(440, 147, "same register objects, one mirrored value each", 13, SUB, anchor="start")

    s.text(20, 206, "one register write, four byte accesses", 17, INK, 500, "start")
    s.block("w", 20, 270, 200, 44, "therm_limit.write(v)", kind="tb")
    arrow(s, "M220,292 H268")
    s.block("m", 270, 262, 190, 60, "smbus_map", "n_bytes = 1: splits it", kind="tb")
    for i in range(4):
        y = 226 + i * 44
        arrow(s, f"M460,292 L548,{y + 16}")
        s.rect(550, y, 150, 32, "#f8fafc", MUTED, rx=4, sw=1)
        s.text(625, y + 21, f"'h{0x10 + i:02X}: v[{8 * i + 7}:{8 * i}]", 13, INK)
        arrow(s, f"M700,{y + 16} H736")
    s.text(744, 278, "adapter: each access", 13, SUB, anchor="start")
    s.text(744, 296, "becomes one SMBus", 13, SUB, anchor="start")
    s.text(744, 314, "Write Byte, command", 13, SUB, anchor="start")
    s.text(744, 332, "code = address", 13, SUB, anchor="start")
    s.text(20, 428, "reads come back the same way: four accesses, which the predictor reassembles "
           "before updating the mirror", 12, SUB, anchor="start")
    s.write(REPO / "static/images/csr/12-sparse-map-fragmentation.svg")


if __name__ == "__main__":
    main()
