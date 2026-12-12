---
title: "Boundary Assertions for Register-Triggered Reset"
weight: 7
date: 2026-11-27
publishDate: 2026-11-27
draft: false
description: "A register write completing tells you the bus transaction succeeded. It says nothing about whether the reset and clamp pins it triggered actually moved."
prev: /reuse/reset-driver-override
next: /reuse/reset-best-practices
---

`csr_reset_driver` from [the driver-override article](../reset-driver-override) issues a register write and returns once the bus transaction completes. `status == UVM_IS_OK` proves the write landed. It proves nothing about what happens after: whether the power controller's RTL actually asserts the chiplet's reset and clamp pins, whether it does so inside whatever timing window the reset specification requires, or, just as important, whether a warm reset write leaves the analog domain's reset line alone the way [Hierarchical Reset Dispatch: Cold, Warm, Analog, Digital](../hierarchical-reset-dispatch) assumed it would. That gap, between "the register write succeeded" and "the physical effect the write was supposed to cause actually happened correctly," is exactly the sequences-versus-assertions boundary [Sequences vs. Assertions for Register Behavior](/csr/sequences-vs-assertions) draws, and register-triggered reset is one of the clearest real instances of it.

## Why a directed check after the write isn't enough

The obvious first move is a sequence that writes the register, waits some number of cycles, and checks the pin:

```systemverilog
task check_reset_after_write_seq::body();
  uvm_status_e status;
  pwr_regmodel.chiplet_reset_ctrl.write(status, CHIPLET_COLD);
  repeat (200) @(posedge vif.clk);
  if (vif.chiplet_reset_n !== 1'b0)
    `uvm_error("RST_TIMING", "reset_n did not assert within 200 cycles")
endtask
```

It doesn't even check what its message claims. It samples the pin once, at cycle 200, so a reset that asserts and releases inside the window fails it, even though the design did exactly what the spec asked. Even written correctly, it proves the timing holds for this one write, issued by this one sequence, at this one point in the regression. It says nothing about a reset triggered by a firmware-driven sequence, or an error-injection test that writes the same register with a fault extension attached, or any other path through the testbench that happens to write `chiplet_reset_ctrl` without going through this specific directed check. Every one of those paths is a legitimate way for the write to happen, and a directed sequence check only covers the path that constructed it.

## The assertion, bound to the register write itself

The fix is the same one [Sequences vs. Assertions for Register Behavior](/csr/sequences-vs-assertions) reaches for the W1C timing race: a property that fires on the actual bus-level event, not on a specific sequence's say-so, checked continuously for the life of the simulation.

```systemverilog
// fires on any write that lands on the reset control register,
// regardless of which sequence or test issued it
property cold_reset_asserts_within_window;
  @(posedge clk) disable iff (!pwr_ctrl_rst_n)
  (pwr_ctrl_reg_write && pwr_ctrl_reg_wdata == CHIPLET_COLD)
    |-> ##[1:200] (chiplet_boundary.reset_n == 1'b0);
endproperty
assert property (cold_reset_asserts_within_window);
```

`pwr_ctrl_reg_write` is the power controller's own decoded write strobe for this register, high on the cycle a bus write to its address is accepted, and `pwr_ctrl_reg_wdata` is the data that write carries. Neither comes from the UVM sequence layer. The property doesn't know or care whether the write came from `csr_reset_driver`, a firmware sequence, or a directed error test. It fires on the write the DUT actually accepted, which is what causes the DUT to do anything, and checks the pin within the specified window every single time that happens for the rest of the simulation. The `disable iff` drops any attempt that's in flight when the power controller is itself reset, since its decode logic and outputs are cleared then and the window no longer means anything.

The chiplet's clamp pins get the same treatment. A clamp property has the same shape, with the clamp signal and the clamp window from the spec in place of `reset_n` and 200, so the rest of this article sticks to reset.

## The negative case: proving warm reset leaves analog alone

[Hierarchical Reset Dispatch: Cold, Warm, Analog, Digital](../hierarchical-reset-dispatch)'s entire justification for distinguishing `SUB_ENV1_DIGITAL_RESET` from `SUB_ENV1_FULL_RESET` was that a warm reset shouldn't touch analog content. That's a claim about the testbench's *intent*. Nothing checks that the RTL actually honors it unless something is watching for the absence of a signal, which is easy to forget, because most verification effort goes toward proving things happen, not proving things don't:

```systemverilog
// warm reset must NOT move the analog reset line on any cycle of the
// window the reset takes to play out
property warm_reset_leaves_analog_alone;
  @(posedge clk) disable iff (!pwr_ctrl_rst_n)
  (pwr_ctrl_reg_write && pwr_ctrl_reg_wdata == CHIPLET_WARM)
    |=> $stable(chiplet_boundary.analog_reset_n) [*200];
endproperty
assert property (warm_reset_leaves_analog_alone);
```

The repetition is what makes this a check on every cycle. `##[1:200] $stable(...)` would read almost the same, but it passes as soon as any one cycle in the window is stable, which is precisely the case it needs to reject. `$stable()` held for all 200 cycles, the same window the cold-reset property uses, catches the failure mode that's easy to miss entirely in a directed test: a warm reset that incorrectly glitches the analog reset line for one cycle before settling back. A directed sequence checking the pin's value 200 cycles later, the way the naive check earlier in this article does, would see the correct final value and pass, having completely missed the glitch in between. The assertion is watching every cycle in the window, not just the last one.

Every cycle, but only at clock edges. A glitch narrower than one clock period that falls between two edges is invisible to any clocked property, and on an asynchronous reset line that is the more dangerous kind. That is one reason reset outputs like this are driven straight from a flop, and why reset-domain-crossing checks belong in sign-off alongside these properties rather than being replaced by them.

![Two different writes to the same register. A cold write must pull reset_n low somewhere in its window. A warm write must leave analog_reset_n unchanged on every cycle of its window: a one-cycle glitch fails the repeated $stable, while the ##[1:200] form passes on the first stable cycle and never sees it](/images/reuse/06-reset-assertion-window.svg)

## Where this connects back to the rest of the reset series

These properties are what make [the driver-override article](../reset-driver-override)'s `csr_reset_driver` trustworthy as something other than an assumption. The driver issues the write and trusts that the power controller does the right thing; the assertions are the thing actually checking that trust is warranted, running continuously rather than once per directed test. And they're the concrete version of the general principle from [Sequences vs. Assertions for Register Behavior](/csr/sequences-vs-assertions): a sequence-based check proves one sample of a timing relationship, constructed by hand, for one specific call site. A property proves it holds for every write that ever lands on that register, for the entire simulation, including the ones nobody thought to write a directed test for.

---

*Next: [Reset Best Practices, Block to Chiplet to SoC](../reset-best-practices)*
