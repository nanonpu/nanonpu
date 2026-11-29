# npu/

NPU RTL and the register-interface sources — a separate top-level folder
from `rtl/` (the CPU core) because they have separate owners: this is
Shorya's area (`docs/prd.md` §12).

- `rtl/` — the MAC/systolic array, implementing the register contract once
  it's locked in `docs/interface_spec.md` §8 (drafted in `docs/prd.md` §7.3;
  locking it is [NAN-64](https://sharibmasum.atlassian.net/browse/NAN-64)).

Testbenches for this folder live under the repo's top-level `tb/npu/`,
matching the convention every CPU module already uses (`tb/<module>/`).

**Status:** scaffolding only. NAN-64 (the register contract) hasn't locked
yet, so there's no RTL here. See `docs/jira.md` for the NPU epic's full
ticket list and `docs/prd.md` §7.2 for why this can still start before the
CPU phase closes.
