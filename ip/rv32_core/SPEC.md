# RV32 core interface and architecture contract

This is the implemented interface contract; verification scope is recorded separately.
SystemVerilog, rising-edge clock, synchronous active-high reset. Reset PC parameter
defaults to `0x30000000`. Current configuration: RV32IMC_Zicsr_Zifencei, ILP32,
little-endian, 32 architectural registers, M-mode only. M and C are implemented.
The initial pipeline is IF / ID / EX / MEM / WB, single issue and in-order retirement.

## Memory interfaces

Independent instruction and data channels. Each has request valid/ready and
response valid/ready, with at most one accepted unanswered transaction per channel.
Request payload must remain stable while valid && !ready. A response may arrive
no earlier than the cycle after request acceptance. Error completes a transaction.
Reset cancels outstanding transactions on both sides of the SoC interface.

- Instruction: 32-bit byte address (word aligned), 32-bit response data, error.
- Data: 32-bit byte address (word aligned bus address), write, 32-bit lane-aligned
  write data, four write byte strobes and four read byte enables, 32-bit response data, error. CPU computes offsets
  and sign extension. Read enables preserve the selected MMIO register lane;
  a bridge must not issue a wider device read with extra side effects.
  Loads retain their byte mask in the retirement trace.
- Every accepted store receives a completion response; it becomes architectural
  only after a successful response. Error responses must not apply write side effects.
- No MMIO request may originate from a killed instruction. No speculative data
  accesses. Device regions cannot be used for instruction fetch.
- Accepted instruction fetches drain after redirects; stale responses are discarded.
  A request already presented under backpressure cannot be withdrawn on redirect.
  Fetch has three word credits shared by queued responses and the outstanding or
  held request. New request validity uses registered occupancy, independently of
  consumer readiness and redirect. An old-path request can first appear on a
  redirect cycle; it is marked stale and drained without delivery to the decoder.
- SoC arbitration handles simultaneous I/D requests without loss or duplication.

## Architectural behavior

Full RV32IMC decoding, including legal encoding checks. x0 always reads zero.
IALIGN=16. JALR clears bit 0. Instruction requests remain word aligned; an
assembly queue handles halfword targets and cross-word 32-bit instructions.
Faults on the second word report the failing halfword address in mtval.
Misaligned halfword/word data accesses trap before issuing a bus request.
Illegal instructions, instruction/load/store access faults, ECALL and EBREAK trap.
FENCE orders memory accesses; FENCE.I drains/invalidates prefetched instructions
and restarts fetch after all older memory writes have completed.

M-mode CSR and interrupt behavior follows the pinned privileged specification.
The machine CSR inventory and WARL masks are recorded in README.md. MRET restores
state; WFI is implemented as a legal NOP. Interrupts are accepted at precise boundaries without partial stores.
M-extension divide-by-zero and signed overflow use architectural results.
C instructions retire with their original zero-extended 16-bit encoding.

## Trace and verification

Expose ordered retirement events: instruction, PC before/after, source register
numbers/values, destination number/value, memory address/masks/data, trap and CSR
changes. An observational RVFI adapter supplies the base retirement interface,
dynamic memory-fault extension and two bus channels for formal checks. The complete
implemented CSR tuple interface and actual-core CSR retirement induction are available;
M arithmetic and retirement have a separate compositional proof. See rvfi/README.md for the
exact verification scope. Trap events are separately identifiable from normal
instruction completion; interrupts carry boundary PC and cause.
Architectural counters and MMIO input values require explicit reference-model
synchronization. Verification must not silently skip instructions or device effects.

## Implementation structure

Separate decode, ALU, register file, pipeline/control, memory request handling,
CSR/trap and multiply/divide modules. No vendor core edits or generated clocks.
Register file storage is not reset en masse; x0 and architecturally defined state
are initialized, and software/tests cannot assume unspecified initial GPR values.
Pipeline validity and all externally visible control state are reset.

Pipeline stalls and flushes are part of verification from the first version.
Frequency, cycles/program and cell area are measured starting with the first
executable version; changes are accepted only with passing correctness gates.
