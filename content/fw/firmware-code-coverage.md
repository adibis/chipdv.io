---
title: "What Coverage Even Means for Firmware on RTL"
weight: 11
date: 2026-12-15
publishDate: 2026-12-15
draft: false
description: "A testplan with every test passing says nothing about which firmware code paths executed. This series already built most of what closing that gap needs."
prev: /fw/block-to-soc-firmware-reuse
---

A firmware test suite reaches the point where every test in the testplan passes, sign-off review is scheduled, and someone asks a question nobody has a ready answer for: did any test actually exercise the DMA error-recovery path, the one that only runs if a descriptor comes back malformed mid-transfer? The honest answer, on most projects, is "probably, at some point, we think." That answer is the entire problem this article is about. A passing testplan says every listed scenario ran and produced the expected result. It says nothing about which lines of firmware code actually executed while producing that result, and silicon ships running code paths that were never confirmed to run during verification at all.

## Why the usual coverage tooling doesn't apply directly

Software code coverage, line, branch, MC/DC, is a solved problem for firmware that runs natively on a host: `gcov` and its equivalents instrument the build and write their counters out when the program exits. That doesn't carry over cleanly here, because the firmware in this series never runs on a host. It runs on a core RTL model inside an SoC simulation, alongside the DUT it's testing, and it needs adapting in three ways before it gives a number.

The first is getting the counters out. `libgcov` writes `.gcda` files through file I/O at exit, and bare-metal firmware has no file system. That's solvable: GCC 12 and later can emit the coverage data into a linker section (`-fprofile-info-section`) for a small routine to serialize, or the testbench can read the counter memory through a backdoor at the end of the run. The second is the probe effect from [Your Debug Infrastructure Is Part of the Bug](../debug-infrastructure-is-part-of-the-bug). A single counter update is only a handful of instructions (on a 32-bit core, a read-modify-write of a 64-bit counter), but instrumentation puts one on enough arcs to reconstruct every count in the program, so the code that runs between any two points of interest grows everywhere at once. The third is specific to the multi-core races this series is about. The counters live in shared memory, so cores running the same function race on the same increments. Either counts are lost, or `-fprofile-update=atomic` turns every increment into atomic memory operations, if the toolchain supports that for 64-bit counters on a 32-bit core at all, which adds bus traffic between the cores exactly where [The Races That Only Show Up at Full Occupancy](../multicore-scheduling-bugs)'s timing lives.

The alternative that adds nothing to the firmware image is watching the core from outside. Every core RTL model has a point where instructions retire, the RISC-V Formal Interface (RVFI) port on cores that implement it, which Ibex's own `ibex_tracer` consumes, or a core's own commit signals, and a retired PC is an instruction that really executed. Fetched addresses are not: they include prefetched and wrong-path instructions that never ran, and counting them reports coverage that didn't happen. [The Races That Only Show Up at Full Occupancy](../multicore-scheduling-bugs) called full instruction traces impractical because of their volume, and that's still true, so the trick is not to dump the trace at all. A small DPI hook on each core's retire port sets a bit in a per-hart bitmap of executed addresses during the run, and only the bitmap is written out at the end. Coverage closure needs to know *whether* an address executed at some point, not when it executed relative to the other cores, which is exactly the question a bitmap answers and the question a trace was wrong for in that article.

Turning the bitmap into coverage takes the ELF's DWARF line tables (`addr2line`, or `objdump -dl`), not just a disassembly, and at `-O2` the mapping between addresses and source lines is many-to-many once inlining and scheduling have moved things around. Branch coverage needs more than the set of addresses: it needs each branch's next PC, to tell a taken branch from a fall-through. Pairing consecutive retired PCs gets that wrong when an interrupt lands right after a branch, so the hook takes the next PC RVFI reports with each retired instruction (`rvfi_pc_wdata`) and records an edge for the branches it cares about.

For boot ROM code this is often the only option. Instrumenting it in simulation is easy, since ROM there is just a hex file loaded at time zero, but the instrumented image isn't the one that gets frozen into the mask and usually doesn't fit in the ROM anyway, so its coverage would describe code that doesn't ship. A ROM can carry `C_MSG` calls if they were designed in from the start, but early boot code runs before anything has placed the boot config block that [Bridging the Register Map Chasm](../block-to-soc-firmware-reuse) uses to find `PRINT_REG`, so those messages have nowhere to go. Anyone budgeting firmware coverage for the first time should treat the retire-port bitmap as required infrastructure for boot-stage code, not an optional refinement.

## Line coverage isn't the interesting gap

Even with line coverage working, it answers a narrower question than the one that actually matters for sign-off: it confirms an error-recovery function executed, not that it executed *while a DMA was mid-transfer on a different core*, which is the condition that makes that recovery path representative of a real failure instead of a directed unit-style call to the same function in isolation. That's a functional coverage question, has this specific combination of conditions been observed together, not a code coverage question, and firmware has no native equivalent to a SystemVerilog covergroup to answer it with.

It doesn't need one, because the UVM side already has every piece. [Turning a Debug Message Into 32 Bits](../encoding-messages-as-data)'s message-ID scheme logs "this point in the code was reached, with these argument values" for a few stores per call, and [A UVM Monitor That Decodes C, and What It's Worth](../uvm-decode-and-payoff)'s monitor already decodes every one of those identifiers in SystemVerilog as it lands. Placing a `C_MSG` call at a condition that matters for coverage, not only at a debug-relevant event, and having that monitor sample a covergroup when it decodes that call site, turns it into an ordinary functional coverage point:

```c
/* A call site placed as a functional coverage point. The core is already
 * in the identifier: HART_ID is packed into it at build time. */
void dma_error_recovery(uint32_t concurrent_xfer_active) {
  C_MSG(INFO, "DMA error recovery entered: concurrent_xfer=%0d",
        concurrent_xfer_active);
  // ... actual recovery logic
}
```

On the monitor's side, the covergroup can cross the firmware's report with what the testbench itself observed. `concurrent_xfer_active` is only what firmware believes; whether a DMA transfer was really in flight on the bus at that moment is something the DMA's bus monitor knows independently, and crossing the two is what makes the point mean "recovery ran during a real concurrent transfer" rather than "recovery ran and firmware said so."

```systemverilog
covergroup dma_recovery_cg with function sample(int unsigned hart, bit fw_says_busy,
                                                bit dma_really_busy);
  cp_hart : coverpoint hart { bins harts[] = {[0:7]}; }
  cp_fw   : coverpoint fw_says_busy;
  cp_bus  : coverpoint dma_really_busy;
  fw_x_bus   : cross cp_hart, cp_fw, cp_bus;   // includes firmware saying busy when the bus wasn't
endgroup
```

![The same C_MSG call site read two ways: printed live as a debug message during a run, and sampled by the decoding monitor into a covergroup that the simulator merges across every run of the regression](/images/fw/11-firmware-code-coverage.svg)

## One run isn't a closure report

Everything above answers "did this run hit this coverage point," which is useful for debugging one run and not sufficient for sign-off. A DMA error-recovery path that only triggers under a specific race between two cores might not show up in every run of the same randomized test. Closure is a claim about the whole regression's history: has this combination ever been observed, across every run that's ever executed. Putting the point in a covergroup is what makes that free. Each simulator merges its own coverage databases across runs, VCS's `urg` merging `.vdb` directories, Questa's `vcover merge` merging `.ucdb` files, Xcelium's `imc` merging its `.ucd` data, and the merged result sits in the same closure report as the CSR and protocol coverage.

The one place this doesn't reach is outside simulation. On emulation or a bring-up board, where [What Survives Outside Simulation](../what-survives-outside-simulation) moves the same firmware, there is no SystemVerilog monitor, only a log of identifiers captured from `PRINT_REG`, and those runs need their own running set. The thing to get right there is the key. A raw identifier is a bad key: it packs the line number, a file number assigned by a Makefile counter, and `HART_ID`, and the decode tables are regenerated every time the firmware changes. One edit renames every point below it in that file, adding a file can renumber every file after it, and the database forgets its history. The key has to be something that survives a rebuild:

```python
# Merge one emulation or silicon run into the persistent coverage store.
# The key is the call site's file and format string, which survive a
# rebuild; the identifier's line number, file number and hart do not.
def merge_run(run, decode_table, coverage_db):
    for hit in decode_coverage_points(run.log_path, decode_table):
        if not hit.is_coverage_point:      # tagged in the source, not every C_MSG
            continue
        key = (hit.file_path, hit.format_string, hit.binned_args())
        entry = coverage_db.hits.setdefault(key, {"first_seen": run.id, "count": 0})
        entry["count"] += 1
    coverage_db.runs.append({"id": run.id, "fw_build": run.fw_build_hash})
    coverage_db.save()
```

The arguments go in as bins the coverage point declares, not raw 32-bit values, or the set of combinations never closes. The denominator is the list of call sites tagged as coverage points in the current build's table, and that table, not the hit store, records the build in which each point first appeared, so a closure report can say not just which points are at zero but for how many runs they've been sitting there. That last number matters more than the raw percentage for triage: a point at zero after one night is unremarkable, the randomization just hasn't landed on it yet. The same point still at zero after two weeks of nightly regressions is a real gap worth a directed test, not a coincidence worth waiting out.

## Why this gate gets skipped

CSR and protocol-level coverage models get first-class tool support: covergroups, automatic coverage-closure reports, a coverage database the rest of a UVM environment already understands. Firmware coverage has no equivalent off-the-shelf tooling on most projects, so teams substitute a heuristic that feels like coverage but isn't: "we ran every test in the testplan," which confirms every scenario was attempted and says nothing about which code paths any given attempt actually took. That substitution is rarely a deliberate decision. It's what happens by default when the real tooling gap never gets closed, and it's worth closing, because the alternative is finding out which firmware code paths were never exercised from a field return instead of a coverage report.
