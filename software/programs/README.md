# software/programs/

Hand-written RV32I test programs (C and/or assembly) — the kind of thing
`docs/prd.md` §4's user flows describe running on real hardware, as
distinct from `software/model/pyref.py` (the reference interpreter) and
the compiler's own generated output (`compiler/`).

Two programs land here as their tickets reach them:

- The UART hello-world / echo test used for CPU bring-up (`docs/prd.md`
  §4.1; [NAN-60](https://sharibmasum.atlassian.net/browse/NAN-60)).
- The NPU driver: pokes the NPU's control registers directly, matched
  bit-for-bit against a NumPy reference (`docs/prd.md` §4.2, FR-11;
  [NAN-68](https://sharibmasum.atlassian.net/browse/NAN-68)).

Not owner-specific — whoever's ticket needs a test program adds it here,
same as `software/model/` isn't owner-exclusive either.
