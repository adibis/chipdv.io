---
title: "Reset Best Practices: Block to Chiplet to SoC"
weight: 8
date: 2026-12-11
publishDate: 2026-12-11
draft: false
description: "A leaf block that will never be integrated still needs to structure its reset this way, because that decision gets made before anyone knows if it's true."
prev: /reuse/boundary-assertions-reset
---

Every pattern in this series, the coordinator, the level-scoped reset-kind translation, the swappable driver, the boundary assertions, has a common precondition: something at the leaf level had to be built expecting reuse before reuse was ever a confirmed requirement. A block-level environment usually gets written by one engineer, verifying one block, with no chiplet or SoC integration on the roadmap yet. That's exactly the environment most likely to get a bare `reset()` task that forces a vif signal directly, because writing it that way is faster today and nobody in the room can prove yet that it'll be wrong later. It's also exactly the environment that, six months on, becomes the thing three other teams are trying to instantiate inside a chiplet, discovering the reset story has to be rebuilt from scratch to make that possible.

This article is the reference version of the previous seven: what to get right at each level, in the order the decisions actually need to be made.

![Three layers of reset responsibility: block owns typed kind and a swappable driver from day one, chiplet owns translation and its own coordinator, SoC/package owns which driver and never sees inside the chiplet](/images/reuse/07-reset-layers.svg)

## At the leaf block: pay the structure cost before you need it

A leaf block environment, tested in isolation with no downstream integration planned, should still follow three rules, because retrofitting them after the fact costs more than following them from the start would have.

**`reset()` always takes a typed, level-scoped kind, never nothing.** Even a block with exactly one reset behavior today should expose `reset(leaf_reset_kind_e kind)` with a single enum value in it, not a bare `reset()`. [Hierarchical Reset Dispatch: Cold, Warm, Analog, Digital](../hierarchical-reset-dispatch) covers why the enum has to be scoped to what this specific level actually means by reset; adding a second value later is a small change to an enum. Changing every caller from `reset()` to `reset(kind)` after the environment is already in use elsewhere is not.

**All internal reset reactions go through one coordinator, registered once, even for a single domain.** [Mid-Sim Reset: Why UVM's Phase Model Doesn't Help](../mid-sim-reset-plumbing)'s ordering argument, observers stop sampling before anything that consumes their observations clears its state, applies even when there's only one thing resetting. A block environment with a scoreboard, a protocol checker, and a regmodel should register all three with a coordinator on day one:

```systemverilog
class leaf_block_env extends uvm_env;
  `uvm_component_utils(leaf_block_env)
  reset_coordinator         coordinator;
  leaf_reset_driver         driver;
  leaf_protocol_checker     protocol_checker;   // an observer
  leaf_scoreboard           scoreboard;
  leaf_regmodel_resetter    regmodel_resetter;

  function new(string name, uvm_component parent);
    super.new(name, parent);
  endfunction

  function void build_phase(uvm_phase phase);
    coordinator = reset_coordinator::type_id::create("coordinator", this);
    // names the default; a type override from the integrator replaces it,
    // and the cast is to the base so a sibling driver class fits
    if (!$cast(driver, uvm_factory::get().create_object_by_type(
          vif_leaf_reset_driver::get_type(), get_full_name(), "driver")))
      `uvm_fatal("RSTDRV", "reset driver override is not a leaf_reset_driver")
    // ... protocol_checker, scoreboard, regmodel_resetter created here
  endfunction

  function void connect_phase(uvm_phase phase);
    coordinator.register(protocol_checker);
    coordinator.register(scoreboard);
    coordinator.register(regmodel_resetter);
  endfunction

  // Quiesce before the pins move and re-arm after the DUT has recovered:
  // drive_reset() waits a clock edge before asserting, so the pre_reset()
  // pass runs first, and the settle window covers the pulse and recovery.
  task reset(leaf_reset_kind_e kind);
    fork
      coordinator.announce_reset(kind.name(), driver.settle_cycles(kind));
      driver.drive_reset(kind);
    join
  endtask
endclass
```

The two-argument `announce_reset()` is the settle-window version from [Wiring a Register-Triggered Domain Reset End to End](../register-triggered-reset-worked-example). `settle_cycles()` is the one method the leaf driver adds to the chiplet driver's shape: the clock edges from the start of `reset()` until the block is usable again, the head start, the pulse, and the recovery after deassertion such as a reset synchronizer's depth, so the settle window and the pulse can't drift apart. A driver that resets through a register write counts a worst-case bound on the bus write in that number too, since the write's latency isn't fixed. The head start is part of the `leaf_reset_driver` contract: every implementation waits one clock edge before it moves a pin, which the vif driver in [the driver-override article](../reset-driver-override) doesn't do and a leaf version has to. One clock edge of head start assumes every `pre_reset()` takes no time; a registrant that has to wait, such as one draining in-flight sequences, needs the driver to wait for the coordinator's first pass instead.

This looks like overkill for three components with one reset kind. It's the same amount of code whether it's written now or six months from now, and written now it never has to be discovered as missing by whoever tries to reuse this environment later.

**The physical reset mechanism is a swappable object from the start, never inline code.** [The driver-override article](../reset-driver-override)'s `reset_driver` abstraction has to exist before there's a second implementation of it to swap in. Each level's driver takes that level's own kind enum, so the leaf gets its own `leaf_reset_driver` base class, the same shape as the chiplet's `reset_driver` but typed to `leaf_reset_kind_e`. A leaf environment that drives its vif directly inside `reset()`, rather than through `driver.drive_reset()`, has no seam for a chiplet or SoC-level integrator to override later without editing the leaf environment's own code, which defeats the entire point of the leaf environment being reusable in the first place.

Default to the seam. The one exception is the case [Reset Dispatch End to End](../reset-dispatch-end-to-end) describes: a line that no integration level will ever drive through anything but the interface, such as a per-core reset toggled from inside the leaf, where a timing task on the vif is all that's needed. If there's any doubt about whether a level above could ever want to reach that line through a power controller instead, there's no doubt: build the seam.

## At the chiplet: own the translation, own your own state, expose the driver seam

A chiplet-level environment aggregating several leaf blocks adds exactly two responsibilities beyond what each leaf already does correctly: translating its own reset vocabulary into each child's, covered fully in [Hierarchical Reset Dispatch: Cold, Warm, Analog, Digital](../hierarchical-reset-dispatch), and managing its own internal state, checkers, sequencers, regmodels, scoreboard, through the same coordinator pattern, applied to the chiplet's own components rather than any one leaf's.

The chiplet environment should never itself contain a decision about which driver implementation is active. It constructs `driver` through the factory the way the leaf does, naming only `vif_reset_driver` as the default and casting the result to `reset_driver`, and lets whoever configures the environment decide what that call actually returns. A chiplet-level standalone test needs no override at all; the default `vif_reset_driver` behaves exactly like the leaf-level default, because it's the same mechanism, not a chiplet-specific reimplementation of it.

The same goes for its other reset reactions. [The driver-override article](../reset-driver-override)'s `chiplet_env::reset()` resets its regmodel and pauses its scoreboard inline, to keep that example about the driver; in a real chiplet environment both belong to registrants of the coordinator, like everything else that reacts to reset.

## At the SoC or package level: know nothing about what's inside

An SoC or package-level environment instantiating one or more chiplets should need only three things from each: the chiplet's own reset-kind enum, the override that swaps `vif_reset_driver` for [`csr_reset_driver`](../reset-driver-override), and the power controller's register model handle that `csr_reset_driver` writes through, delivered through `uvm_config_db` like any other handle. It also has to settle which layer announces a reset to the chiplet's coordinator. At SoC level the register callback from [Wiring a Register-Triggered Domain Reset End to End](../register-triggered-reset-worked-example) already announces on the write, while the chiplet environment's own `reset()`, as the dispatch articles wrote it, announces unconditionally, which is right at block and chiplet level. The two use different domain names, `CHIPLET_COLD` from the dispatch and `chiplet_full` from `csr_reset_driver`'s extension, so at SoC level a registrant watching both fires twice and one watching only the dispatch names may fire once on the wrong cue. Pick one announcer and one set of names: a bit in the chiplet's config object, `announce_on_reset`, set by default and cleared by the SoC environment, which `reset()` checks before announcing, with `csr_reset_driver` tagging its write with `kind.name()` so the callback's names are the ones the chiplet's registrants already watch.

Where the SoC level does add real responsibility: sequencing across multiple chiplets, if a package-level power-on sequence requires chiplet A to come out of reset before chiplet B's clamp can safely release, and verifying the boundary between the CSR write and the physical effect, [the boundary-assertions article](../boundary-assertions-reset)'s assertions, at every level the chain passes through, not just the outermost one.

## The checklist

- `reset()` takes a typed, level-scoped kind enum. Never a bare signal, never an untyped default.
- Every internal reaction to reset, scoreboard, regmodel, checkers, sequencers, is registered with one coordinator, even when there's only one domain today.
- The mechanism that physically asserts reset is a separate, factory-overridable object, typed to its level's kind enum. `reset()` itself never touches a vif or a register directly, unless the line is one no level above will ever reach any other way.
- Reset reactions are announced before the pins move and re-armed after they settle, never announced after the reset has already passed through the checkers.
- `regmodel.reset()` loads each field's reset value into the model's mirrored and desired values. It never drives hardware, and it never re-issues a reset the DUT is already doing on its own.
- Reset-kind translation between levels lives entirely in the parent that's doing the integrating. It never leaks down into a child that doesn't need to know it.
- Every register-triggered reset path has a boundary assertion checking, on every clock edge, both the timing and, where applicable, the absence of an effect that shouldn't happen, not just a directed sequence checking one instance by hand, with reset-domain-crossing sign-off covering what a clocked check can't see on an asynchronous line.

None of this is expensive to do at the point a block is first written. All of it is expensive to retrofit once three other teams already depend on the environment behaving the way it currently does. The block that "will obviously never be reused" is, reliably, the one that gets reused.
