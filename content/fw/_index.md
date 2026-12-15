---
title: "Firmware Verification"
weight: 5
description: "The firmware-on-RTL problems that only show up at multi-core and regression scale: races existing debug tools can't localize, a message-ID logging scheme built to replace UART streaming, and what survives the jump to emulation, post-silicon, and SoC integration."
icon: terminal
image: /images/fw/06-uvm-decode-and-payoff.svg
imageAlt: "Firmware writes a 32-bit message ID to a fixed memory location per core; a UVM monitor decodes it back into uvm_info/uvm_error"
cascade:
  type: docs
---

Most firmware-on-RTL debug advice stops at "add some prints and rerun." That holds up for a single core running a single directed test. It stops holding up the moment the failure is a race that needs contention to manifest, the regression runs on eight cores in parallel, and the printf you just added changes the timing enough to make the bug disappear on the next run.

This series is about the parts of firmware verification that only get hard at scale: three mechanically different flavors of timing bug that standard PC-trace debugging can't localize, a message-ID logging scheme that replaces character-streaming UART output (built out of a technique first presented at SNUG Silicon Valley 2025), and what happens to all of it once the same firmware has to run on emulation, actual silicon, or a different integration level than it was written for.

## Three races that only show up at scale

{{< cards cols="3" >}}
  {{< card link="/fw/multicore-scheduling-bugs/" title="The Races That Only Show Up at Full Occupancy" subtitle="A firmware regression that fails once every few hundred runs, only with all eight cores loaded, and never in the single-core directed test written to chase it." >}}
  {{< card link="/fw/interrupt-isr-races/" title="The Same-Core Race: ISR Versus Mainline" subtitle="A single core, no other core in sight, and firmware still corrupts its own state, because an interrupt landed at exactly the wrong instruction." >}}
  {{< card link="/fw/power-gating-vs-fw-latency/" title="When Hardware Sleeps but Firmware Is Awake" subtitle="Power-gating hardware transitions in nanoseconds; firmware's save/restore takes microseconds. A wake event in that gap is a real post-silicon hang class." >}}
{{< /cards >}}

## Debugging without disturbing the timing

{{< cards cols="3" >}}
  {{< card link="/fw/debug-infrastructure-is-part-of-the-bug/" title="Your Debug Infrastructure Is Part of the Bug" subtitle="Instrumenting a suspected multi-core race with print statements changes the exact timing it depends on, worth knowing before reaching for a faster UART." >}}
  {{< card link="/fw/encoding-messages-as-data/" title="Turning a Debug Message Into 32 Bits" subtitle="Encoding severity, core, file, and line into a single fixed-width identifier, using variadic C macros that never put the message string in the firmware image." >}}
  {{< card link="/fw/uvm-decode-and-payoff/" title="A UVM Monitor That Decodes C, and What It's Worth" subtitle="Reading the message identifier back out of memory and reconstructing the original uvm_info/uvm_error call. Adapted from a paper at SNUG Silicon Valley 2025." >}}
{{< /cards >}}

## Beyond RTL simulation

{{< cards cols="3" >}}
  {{< card link="/fw/what-survives-outside-simulation/" title="What Survives Outside Simulation" subtitle="The race needs more cycles than simulation can afford, so the same firmware moves to emulation, then silicon. Which checkers make each jump, and why the message-ID scheme does." >}}
  {{< card link="/fw/block-to-soc-firmware-reuse/" title="Bridging the Register Map Chasm" subtitle="The same firmware binary at block and SoC level: PRINT_REG's address moves into a boot config block, and the core index stays the block's own." >}}
  {{< card link="/fw/firmware-code-coverage/" title="What Coverage Even Means for Firmware on RTL" subtitle="A passing testplan says nothing about which firmware paths ran. Retire-port coverage, C_MSG call sites as covergroup samples, and closure across runs." >}}
{{< /cards >}}
