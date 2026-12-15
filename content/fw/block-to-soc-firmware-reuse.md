---
title: "Bridging the Register Map Chasm"
weight: 10
date: 2026-12-04
publishDate: 2026-12-04
draft: false
description: "The same firmware image that worked at IP level either fails to build or writes to the wrong address once the block moves into a subsystem and then a full SoC."
prev: /fw/what-survives-outside-simulation
next: /fw/firmware-code-coverage
---

An IP-level testbench has `PRINT_REG` sitting at a flat, convenient address, one core, `HART_ID` always zero, firmware built once and validated against that exact map. The same block moves into a subsystem, and then a full SoC, and the address that was a compile-time constant is now wrong: the physical location moved because it has to share a global memory map with forty other blocks, the core count grew from one to eight, and this block's "core 0" is now logical core five in the SoC's own numbering. The firmware image that passed every IP-level test either fails to build against the new constants or, worse, builds fine and silently writes to whatever now lives at the old address, because nothing forced a rebuild against reality.

## Why this shows up as a chasm, not a gap

Portable block testbenches, reusable SoC scenarios and bridging IP verification toward SoC are recurring DVCon topics, because the reuse story between block-level UVM sequences and SoC-level embedded C is genuinely unsolved by default, not a minor rough edge. The industry's real answer to the *general* version of this problem, translating actual test intent, not just addresses, between a block-level UVM sequence and native C running on an embedded processor, is Portable Test and Stimulus (PSS), a full standard built because the general problem needs more than a config file to solve properly. This article isn't about PSS. What follows is narrower and more honest: the specific piece of this series' own `PRINT_REG` scheme that breaks at integration boundaries, and what's actually fixable without adopting a new standard, versus what genuinely still needs one.

## The concrete failure in our own scheme

[Turning a Debug Message Into 32 Bits](../encoding-messages-as-data)'s message tables, the identifier-to-string mapping generated from preprocessor output, don't care what address anything lives at. They map a 32-bit ID back to a format string and a file/line, and that mapping is correct regardless of integration level. What isn't portable is the address itself: `PRINT_REG` has been a compile-time constant, `#define PRINT_REG 0x1000_0000`, baked into the firmware image at build time, and the per-core offset math, `PRINT_REG + 100*HART_ID`, assumed `HART_ID` was a single number that the firmware, the [UVM monitor](../uvm-decode-and-payoff) and the rest of the chip all agree on. Both assumptions hold at IP level by construction, since the IP-level testbench only has this one block's view of the world, and both break the moment a SoC integration gives this block a different address and a different core-numbering scheme, because nothing about the scheme as built distinguishes "the address firmware was compiled against" from "the address this integration level actually assigned."

## What's fixable without PSS: make the address a fact firmware learns, not a fact it assumes

Recompiling firmware per integration level is the tempting shortcut and the wrong one: it means the SoC-level binary and the IP-level binary that was actually regression-tested are two different images, which quietly breaks the promise that what got verified is what ships. The fix that doesn't need a new standard has two halves. `PRINT_REG` stops being a compile-time constant and moves into a small config block that every integration level places at one fixed bootstrap address. And `HART_ID` keeps the one meaning that survives integration, the block's own index for the core, 0 to N-1, fixed per core at build time by the `-D` define [Turning a Debug Message Into 32 Bits](../encoding-messages-as-data) set up. That is what the message IDs already pack and what the monitor indexes its arrays by. It is deliberately not the core's `mhartid` register: RISC-V numbers harts across the whole SoC, so inside it this block's core 0 reads 5, and an index taken from `mhartid` would need `first_hart` subtracted on every message. The SoC's numbering is a separate fact, the number it gives the block's first core, and it lives in the config block for the code that needs it:

```c
/* Every integration level places this at the same fixed address: the one
 * thing that stays a compile-time constant is where to find out
 * everything else. */
typedef struct {
  uint32_t print_reg_base;  /* where this integration level put PRINT_REG */
  uint32_t first_hart;      /* the SoC's number for this block's core 0 */
} fw_boot_config_t;

#define BOOT_CFG ((const volatile fw_boot_config_t *)BOOT_CONFIG_ADDR)

void c_msg_4(uint32_t unique_id, uint32_t a1, uint32_t a2) {
  /* HART_ID is the block's own core index, the same at every level;
   * only the base moves. */
  uint32_t base = BOOT_CFG->print_reg_base + 100 * HART_ID;
  WRITE32(base,       unique_id);
  WRITE32(base + 0x4, a1);
  WRITE32(base + 0x8, a2);
}
```

Reading the config block on every message costs one extra uncached load per print. If that disturbs a timing-sensitive test, copy the base into a variable once at boot.

Code that has to talk in the SoC's numbering, such as an inter-processor interrupt to a core in another block, adds `first_hart` at that one point instead of every core's identity changing underneath the message scheme.

The UVM side needs the identical fix: the monitor's notion of `PRINT_REG` and of where the block's cores sit in the SoC's numbering have to come from the same per-environment source of truth, set through `uvm_config_db` at the SoC-level environment's build phase, not a `` `define`` shared with the IP-level testbench by coincidence. One firmware image, one config contract both sides read from, and the integration level is the only thing that changes between an IP-level run and an SoC-level run, not the binary and not the monitor's assumptions.

![The same firmware binary reading its PRINT_REG address, and where the SoC numbers its cores from, out of a config block at a fixed address instead of a compile-time constant, so the identical image works unmodified whether the block is tested standalone or inside a full SoC with a remapped address and a different core-numbering scheme](/images/fw/10-block-to-soc-firmware-reuse.svg)

## What this doesn't fix, and why that's honest rather than incomplete

An extra boot stage ahead of this block's firmware, a first-stage secure bootloader now running before it in the SoC integration, is a real dependency this pattern doesn't paper over: if that stage is what's responsible for placing the config block at `BOOT_CONFIG_ADDR` in the first place, the contract has to name that dependency explicitly rather than let it work by accident because the IP-level testbench never had a first stage to begin with. The pattern also assumes the block's code and data stay where the image was linked. The config block moves the addresses firmware talks to, not the ones it runs from, so every integration level still has to map the block's memories at the addresses the linker used, or the same binary fails before its first print. And none of this touches the harder problem DVCon's papers and PSS actually exist for: a block-level UVM sequence describing a DMA transfer scenario in SystemVerilog and an SoC-level C test describing the same scenario in embedded C are still two separately maintained descriptions of the same intent, and keeping them in sync as either one changes is a real, ongoing cost this article's fix does nothing about. Turning a hardcoded address into a boot-time config removes one specific, concrete failure mode this series' own scheme has at integration boundaries. It is not a substitute for the actual test-intent-portability problem, and claiming otherwise would be the kind of overclaim this series has tried not to make anywhere else.

---

*Next: [What Coverage Even Means for Firmware on RTL](../firmware-code-coverage) — closing the series on completeness instead of debug.*
