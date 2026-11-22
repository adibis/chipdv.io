#!/usr/bin/env python3
"""Draw the diagrams the repair-and-continue walks play across.

Two drawings, one per walk: a test driving the block through the register
model, and boot firmware driving the same block over the bus with a checker
watching. Both end in the same report path, where the catcher sits between
the error and the quit count.

Uses only colours csr_flows.py already maps for dark mode, so the shared
assets/css/flow-svg-dark.css covers these as well.

Run from anywhere: python3 svg/build/repair_flows.py
"""
from csr_flows import Svg, REPO, INK, MUTED

ROW1, ROW2, ROW3 = 150, 260, 370
BH = 70  # block height
COLS = [20, 270, 530, 790]  # frame x for the four left columns
FW = 220  # frame width


def bx(col):
    return COLS[col] + 14


def frames(s, titles):
    for col, t in enumerate(titles):
        s.frame(COLS[col], 110, FW, 240, t)


def reports(s):
    """The report path both walks end in: catcher, server, end-of-test summary."""
    s.frame(1050, 110, 370, 350, "Reporting")
    s.block("block-catcher", 1064, ROW1, 290, BH, "repair_catcher",
            "registered only with +REPAIR", "plain")
    s.block("block-server", 1064, ROW2, 290, BH, "Report server",
            "errors count toward the quit limit", "comp")
    s.block("block-summary", 1064, ROW3, 290, BH, "report_phase",
            "one error listing every repair", "tb")
    s.link("arrow-catcher-server", f"M1209,{ROW1 + BH} V{ROW2 - 2}", "as a warning", 1219,
           ROW1 + BH + 24, anchor="start")
    s.link("arrow-summary-server", f"M1209,{ROW3} V{ROW2 + BH + 2}", "one error", 1219,
           ROW3 - 14, anchor="start")
    s.link("arrow-catcher-summary", f"M1354,{ROW1 + 35} H1390 V{ROW3 + 35} H1356")


def ral_view():
    s = Svg(1440, 500, "arr-rep")
    s.text(720, 34, "Repair and continue, through the register model", 20, INK, 500)
    s.text(720, 58, "csr_test writes, reads back with the mirror check on, and pokes the value it "
                    "wanted when the write didn't land", 13, MUTED)
    frames(s, ["Test", "Register model", "Bus agent", "DUT"])
    s.block("block-test", bx(0), ROW1, 192, BH, "csr_test", "write, mirror, poke")
    s.block("block-reg", bx(1), ROW1, 192, BH, "uvm_reg", "mirror check on read")
    s.block("block-bd", bx(1), ROW2, 192, BH, "Backdoor", "peek, poke", "val")
    s.block("block-drv", bx(2), ROW1, 192, BH, "Adapter, driver", "the bus transfer", "comp")
    s.block("block-dec", bx(3), ROW1, 192, BH, "Register decode", "has the bugs", "hw")
    s.block("block-flops", bx(3), ROW2, 192, BH, "Register flops", "CTRL, THRESH, DATA", "hw")
    reports(s)

    s.link("arrow-test-reg", f"M226,{ROW1 + 35} H282", "call", 254, ROW1 + 27)
    s.link("arrow-reg-drv", f"M476,{ROW1 + 24} H542", "bus op", 509, ROW1 + 16)
    s.link("arrow-drv-reg", f"M544,{ROW1 + 50} H478", "value", 511, ROW1 + 66)
    s.link("arrow-drv-dec", f"M736,{ROW1 + 24} H802", "write", 769, ROW1 + 16)
    s.link("arrow-dec-drv", f"M804,{ROW1 + 50} H738", "read", 771, ROW1 + 66)
    s.link("arrow-dec-flops", f"M900,{ROW1 + BH} V{ROW2 - 2}")
    s.link("arrow-reg-bd", f"M380,{ROW1 + BH} V{ROW2 - 2}", "poke()", 390, ROW1 + BH + 24,
           anchor="start")
    s.link("arrow-bd-flops", f"M476,{ROW2 + 35} H802", "straight to the flops, no bus", 639,
           ROW2 + 27, colour=MUTED, dash=True)
    s.link("arrow-reg-catcher", f"M450,{ROW1} V96 H1209 V{ROW1 - 2}",
           "UVM_ERROR: value read does not match mirrored value", 830, 88)
    s.write(REPO / "static/images/blog/flow-repair-ral.svg")
    return s


def fw_view():
    s = Svg(1440, 500, "arr-repf")
    s.text(720, 34, "Repair and continue, under firmware", 20, INK, 500)
    s.text(720, 58, "Firmware writes the bus directly; a checker reads each register back through "
                    "the backdoor", 13, MUTED)
    frames(s, ["Firmware", "Bus agent", "DUT", "Write checker"])
    s.block("block-fw", bx(0), ROW1, 192, BH, "Boot sequence", "writes, then polls STATUS")
    s.block("block-drv", bx(1), ROW1, 192, BH, "Driver", "the bus transfer", "comp")
    s.block("block-mon", bx(1), ROW2, 192, BH, "Monitor", "publishes each write", "comp")
    s.block("block-dec", bx(2), ROW1, 192, BH, "Register decode", "has the bugs", "hw")
    s.block("block-flops", bx(2), ROW2, 192, BH, "Register flops", "CTRL, THRESH, DATA", "hw")
    s.block("block-chk", bx(3), ROW1, 192, BH, "Checker", "compares RW bits")
    s.block("block-bd", bx(3), ROW2, 192, BH, "Backdoor", "peek, poke", "val")
    reports(s)

    s.link("arrow-fw-drv", f"M226,{ROW1 + 35} H282", "item", 254, ROW1 + 27)
    s.link("arrow-drv-dec", f"M476,{ROW1 + 24} H542", "write", 509, ROW1 + 16)
    s.link("arrow-dec-drv", f"M544,{ROW1 + 50} H478", "read", 511, ROW1 + 66)
    s.link("arrow-dec-flops", f"M640,{ROW1 + BH} V{ROW2 - 2}")
    s.link("arrow-drv-mon", f"M380,{ROW1 + BH} V{ROW2 - 2}", "pins", 390, ROW1 + BH + 24,
           anchor="start")
    s.link("arrow-mon-chk", f"M380,{ROW2 + BH} V{ROW3 + 8} H770 V{ROW1 + 35} H802",
           "each write, once the DUT has clocked it in", 575, ROW3 + 2)
    s.link("arrow-chk-bd", f"M900,{ROW1 + BH} V{ROW2 - 2}", "peek, poke", 910, ROW1 + BH + 24,
           anchor="start")
    s.link("arrow-bd-flops", f"M804,{ROW2 + 35} H738", "no bus", 771, ROW2 + 27, colour=MUTED,
           dash=True)
    s.link("arrow-chk-catcher", f"M996,{ROW1 + 35} H1062", "error", 1029, ROW1 + 27)
    s.write(REPO / "static/images/blog/flow-repair-fw.svg")
    return s


if __name__ == "__main__":
    (REPO / "static/images/blog").mkdir(parents=True, exist_ok=True)
    ral_view()
    fw_view()
