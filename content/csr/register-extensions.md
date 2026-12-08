---
title: "Register Transaction Extensions"
weight: 10
date: 2026-12-01
publishDate: 2026-12-01
draft: false
description: "The least-used corner of RAL: passing bus- or test-specific context through a register access to the adapter, without dropping to raw bus-level sequences."
prev: /csr/sequences-vs-assertions
next: /csr/regmap-reuse
---

Search for help with this feature and you'll find one thing: a forum thread from an engineer who populated a field, passed it into a register read, and got a zeroed default back out the other side with no error anywhere in between. That's most of what turns up on register transaction extensions. Everything else about RAL, the model, the sequences, the predictor, has been written up a dozen times. This corner hasn't, and it's genuinely useful once the failure mode is understood.

## What an extension actually is

Every `uvm_reg` access method, `write()`, `read()`, `mirror()`, `update()`, takes an optional `extension` argument: a handle to an arbitrary `uvm_object` that rides along with the transaction all the way down to the adapter. "The transaction" here is a `uvm_reg_item`, the object RAL builds internally for every register access to carry the register handle, the value, the access kind, and now the extension, through the layers between the sequence that issued the call and the adapter that turns it into a bus-level item.

```systemverilog
class prot_ext extends uvm_object;
  `uvm_object_utils(prot_ext)
  bit privileged;   // AxPROT[0]
  bit non_secure;   // AxPROT[1]
endclass

prot_ext ext = prot_ext::type_id::create("ext");
ext.privileged = 1;
ext.non_secure = 0;

csr.secure_cfg.write(status, 32'hDEAD_BEEF, .extension(ext));
```

That's the whole call-site API. The interesting part, and the part the forum thread trips over, is what happens on the other end.

## The two real gotchas

**`get_item()` is only valid inside `reg2bus()`.** The adapter retrieves the extension through `uvm_reg_adapter::get_item()`, which returns the `uvm_reg_item` currently being converted. The register map sets it just before calling `reg2bus()` and clears it straight after, so it's null everywhere else, including in `bus2reg()`, which runs later, on the response. This is documented behavior, not a bug, but it catches people who read the extension in `bus2reg()`, from a different callback, or from a coverage collector. By the time that code runs, `get_item()` no longer points at anything.

```systemverilog
function uvm_sequence_item axi_reg_adapter::reg2bus(const ref uvm_reg_bus_op rw);
  axi_item     item = axi_item::type_id::create("item");
  uvm_reg_item ri   = get_item();   // valid here, and only here
  prot_ext     ext;

  item.write = (rw.kind == UVM_WRITE);
  item.addr  = rw.addr;
  item.data  = rw.data;

  if (ri != null && ri.extension != null && $cast(ext, ri.extension)) begin
    item.prot = {1'b0, ext.non_secure, ext.privileged};
  end
  return item;
endfunction
```

**The extension handle has to be fresh per transaction.** `uvm_object` handles are references, and the adapter reads the extension's fields when `reg2bus()` runs, not when `write()` was called. In straight-line code the two are the same moment, because `write()` blocks until its access completes. They come apart as soon as accesses are issued concurrently: writes started with `fork ... join_none`, or parallel sequences that share one extension object. The forked write doesn't start until its parent blocks, so if the parent changes the shared object and issues the next write first, both conversions read the later values.

The walk below steps through it with a secure write followed by a non-secure one. Every step happens at the same simulation time; what matters is the order the simulator runs the threads in.

{{< flow "csr-stale-handle" >}}

The same holds for an object a sequence resets to its defaults after each call, which turns every field into a default by the time the adapter looks. Allocate a new extension object per access. Don't keep one instance around and mutate it call to call.

## Where it earns its keep: error injection

`uvm_reg_bus_op` has fields for kind, address, data, byte enables, and status. It has no field for "corrupt the parity on this specific transaction" or "issue this as a malformed burst," because those aren't concepts RAL's generic model has any reason to know about. They're protocol-specific, and only the adapter and the driver underneath it understand them.

Without extensions, a directed error-injection test for a specific protocol violation means dropping out of RAL entirely and hand-building a raw bus-level sequence item, losing the register model's name-based addressing and its mirrored-value tracking, everything [UVM RAL Fundamentals](../ral-fundamentals) covers. With an extension, the same register-level call used by every functional test carries the fault directly to the layer that knows how to inject it:

```systemverilog
class fault_ext extends uvm_object;
  `uvm_object_utils(fault_ext)
  bit inject_parity_error;
  bit force_illegal_burst_len;
endclass

task inject_parity_error_seq::body();
  fault_ext ext = fault_ext::type_id::create("ext");
  ext.inject_parity_error = 1;
  csr.ctrl_reg.write(status, 32'h1, .extension(ext));
endtask
```

The adapter's `reg2bus()` checks for the extension and sets the corresponding field on the bus-level item; the driver reads that field and does the actual corruption. The register-level test stays readable, "write ctrl_reg with a parity fault," instead of becoming a hand-rolled bus transaction that happens to target the same address.

The register model still believes the write landed unless something tells it otherwise. If the DUT answers the corrupted transfer with an error response and the adapter's `bus2reg()` turns that into `UVM_NOT_OK`, UVM skips the prediction on its own and the mirror keeps its old value. If the DUT drops the write silently with an OKAY response, the predictor sees an ordinary write of `'h1`, and the test has to put the mirror back with `predict()` before anything compares against it.

## Where it earns its keep: tagging in a multi-master environment

[SoC-Level Register Stress Patterns](../soc-stress-patterns) covers testing a shared CSR bridge under contention from two masters, with a scoreboard that has to attribute an observed value to whichever master's write actually landed. An extension is a clean way to carry that attribution through the register call itself, rather than reconstructing it after the fact from timing or address heuristics:

```systemverilog
class master_tag_ext extends uvm_object;
  `uvm_object_utils(master_tag_ext)
  string master_id;
endclass

// master A's virtual sequence
master_tag_ext tag = master_tag_ext::type_id::create("tag");
tag.master_id = "master_a";
csr.shared_reg.write(status, data, .extension(tag));
```

A string can't travel down the wires, so the adapter maps `master_id` onto a field the bus does carry, such as an AXI ID range or user bits reserved for each master, and the monitor decodes that field back into a name. The scoreboard then has a direct, explicit attribution instead of an inferred one. Carrying protocol-level detail that the generic model has no field for is what the extension mechanism is for, and a master tag is one more case of it.

## Extensions vs. callbacks

[Register Callbacks in Depth](../register-callbacks) covers `uvm_reg_cbs`, hooks that fire on every access to a given register or field, regardless of which sequence is calling. Extensions and callbacks solve different problems and it's worth being precise about which is which. A callback describes behavior that belongs to the register itself: "writing `int_clear` always clears the matching bits in `int_status`," true every time, for every caller. An extension carries information supplied by one specific caller for one specific transaction: "this particular write should carry a parity fault" is true for this call and no other.

![Extensions are per-call and caller-owned; callbacks are permanent and register-owned](/images/csr/10b-extensions-vs-callbacks.svg)

Reaching for a callback to inject a fault means every access to that register, including the ones that should be clean, has to check some global flag to decide whether to misbehave this time. Reaching for an extension to model a permanent cross-register side effect means threading the same object through every sequence that ever touches the register, for behavior that has nothing to do with any specific call. Match the mechanism to the actual owner of the behavior: the register, or the caller.

## What not to use it for

Don't treat the extension as a general side channel for coverage or logging code living outside the adapter. Since `get_item()` is null anywhere but inside `reg2bus()`, anything that wants to observe the extension has to either live inside the adapter itself or receive the fully-formed bus-level item after conversion, with whatever data the adapter chose to copy onto it. If a coverage model needs the protection bits or the master tag, the adapter has to be the one to carry it forward onto the bus-level transaction. Extensions don't propagate themselves anywhere the adapter didn't explicitly forward them.

---

*Next: [Reg Map Reuse — One Model, Every Integration Level](../regmap-reuse)*
