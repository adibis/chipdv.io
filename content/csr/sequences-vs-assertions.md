---
title: "Sequences vs. Assertions for Register Behavior"
weight: 9
date: 2026-11-24
publishDate: 2026-11-24
draft: false
description: "Which access-type semantics a generic RAL sequence catches cheaply, and which ones are actually a formal property's job."
prev: /csr/register-callbacks
next: /csr/register-extensions
---

Every article in this series so far has been about getting more out of dynamic, sequence-based register verification: better sequences, better models, better exclusion handling. At some point the honest answer to "how do we verify this behavior" stops being "write a more careful sequence" and becomes "this is what SVA and formal tools are for." Knowing where that line falls is the difference between a register verification plan that scales and one that keeps adding directed sequences to chase timing corners a simulation was never going to hit reliably anyway.

## What sequences are good at

A RAL sequence, generic or directed, is fundamentally a black-box value check: drive a transaction, observe a result, compare against an expected value. That's the right tool for anything where the property of interest is "the data coming out is correct" across a large number of registers: the plain RW sweep from [What the Built-in Sequences Actually Test](../builtin-sequence-limits), the reset-value check, the access-policy consistency check. Cheap to write once and apply across an entire register map, and it directly exercises the actual bus path end to end, which a testbench built purely around formal properties never does. A sequence proves the real driver, the real adapter, and the real DUT interconnect all agree on a value, not just that an isolated property holds against an abstracted model of the interface.

![RAL sequences cover value correctness cheaply across the whole map; SVA and formal cover the small surface of temporal, simultaneity-dependent behavior exhaustively](/images/csr/09-sequences-vs-assertions.svg)

What a sequence is bad at is timing. A single simulation run samples one specific interleaving of events. A directed sequence for a W1C register can confirm that, in the specific timing the test happened to construct, writing 1 clears the bit. It can't confirm the clear behaves correctly if hardware sets the bit in the exact same cycle software's clear write arrives. That's one interleaving out of a whole space of possible timing relationships, and a dynamic test only ever samples the ones someone thought to construct.

## Where access-type semantics actually belong

Take the two hardest cases from this series and look at what kind of check actually resolves them: a W1C bit hardware can set asynchronously, and the SoC-level parallel access race from [SoC-Level Register Stress Patterns](../soc-stress-patterns). Both are fundamentally about what happens when two events are simultaneous or nearly so, not about whether a value is correct in the common case. That's a temporal property. The honest way to check "if a hardware set and a software clear arrive on the same cycle, the resolution is always X" is a formal property, verified exhaustively across every reachable timing relationship a model checker can enumerate, not a directed sequence constructing one specific timing and hoping it's the interesting one.

Which event wins is the spec's call. Many designs give the hardware set priority so an event arriving during the clear isn't lost; this one specifies that the clear wins. Either way the property states the rule once:

```systemverilog
// simplified: this design's spec says the clear wins when a hw set and
// a sw clear of the same W1C bit land on the same edge
property w1c_clear_priority;
  @(posedge clk)
  (hw_set_pulse && sw_write_clear) |=> !int_status_bit;
endproperty
assert property (w1c_clear_priority);
```

A sequence-based test could spend real engineering effort constructing a scenario where the hardware event and the software write land in the same cycle. Here's what that effort actually looks like:

```systemverilog
task directed_simultaneous_clear_seq::body();
  uvm_status_e status;

  // fire the hw-set condition on a specific edge, through a testbench
  // hook into the interrupt source, timed by hand against how long this
  // bus protocol takes to land a write's data phase
  fork
    begin
      @(posedge vif.clk);
      vif.pulse_hw_set();
    end
    begin
      // the write's data phase needs to land on that same edge:
      // tuned against this specific adapter's known latency, by hand
      #(WRITE_DATA_PHASE_OFFSET);
      csr.int_status.write(status, 32'h1);
    end
  join

  // mirror() re-reads and updates the model; the field's mirrored value
  // afterward is what tells us whether the clear won
  csr.int_status.mirror(status, UVM_NO_CHECK);
  if (csr.int_status.pending.get_mirrored_value() !== 1'b0)
    `uvm_error("W1C_RACE", "clear did not win on simultaneous set")
endtask
```

`WRITE_DATA_PHASE_OFFSET` is a number someone measured from a waveform and hardcoded. It's specific to one adapter's timing, breaks silently if the bus protocol's latency changes, and even when it's right, it only ever constructs the exact-same-cycle case. It says nothing about set arriving one cycle early, one cycle late, or spanning a clock-domain-crossing boundary if `int_gen` and the register bus are in different domains. Getting this one directed test to reliably hit the race at all, across simulator scheduling differences, is itself nontrivial. The property from the previous section proves the same claim for every timing relationship a model checker can reach (if `int_gen` sits in another clock domain, that means every relationship after the synchronizer: formal treats the synchronizer as ideal, and metastability is the CDC tool's job), written once, with no adapter-specific offset to keep in sync as the design changes. That's the actual comparison: a sequence that took real effort to construct one sample, against a property that took less code to prove the general case.

## What this means for the SoC-level parallel access tests

The dynamic parallel-access test from [SoC-Level Register Stress Patterns](../soc-stress-patterns) is still worth having. It exercises the real bridge, the real arbitration RTL, the real bus protocol timing, none of which a formal property checking an abstracted register interface would touch. But its scoreboard, which has to accept either of two legal orderings, is implicitly admitting the property being checked is "the arbiter always resolves to one of the legal orderings, never a torn value," exactly the kind of invariant a formal property on the arbiter's internal grant logic can check exhaustively, independent of whichever specific interleaving the dynamic test's random seed happened to produce that run. The dynamic test buys integration confidence. The formal property is the actual proof the property holds in general. Neither replaces the other.

## A practical allocation

Use RAL sequences, generic and directed, as the default for the bulk of the register map: value correctness, access-type consistency, reset behavior, because that's a large surface area covered cheaply and it directly exercises the real path end to end. Reserve SVA and formal effort specifically for the access types and scenarios in this series that are inherently about simultaneity and ordering: W1C/W1S set-clear races, RC/RS read-triggered side effects that could interact with another concurrent access, and the shared-bridge arbitration invariants from [SoC-Level Register Stress Patterns](../soc-stress-patterns). That's a small fraction of the total register count on most projects, but it's precisely the fraction where a passing dynamic test provides the least actual confidence, because the bug those registers are prone to only shows up in a timing window a directed sequence has to get lucky to construct.

## Where the first nine articles leave off

Across these nine articles the throughline stayed the same: the built-in RAL machinery handles the common case well and says nothing about the rest, and the rest isn't a small edge case. It's write-1-to-clear semantics, volatile registers, multi-master contention, and the whole question of what shouldn't be tested generically at all. None of it needs exotic tooling. It needs treating access type, volatility, and ownership as explicit properties tracked in the model and in a scalable waiver scheme, rather than tribal knowledge living in whichever engineer wrote the original sweep sequence and happened to remember which registers were dangerous to touch.

What's left is the machinery for carrying context through a register access that the model itself doesn't hold, and for reusing that same model cleanly as it moves from a block environment through subsystem and SoC integration, which is where the next articles pick up.

---

*Next: [Register Transaction Extensions](../register-extensions)*
