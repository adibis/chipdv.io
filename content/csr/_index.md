---
title: "CSR Verification"
weight: 2
description: "A practical series on verifying control and status registers with UVM RAL, beyond what the built-in sequences catch, and the patterns real SoC projects need."
icon: key
image: /images/csr/01-ral-dataflow.svg
imageAlt: "RAL data flow between desired value, mirrored value, and the DUT"
cascade:
  type: docs
---

The UVM register abstraction layer ships with a handful of built-in sequences and a reasonable default model for how registers behave. That gets a project most of the way to a working register test plan, and it quietly leaves out the parts that actually find bugs: access types that don't behave the way `reg_bit_bash` assumes, registers whose value changes without any software write, parallel access through a shared bridge, and the scale problem of keeping a growing list of legitimate exceptions maintainable across a hundred blocks.

This series is about the parts of CSR verification that don't show up in the UVM Cookbook. Each article is self-contained but builds toward a complete, opinionated register verification methodology.

## The register model

{{< cards cols="3" >}}
  {{< card link="/csr/ral-fundamentals/" title="UVM RAL Fundamentals" subtitle="The register model, frontdoor vs backdoor access, mirrored vs desired value, and what adapters and predictors are actually for." >}}
  {{< card link="/csr/register-access-types/" title="Register Access Types Aren't Symmetric" subtitle="RO, RW, W1C, W1S, RC, RS, and the rest: why hardware access and software access are two different questions that can disagree." >}}
  {{< card link="/csr/ral-generation/" title="RAL Generation in Practice" subtitle="Nobody hand-writes register models anymore. Generating from a spec source of truth, and keeping custom hooks alive across regeneration." >}}
{{< /cards >}}

## Where the built-in sequences fall short

{{< cards cols="3" >}}
  {{< card link="/csr/builtin-sequence-limits/" title="What the Built-in Sequences Actually Test" subtitle="reg_hw_reset, reg_bit_bash, reg_access: what they catch, and the access types where they quietly pass over the bug." >}}
  {{< card link="/csr/volatile-registers/" title="Volatile Registers and the Predictor Problem" subtitle="Registers that change value without a software write, and the race that shows up between a hardware update and a predictor's mirrored value." >}}
{{< /cards >}}

## Scaling register verification to the SoC

{{< cards cols="3" >}}
  {{< card link="/csr/soc-stress-patterns/" title="SoC-Level Register Stress Patterns" subtitle="Parallel access through a shared CSR bridge with multiple masters, and back-to-back zero-delay writes followed by readback." >}}
  {{< card link="/csr/waiver-manager/" title="The Waiver Problem and a Scalable Waiver Manager" subtitle="Why blanket register testing fails for interrupt generators and FSM-driven registers, and a singleton waiver manager built on include files." >}}
{{< /cards >}}

## Modeling register behavior

{{< cards cols="3" >}}
  {{< card link="/csr/register-callbacks/" title="Register Callbacks in Depth" subtitle="The four pre/post hooks, why they never fire for firmware's writes, and the post_predict hook that does." >}}
  {{< card link="/csr/sequences-vs-assertions/" title="Sequences vs. Assertions for Register Behavior" subtitle="Which access-type semantics a RAL sequence catches cheaply, and which ones, like a W1C bit racing a hardware set, are a property's job." >}}
  {{< card link="/csr/register-extensions/" title="Register Transaction Extensions" subtitle="Passing per-call context through a register access to the adapter, and the shared-handle trap that makes forked writes carry the wrong values." >}}
{{< /cards >}}

## Reaching registers at every integration level

{{< cards cols="3" >}}
  {{< card link="/csr/regmap-reuse/" title="Reg Map Reuse: One Model, Every Integration Level" subtitle="One register model and one set of sequences from block to SoC: multiple maps, add_submap(), and per-instance reset values." >}}
  {{< card link="/csr/per-register-map-sbus-smbus/" title="The Per-Register Map Trick for SBUS/SMBus Access" subtitle="A sparse map for a narrower side-channel bus, who splits a 32-bit register into bytes, and a per-register frontdoor when the device wants one transfer." >}}
  {{< card link="/csr/indirect-register-access/" title="Indirect Registers: When the Address Space Runs Out of Room" subtitle="A 200-entry table behind an index register and one data window, and the UVM class that gives every entry its own mirror and frontdoor." >}}
{{< /cards >}}

