---
title: "The Per-Register Map Trick for SBUS/SMBus Access"
weight: 12
date: 2026-12-18
publishDate: 2026-12-18
draft: false
description: "Some registers sit behind a second, sparser, narrower bus. A sparse map, with a per-register frontdoor where the device needs one, fits; a full second map doesn't."
prev: /csr/regmap-reuse
next: /csr/indirect-register-access
---

[Reg Map Reuse: One Model, Every Integration Level](../regmap-reuse) covers the clean case: a block reachable through two physical interfaces, both addressing the full register set, differing only in protocol. Real SoCs have a messier variant of the same problem. A side-channel bus, SMBus for out-of-band power and thermal management, a vendor's internal sideband for configuration and debug, sometimes a sideband for firmware bring-up before the main fabric is even trained, often reaches only a couple of registers out of the block's full set, and reaches them at a different width than the main bus does. SMBus moves a byte or a 16-bit word per transaction unless the device implements block transfers, so a 32-bit register on the main AXI fabric often shows up on SMBus as four byte-wide command codes. `add_submap()` from [Reg Map Reuse: One Model, Every Integration Level](../regmap-reuse) assumes both sides describe the same register set over the same kind of bus. Neither assumption holds here.

## Why a full second map is the wrong shape

Trying to model the side-channel path the same way as a second full interface runs into two mismatches immediately. Coverage mismatch: SMBus might expose two registers out of the block's forty, and adding the other thirty-eight to a map they aren't reachable through lies about what's testable on that path. A built-in sequence run against that map would try to reach all forty over SMBus and report thirty-eight failures that say nothing about the DUT. Width mismatch: a `uvm_reg_map`'s bus width, the `n_bytes` argument to `create_map()`, is one value for the whole map. A map built for a 4-byte AXI bus can't also describe a path that moves one byte per transaction.

## The sparse map

The fix is to give the side-channel path its own map, but populate it with only the registers actually reachable through it, at whatever offsets make sense for that path, independent of the main map's layout entirely:

```systemverilog
function void periph_block::build();
  // main register set, full AXI map as covered earlier in this series
  axi_map = create_map("axi_map", 0, 4, UVM_LITTLE_ENDIAN);
  axi_map.add_reg(ctrl,        'h1000, "RW");
  axi_map.add_reg(status,      'h1004, "RO");
  axi_map.add_reg(therm_limit, 'h1008, "RW");
  // ... the other 37 registers, none of them reachable over SMBus

  // sparse side-channel map: a 1-byte bus, holding only the registers
  // SMBus can actually see, at the device's own command codes. Each 32-bit
  // register spans four of them: therm_limit is 'h10-'h13, status 'h14-'h17
  smbus_map = create_map("smbus_map", 0, 1, UVM_LITTLE_ENDIAN);
  smbus_map.add_reg(therm_limit, 'h10, "RW");
  smbus_map.add_reg(status,      'h14, "RO");
endfunction
```

`therm_limit` and `status` are still the same register objects as in `axi_map`, one mirrored value each, exactly the guarantee [UVM RAL Fundamentals](../ral-fundamentals) describes. The other thirty-eight registers simply never appear in `smbus_map`, and nothing about that map's construction needs to know why. It only lists what's actually there.

![axi_map holds all forty registers on a 4-byte bus; smbus_map holds only therm_limit and status on a 1-byte bus, as the same register objects; one write to therm_limit through smbus_map is split by the map into four byte accesses at 'h10 to 'h13, and the adapter turns each into one SMBus Write Byte](/images/csr/12-sparse-map-fragmentation.svg)

## Who splits the register into bytes

Declaring `smbus_map` with a 1-byte bus does more than set the addressing. When a 32-bit register is accessed through a map whose bus is narrower than the register, the map itself splits the access: one `therm_limit.write()` becomes four `uvm_reg_bus_op` accesses at `'h10` through `'h13`, each carrying one byte of the value, and the map calls the adapter's `reg2bus()` once for each. The adapter never sees a 32-bit value, so its job is the ordinary one, one bus operation in, one bus transaction out:

```systemverilog
class smbus_reg_adapter extends uvm_reg_adapter;
  `uvm_object_utils(smbus_reg_adapter)

  // The map has already split each register access into byte accesses at
  // consecutive addresses; each one is a single Write Byte or Read Byte.
  function uvm_sequence_item reg2bus(const ref uvm_reg_bus_op rw);
    smbus_item item = smbus_item::type_id::create("item");
    item.command = rw.addr[7:0];
    item.write   = (rw.kind == UVM_WRITE);
    item.data    = rw.data[7:0];
    return item;
  endfunction

  function void bus2reg(uvm_sequence_item bus_item, ref uvm_reg_bus_op rw);
    smbus_item item;
    if (!$cast(item, bus_item)) `uvm_fatal("SMBUS_ADAPTER", "not an smbus_item")
    rw.kind   = item.write ? UVM_WRITE : UVM_READ;
    rw.addr   = item.command;
    rw.data   = item.data;
    rw.status = item.nacked ? UVM_NOT_OK : UVM_IS_OK;
  endfunction
endclass
```

The map is bound to the SMBus agent like any other root map, and an explicit predictor on the SMBus monitor gets `smbus_map` as its map. The predictor collects the four byte accesses that make up one register and updates the mirror only once it has all of them, so `therm_limit`'s mirror never holds a value with one byte new and three bytes old:

```systemverilog
function void periph_env::connect_phase(uvm_phase phase);
  reg_block.smbus_map.set_sequencer(smbus_agent.sequencer, smbus_adapter);
  smbus_predictor.map     = reg_block.smbus_map;
  smbus_predictor.adapter = smbus_adapter;
  smbus_agent.monitor.ap.connect(smbus_predictor.bus_in);
endfunction
```

From the sequence's point of view, `therm_limit.write(st, value, .map(reg_block.smbus_map))` is a single, ordinary register write. Whether it costs one bus transaction or four is entirely below the map boundary.

## When the device wants one transaction per register

Some SMBus devices expose a 32-bit register as a single Block Write and Block Read under one command code, not as four byte-wide ones. The map's automatic split is then the wrong shape: the device expects one transaction carrying four data bytes. This is where the per-register part of the trick comes in. `add_reg()` takes an optional frontdoor, a `uvm_reg_frontdoor` sequence that replaces the map's path for that one register on that one map:

```systemverilog
therm_fd = smbus_block_frontdoor::type_id::create("therm_fd");
smbus_map.add_reg(therm_limit, 'h10, "RW", 0, therm_fd);
```

The frontdoor's `body()` receives the whole register access, builds one Block Write or Block Read with the full 32-bit value, and runs it on the SMBus sequencer itself. Registers on the same map without a frontdoor keep the byte-wide path. The cost is that the frontdoor bypasses the adapter, and the explicit predictor on the SMBus monitor still sees the Block Write or Block Read go past. The byte adapter's `bus2reg()` has to recognize block transactions and map them to an address outside `smbus_map`, so the predictor ignores them instead of opening a byte-wise prediction it can never complete. Prediction for the frontdoor registers then comes from the frontdoor itself, which calls `predict()` with `UVM_PREDICT_WRITE` or `UVM_PREDICT_READ` once its block transfer completes, and skips it if the device NACKed. A plain `predict()` defaults to a direct prediction, which UVM refuses while the register's own access is still in flight.

## When this is actually worth building

This is more adapter work than the clean multi-interface case in [Reg Map Reuse: One Model, Every Integration Level](../regmap-reuse), and it's worth being honest about when that cost pays for itself. If the side channel exposes one or two registers and the only thing anyone needs to verify is "can firmware read the thermal limit over SMBus before the main fabric is up," a hand-written directed sequence talking to the SMBus agent directly, with no RAL involvement at all, is probably less total engineering than standing up a sparse map, an adapter and a predictor for a two-register surface. The sparse-map approach earns its cost when the side-channel surface is large enough, or changes often enough, that keeping a second hand-maintained set of directed tests in sync with the main register map's evolution becomes its own maintenance burden. At that point, reusing the same generated register model ([RAL Generation in Practice](../ral-generation)) and the same mirrored-value tracking through a second, sparse, byte-wide map is meaningfully less work than maintaining two parallel descriptions of the same hardware by hand.

---

*Next: [Indirect Registers: When the Address Space Runs Out of Room](../indirect-register-access)*
