---
title: "Indirect Registers: When the Address Space Runs Out of Room"
weight: 13
date: 2026-12-10
publishDate: 2026-12-10
draft: false
description: "A PLL trim table with 200 entries and no address space to give each one its own offset. Index register, data window, and the UVM class most teams don't know exists."
prev: /csr/per-register-map-sbus-smbus
---

An analog trim table needs 200 entries, one per process/voltage/temperature corner the calibration flow characterizes, and the register bus around it has room for maybe eight more addresses before it collides with the next block's window. Nobody's shipping an address map with 200 new offsets for a table that's read once or twice per boot. What the hardware exposes instead is two registers: write an index to one, then read or write a fixed data window at the other, and whichever trim entry the index currently names is the one the data window reaches.

Every logical register in that table shares the same address. A `uvm_reg` mapped the normal way, at one fixed offset, has no way to represent that at all, because the whole premise of a direct-mapped register is that its address is enough to know which register you're touching. Here it isn't.

## What the naive model gets wrong

The instinct that gets reached for first is to model only the two registers that have addresses, `trim_idx` and `trim_data`, and let sequences drive them by hand:

```systemverilog
// the pattern before anyone reaches for the real mechanism:
// every sequence that touches the trim table re-derives this by hand
task read_trim_entry(int entry, output bit [15:0] value);
  uvm_status_e status;
  trim_idx.write(status, entry);
  trim_data.read(status, value);
endtask
```

This works, in the sense that it produces correct bus traffic. What it doesn't produce is a register model that knows anything about entry 47's value versus entry 12's. `trim_data`'s mirrored value is whatever the last access happened to leave there, one shared mirror standing in for 200 logically distinct registers, which means the predictor from [UVM RAL Fundamentals](../ral-fundamentals) can't do its job: it has nowhere to record "entry 47 currently mirrors 0x3A02" as a fact distinct from entry 12's. Every sequence that touches the table ends up re-deriving the two-step access pattern itself, and every one of them is a candidate to get the order wrong (read before the index write lands) or to forget to re-issue the index write after a previous sequence left it pointed somewhere else.

## `uvm_reg_indirect_data`: the class most teams don't know ships

UVM has a purpose-built class for exactly this, `uvm_reg_indirect_data`, and it's easy to spend years writing RAL models without meeting it. It doesn't replace `trim_idx`; that's still an ordinary register mapped at its own address. What it replaces is `trim_data`: instead of modeling the data window as a plain register with one shared mirror, `uvm_reg_indirect_data` is configured against the index register and an array of logical registers, one per table entry, none of which ever gets an address of its own:

```systemverilog
class trim_idx_reg extends uvm_reg;
  `uvm_object_utils(trim_idx_reg)
  rand uvm_reg_field idx;
  function new(string name = "trim_idx_reg");
    super.new(name, 8, UVM_NO_COVERAGE);
  endfunction
  virtual function void build();
    idx = uvm_reg_field::type_id::create("idx");
    idx.configure(this, 8, 0, "RW", 0, 8'h00, 1, 1, 1);
  endfunction
endclass

class trim_entry_reg extends uvm_reg;
  `uvm_object_utils(trim_entry_reg)
  rand uvm_reg_field value;
  function new(string name = "trim_entry_reg");
    super.new(name, 16, UVM_NO_COVERAGE);
  endfunction
  virtual function void build();
    value = uvm_reg_field::type_id::create("value");
    value.configure(this, 16, 0, "RW", 0, 16'h0000, 1, 1, 1);
  endfunction
endclass

class trim_data_reg extends uvm_reg_indirect_data;
  `uvm_object_utils(trim_data_reg)
  function new(string name = "trim_data_reg");
    super.new(name, 16, UVM_NO_COVERAGE);   // 16 bits wide, matches each entry
  endfunction
endclass

class trim_table_block extends uvm_reg_block;
  `uvm_object_utils(trim_table_block)
  rand trim_idx_reg  trim_idx;
  rand trim_data_reg trim_data;
  // uvm_reg, not trim_entry_reg: configure() takes a uvm_reg array
  rand uvm_reg       trim_entry[200];

  function new(string name = "trim_table_block");
    super.new(name, UVM_NO_COVERAGE);
  endfunction

  virtual function void build();
    trim_idx = trim_idx_reg::type_id::create("trim_idx");
    trim_idx.configure(this);
    trim_idx.build();

    foreach (trim_entry[i]) begin
      trim_entry_reg e = trim_entry_reg::type_id::create($sformatf("trim_entry_%0d", i));
      e.configure(this);
      e.build();  // through the subclass handle: uvm_reg itself has no build()
      trim_entry[i] = e;
      // no add_reg(): an entry has no address of its own
    end

    trim_data = trim_data_reg::type_id::create("trim_data");
    // index register, the table it selects into, parent block
    trim_data.configure(trim_idx, trim_entry, this);
    trim_data.build();

    default_map = create_map("trim_map", 0, 4, UVM_LITTLE_ENDIAN);
    default_map.add_reg(trim_idx,  'h00, "RW");
    default_map.add_reg(trim_data, 'h04, "RW");   // the one address 200 entries share
  endfunction
endclass
```

`configure()` does more than record the relationship. An access to `trim_data` now predicts into whichever entry `trim_idx`'s desired value names, so a write after `trim_idx` holds `47` updates `trim_entry[47]`'s mirror, not a shared one. And when `trim_data` is added to a map, every entry goes into that map too, with no address but with a frontdoor of its own: write the entry's index to `trim_idx`, then access `trim_data`, holding both registers so no other RAL access to either one can slip in between. Tests stop spelling out the two steps at all:

```systemverilog
uvm_status_e status;
trim_entry[47].write(status, 16'h3A02);  // index write, then data write
// trim_entry[47].get_mirrored_value() == 16'h3A02
// trim_entry[12].get_mirrored_value() keeps its own value

// with nothing else using the table, the two steps by hand still predict correctly
trim_idx.write(status, 12);
trim_data.write(status, 16'h0115);       // lands in trim_entry[12]'s mirror
```

![An index register and a shared data window reaching 200 unaddressed logical registers behind them; uvm_reg_indirect_data attributes each data-window access to whichever entry the index currently names](/images/csr/13-indirect-register-model.svg)

## Two sequences, one index register

The index register is state that every access to the table shares, and two sequences can use the table at once: a calibration sequence updating one entry while a check sequence reads back another, both started together by a virtual sequence. Done by hand, each access is two register calls:

```systemverilog
fork
  begin : seq_a
    uvm_status_e st;
    trim_idx.write(st, 47);
    trim_data.write(st, 16'h3A02);
  end
  begin : seq_b
    uvm_status_e st;
    uvm_reg_data_t v;
    trim_idx.write(st, 12);
    trim_data.read(st, v);
  end
join
```

Each call takes a lock on its register, a semaphore inside `uvm_reg` rather than the sequencer's `lock()`, and releases it when the call returns. Nothing holds the index for A once its index write returns, including while its data write is on the bus. With auto-prediction, that breaks the model even when the bus traffic is in the right order: `trim_idx.write()` calls `set()`, updating the register's desired value, as soon as it takes the lock, before anything goes on the bus, and `trim_data` picks the entry it predicts into from `trim_idx`'s desired value. B's index write can change that value before A's data write goes out, or while it's on the bus, and the model records A's write against entry 12. With an explicit predictor, it depends on the monitor: if it reports A's index write before B's `set()`, that `set()` overwrites it and A's data write is again recorded against entry 12; if it reports later, the prediction restores 47 and the model happens to come out right.

The walk below starts from reset, with entry 12 then loaded with `'h0115`. It runs the fork above, then, from the same starting values, the same two accesses through the entry frontdoors, following a simulation of the model above with auto-prediction on and the sequencer's default arbitration (Verilator 5.054, UVM 2020).

{{< flow "csr-indirect-race" >}}

The bus order is fragile too. In the walk, A's data request reaches the sequencer before B's index request, and the default FIFO arbitration grants them in that order. Put any wait between A's two calls, even a `#0`, or switch the sequencer to an arbitration mode such as `UVM_SEQ_ARB_RANDOM`, and B's index write can be granted first; even with no wait and FIFO arbitration, nothing in the language guarantees A's request is queued first. Then `'h3A02` lands in entry 12 in the hardware as well as in the model. The model agrees with the wrong hardware, so every mirror check passes. Only a check against an independent expectation catches it: what B should have read, or what entry 47 should now hold.

The frontdoor closes both holes. It holds the locks on both `trim_idx` and `trim_data` from its index write until its data access completes, so B waits for A's whole access, not just its first call. And it writes the index without calling `set()`, so the model's index moves only when that write is predicted, never ahead of the bus. The second property is what keeps the model right with an explicit `uvm_reg_predictor` as well, where the locks can be released before the monitor reports A's data write. One exception to the first property: if the frontdoor's index write fails, the UVM 2020 frontdoor returns without releasing either lock, and every later access to the table hangs.

That protection covers only accesses that go through the entries. A sequence that still drives `trim_idx` and `trim_data` by hand holds neither lock between its two calls. If a frontdoor access is waiting for `trim_idx`, it can take both locks in that gap and move the index before the hand-written data access goes out. A wait between the calls makes that likely, and even without one, nothing in the language rules it out. In the same simulation, with A going through its entry frontdoor and B by hand with a `#0` between its calls, B's read of entry 12 returned entry 47's new value. An explicit predictor adds the model hole back too: the hand-written `write()` still calls `set()` the moment it takes the lock, and if the monitor reports the frontdoor's data write only after the driver finishes it, that `set()` can land first and the write is recorded against the wrong entry.

A sequence that drives bus items straight at the sequencer takes no lock at all, and neither does anything outside the register model, such as firmware running on a CPU model. Route every register-model access to the table through the entries. The register model can't protect against the rest: anything else that reaches the index register has to stay out of the register model's index-then-data pairs, and the register model has to stay out of that agent's pairs too, for example with a semaphore or handshake both sides honor. A sequencer `lock()` around a sequence's two bus items only does half of that: the entry frontdoor holds the register locks, not the sequencer, so a sequence whose `lock()` is granted while a frontdoor's index write is on the bus still gets its two items onto the bus before the frontdoor's data access. Wrapping hand-written register-model calls in `lock()` instead can deadlock: the calls wait for the register locks the frontdoor holds, and the frontdoor's data item waits for the sequencer. (Unless each call passes the locking sequence as `parent`, they also block on the lock itself.)

## What the built-in sequences do with it

With the naive model, the built-in sequences from [What the Built-in Sequences Actually Test](../builtin-sequence-limits) see two registers and nothing behind them. With `uvm_reg_indirect_data` they see all 200 entries, because each one now sits in the map behind its frontdoor. `reg_hw_reset_seq` reads every entry's reset value and `reg_bit_bash_seq` bashes every bit of every entry, each access going index first, then data. `trim_data` itself is skipped: `configure()` sets `NO_REG_TESTS` on it, the `uvm_resource_db` flag every built-in sequence checks before touching a register, since a window whose meaning depends on another register can't be checked on its own.

This is the same move as the per-register frontdoor in [The Per-Register Map Trick for SBUS/SMBus Access](../per-register-map-sbus-smbus): teach the model how each register is really reached, and the generic sequences come along for free. Three things still need a decision:

- **Run time.** Bit bash on 200 16-bit entries means tens of thousands of bus transactions, every access doubled by the index write. Run it in a nightly regression, not on every commit.
- **Reset values.** A trim table loaded from OTP after reset has no fixed reset value, yet the model above gives every entry a reset value of zero, so `reg_hw_reset_seq` will flag every entry OTP loads with anything else. Say so in the model instead: configure the `value` field with `has_reset` cleared (`value.configure(this, 16, 0, "RW", 0, 16'h0000, 0, 1, 1)`), and the sequence skips it. When the model comes from a generator you can't change, exclude the entries from that one test:

```systemverilog
foreach (trim_entry[i])
  uvm_resource_db#(bit)::set({"REG::", trim_entry[i].get_full_name()},
                             "NO_REG_HW_RESET_TEST", 1, this);
```

- **Backdoor.** `reg_access_seq` checks each frontdoor access against a backdoor read, and skips, with a warning, every register that has no backdoor. Whether the entries have one is the next question.

## Backdoor access mostly isn't available here, and that's a real limit, not an oversight

A register with a fixed address usually has a backdoor path: an HDL hierarchical reference straight to the flop or memory bit backing it, useful for RAL's `peek()`/`poke()` and for fast-forwarding a scenario without waiting for a frontdoor sequence. An indirectly-accessed entry frequently has no equivalent. A 200-entry trim table is as likely to be backed by an OTP-fed shift register, a small embedded SRAM addressed by the index value, or logic that computes an entry rather than storing it, as it is to be 200 individually named flops with a hierarchical path apiece. Where that's true, `trim_entry[47]` has no HDL path, and `peek()`/`poke()` on it fail with an error. A backdoor write to `trim_data` is no way around it either: `uvm_reg_indirect_data` warns and turns it into a frontdoor write. When the table really is an SRAM indexed by the entry number, give each entry its own path into the array, and `peek()`, `poke()` and `reg_access_seq` all work again:

```systemverilog
foreach (trim_entry[i])
  trim_entry[i].add_hdl_path_slice($sformatf("u_trim_ram.mem[%0d]", i), 0, 16);
```

Those paths are relative: they resolve under the block's own root, set with `add_hdl_path()` on the block (`blk.add_hdl_path("tb_top.u_dut.u_trim")`).

Confirm what the RTL implements before writing those paths. When there's nothing to point them at, every access to the table goes frontdoor, index write and all, with the timing cost that implies.

---

*Next: What "Covered" Means for a Register Map*
