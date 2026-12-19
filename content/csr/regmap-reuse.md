---
title: "Reg Map Reuse: One Model, Every Integration Level"
weight: 11
date: 2026-12-08
publishDate: 2026-12-08
draft: false
description: "A register model built once at block level, reachable through different physical paths at subsystem and SoC integration, without rewriting a single sequence."
prev: /csr/register-extensions
next: /csr/per-register-map-sbus-smbus
---

A register model gets written once, against a block-level environment, by whoever owns that block. By the time it's integrated into a subsystem, and again into a full SoC, it's typically reachable through a different physical path than it was at the block level: a different bus, a different base address, sometimes a completely different bridge sitting in front of it. The naive response is to maintain a second copy of the register model per integration level, or worse, a second set of sequences. Neither is necessary. `uvm_reg_map` exists specifically to decouple "what the registers are" from "how you currently reach them," and using it properly means the same sequences written at block level keep working, unmodified, at every level above it.

## What a map actually represents

A `uvm_reg_map` is a physical address space, not a register model. The model, `uvm_reg_block` and its registers and fields, describes what the registers are and how they behave. A map describes one specific way to reach them: a base address, a bus width, and a binding to a sequencer and adapter that know how to turn a register access into a bus transaction on that particular path.

```systemverilog
class periph_block extends uvm_reg_block;
  rand ctrl_reg   ctrl;
  rand status_reg status;

  function void build();
    ctrl   = ctrl_reg::type_id::create("ctrl");
    status = status_reg::type_id::create("status");
    ctrl.configure(this);
    status.configure(this);

    // create_map(name, base_addr, n_bytes, endianness, byte_addressing):
    // the "4" is the bus width in bytes. byte_addressing defaults to 1, so
    // offsets are byte addresses and status sits one 32-bit word after ctrl
    default_map = create_map("apb_map", 0, 4, UVM_LITTLE_ENDIAN);
    default_map.add_reg(ctrl,   'h00, "RW");
    default_map.add_reg(status, 'h04, "RO");
  endfunction
endclass
```

Nothing here says anything about where `periph_block` sits in a larger system. That's deliberate. The block doesn't know, and shouldn't need to.

## The same register, reachable through more than one map

A block can create more than one map, and the same register can be added to each. This is how a block that's reachable through two genuinely different physical interfaces, a debug APB port and the primary AXI fabric, gets modeled once instead of twice:

```systemverilog
// apb_map and axi_map are uvm_reg_map members of periph_block
function void periph_block::build();
  // ... register creation as above ...

  apb_map = create_map("apb_map", 0, 4, UVM_LITTLE_ENDIAN);
  apb_map.add_reg(ctrl, 'h00, "RW");
  apb_map.add_reg(status, 'h04, "RO");

  axi_map = create_map("axi_map", 0, 4, UVM_LITTLE_ENDIAN);
  axi_map.add_reg(ctrl, 'h1000, "RW");
  axi_map.add_reg(status, 'h1004, "RO");

  default_map = apb_map;   // what an access with no .map() argument uses
endfunction
```

`ctrl` and `status` are the same field objects either way, one mirrored value, one desired value, per [UVM RAL Fundamentals](../ral-fundamentals). Only the offset and the map differ. A sequence that writes `ctrl` doesn't reference an address at all; it references the register object, and the map used to reach it is supplied separately.

![The same register reachable through two maps at block level, and the same map composed upward through add_submap() into subsystem and SoC address spaces without ctrl or status ever being redeclared](/images/csr/11-map-composition.svg)

## Binding a map to a sequencer and adapter

Each top-level map gets its own sequencer and adapter, set once during environment build:

```systemverilog
function void periph_env::connect_phase(uvm_phase phase);
  reg_block.apb_map.set_sequencer(apb_agent.sequencer, apb_adapter);
  reg_block.axi_map.set_sequencer(axi_agent.sequencer, axi_adapter);
endfunction
```

This is the actual point of the whole mechanism: the adapter, which is protocol-specific and often integration-level-specific, is bound to the map, not to the register or the sequence. A sequence that calls `reg_block.ctrl.write(st, data, .map(reg_block.apb_map))` goes out over APB. The identical sequence, called with `.map(reg_block.axi_map)` instead, goes out over AXI. Nothing about the sequence's logic changes.

## Reuse at subsystem and SoC integration

The pattern that actually saves the rewrite: a subsystem or SoC-level environment doesn't need to redefine the block's registers or its sequences at all. It creates a new map at its own level, and adds the block's existing map into it via `add_submap()`:

```systemverilog
function void subsystem_block::build();
  periph = periph_block::type_id::create("periph");
  periph.configure(this);
  periph.build();

  default_map = create_map("subsystem_map", 0, 4, UVM_LITTLE_ENDIAN);
  default_map.add_submap(periph.apb_map, 'h4000_0000);
endfunction
```

Every register in `periph_block` is now reachable through `subsystem_map` at `periph_block`'s own offsets plus the offset passed to `add_submap()`. The SoC level above the subsystem does the same thing again, one level up, and the offsets add: with the subsystem placed at `'hA000_0000` in the SoC map, `ctrl` ends up at `'hE000_0000`. At no point does anyone re-declare `ctrl` or `status`.

What makes the sequences portable is how UVM picks the path for an access. A map that has been added to a parent no longer uses its own sequencer and adapter: every access through it is routed to its root map, the top of the `add_submap()` chain, and goes out on whatever sequencer and adapter that root map was bound to, at the fully resolved address. So a sequence that was written and debugged against the block-level environment, passing `periph.apb_map`, keeps passing `periph.apb_map` at subsystem and SoC level and needs no change at all. The block environment's own `set_sequencer()` call on `apb_map` simply stops mattering once the map has a parent.

Two consequences are worth knowing before integration. A map can have only one parent, so `axi_map` can't also be added under `subsystem_map`; if the subsystem reaches the block over both paths, the second path needs its own root map with its own binding. And because the root map's adapter does the work at subsystem and SoC level, that adapter has to understand every block underneath it, which is where the adapter assumptions in the last section start to hurt.

## The same model, a different reset value per instance

Everything above assumes `periph_block` means one thing regardless of where it's instantiated. That holds for behavior and for address reachability, but not always for reset values. A block that's instantiated three times in the same SoC, three DMA channels off one register template, often needs a different reset value per instance for at least one field: a channel ID hardwired at reset, a default priority level set by a strap, a calibration default written by fuses at power-up and modeled as the register's post-reset state. The register's *behavior* is identical across all three instances. Its *reset value* isn't, and that's a property of the specific instantiation, not the block.

Modeling this as three separate register classes, one per instance, duplicates everything else about the block to change one number. The mechanism that actually fits is the same one RAL already gives you for configuring a register post-construction, calling `set_reset()` on the specific field after `build()` runs, once per instance, before `reset()` or any reset-checking sequence uses that value. It belongs in the SoC register block's own `build()`, where the instances are created and placed in the map, not in an environment that would leave them outside it:

```systemverilog
function void soc_block::build();
  default_map = create_map("soc_map", 0, 4, UVM_LITTLE_ENDIAN);
  foreach (dma_ch[i]) begin
    dma_ch[i] = dma_block::type_id::create($sformatf("dma_ch%0d", i));
    dma_ch[i].configure(this);
    dma_ch[i].build();
    // strap-tied channel ID: set on the field, so the other fields in
    // chan_cfg keep the template's reset values
    dma_ch[i].chan_cfg.chan_id.set_reset(i);
    default_map.add_submap(dma_ch[i].default_map, 'h2000_0000 + i * 'h1000);
  end
endfunction
// the top of the model calls lock_model() once, after every build() has run
```

`set_reset()` updates the field's reset value in the model, the same value `reg_hw_reset_seq` from [What the Built-in Sequences Actually Test](../builtin-sequence-limits) checks the DUT against; the test has to run that sequence straight after the DUT comes out of reset, since the sequence doesn't cause or wait for one. Calling `set_reset()` on the register instead of the field would rewrite the reset value of every field in it. Skip this and the built-in reset-check sequence fails on every instance whose strap differs from whatever reset value the block's original author happened to hardcode when nobody had a second instance to think about yet, a false failure that has nothing to do with the DUT and everything to do with the model not knowing an instance-specific fact the environment already has.

## What actually breaks reuse in practice

The mechanism works cleanly. What breaks it in real projects is usually one of three things. A sequence that hardcodes an address instead of referencing the register object, defeating the entire point of the model, and the first thing to check when a sequence "doesn't port" to a higher level. A sequence that assumes a specific map is the default without taking one as an argument or reading it from configuration, which works fine in the block-level environment where there's only one map that matters and silently breaks the moment a second map enters the picture at integration. And an adapter that encodes assumptions specific to one integration level, a fixed burst length, a specific ID width, baked in rather than parameterized, which then has to be duplicated and modified rather than reused as-is when the same register traffic needs to flow through a different bus at the next level up.

None of these are RAL limitations. They're the same discipline [RAL Generation in Practice](../ral-generation) argues for at the model level, applied to the map and the sequence: keep the parts that are level-specific, the adapter, the base address, the map, cleanly separated from the parts that aren't, and reuse falls out automatically.

---

*Next: [The Per-Register Map Trick for SBUS/SMBus Access](../per-register-map-sbus-smbus)*
