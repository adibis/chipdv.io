---
title: "SoC Reuse Patterns"
weight: 4
description: "The testbench architecture problems that show up specifically when a block-level environment has to survive being integrated into a subsystem and then a full SoC."
icon: puzzle
image: /images/reuse/04-reset-dispatch.svg
imageAlt: "Hierarchical reset dispatch from a chiplet env down to sub-envs with different reset vocabularies"
cascade:
  type: docs
---

Block-level verification environments get most of their design decisions validated fast, because a block-level test either works or it doesn't and the feedback loop is short. The decisions that were actually wrong don't show up until that same environment gets reused at subsystem or SoC integration, run for hours instead of minutes, and put through scenarios the block-level author never had to think about: a reset landing mid-transaction, a config field that silently reverts because it was read before it was set, a virtual sequence that assumed it owned the only master in the system.

This series is about that category of problem specifically: not register verification, not memory allocation, but the testbench architecture that either survives reuse or doesn't.

## Reset across a mid-regression event

{{< cards cols="3" >}}
  {{< card link="/reuse/mid-sim-reset-plumbing/" title="Mid-Sim Reset: Why UVM's Phase Model Doesn't Help" subtitle="Phases run once. A reset landing mid-regression isn't a phase boundary, and the framework has no built-in answer for what should happen next." >}}
  {{< card link="/reuse/register-triggered-reset-worked-example/" title="Wiring a Register-Triggered Domain Reset End to End" subtitle="A full worked example: a soft-reset register write, a callback, a coordinator, and every component that needs to react before the domain comes back up." >}}
{{< /cards >}}

## SoC-scale config and reset dispatch

{{< cards cols="3" >}}
  {{< card link="/reuse/config-object-plumbing/" title="Config Object Plumbing at SoC Scale" subtitle="uvm_config_db works fine at block level and gets quietly fragile the moment a block is reused more than once in the same SoC." >}}
  {{< card link="/reuse/hierarchical-reset-dispatch/" title="Hierarchical Reset Dispatch: Cold, Warm, Analog, Digital" subtitle="chiplet_env.reset(reset_kind) fans out to sub-environments that don't share the chiplet's vocabulary, and must get analog/digital right on the way down." >}}
  {{< card link="/reuse/reset-dispatch-end-to-end/" title="Reset Dispatch End to End: Virtual Sequence to Per-Core Reset" subtitle="The same reset dispatch three levels deep: from the virtual sequence that triggers it down to a per-core loop that has to make real decisions." >}}
  {{< card link="/reuse/reset-driver-override/" title="Reset Driver Override: vif at Block Level, CSR at SoC Level" subtitle="A block-level chiplet environment drives reset and clamp over the vif. Reused in an SoC, those calls need to go through the real power controller's registers." >}}
  {{< card link="/reuse/boundary-assertions-reset/" title="Boundary Assertions for Register-Triggered Reset" subtitle="A register write completing says nothing about the pins it was meant to move. Properties bound to the DUT's own write strobe check every write." >}}
{{< /cards >}}

## The reference version

{{< cards cols="3" >}}
  {{< card link="/reuse/reset-best-practices/" title="Reset Best Practices: Block to Chiplet to SoC" subtitle="What to get right at each level, in the order the decisions need to be made, before anyone knows the block will be reused." >}}
{{< /cards >}}
