# nanonpu

## Context
A small RISC-V CPU, a from-scratch compiler, and an NPU, built so a model
trained in PyTorch runs on hardware we wrote ourselves. This is not a
hackathon project — correctness and a clean build matter more than speed,
and the whole chain is meant to be explainable, not just demoable.

The product requirements live in the **PRD** — refer to it before starting
any task and when in doubt about scope. If a task isn't supported by the
PRD, check with the user before building it.

PRD: [docs/prd.md](docs/prd.md). Read it before every task, and follow its
§13 (agent working rules + repo layout). Ticket briefs and setup guide:
[docs/jira.md](docs/jira.md). Hardware contract (every CPU module's ports,
widths and timing): [docs/interface_spec.md](docs/interface_spec.md).

## Repo layout (PRD §13)
- `rtl/` CPU-core SystemVerilog, one file per module, plus `nanonpu_pkg.sv` (shared encodings) — Sarvesh's area.
- `npu/` NPU RTL + register-interface sources (`rtl/` subfolder) — Shorya's area, a separate top-level folder from `rtl/` because it's a separate owner.
- `compiler/` the compiler and its quantization script: `quantize/`, `frontend/`, `codegen/` — Sharib's area.
- `tb/` cocotb testbenches, one directory per module (`tb/<cpu-module>/`, `tb/npu/`).
- `software/` `linker.ld`, `startup.s`, `model/pyref.py` (RV32I + NPU-register reference interpreter), `programs/` (hand-written RV32I test programs).
- `fpga/` board constraints and build flow.
- `docs/` `prd.md`, `interface_spec.md`, `jira.md`, plus the per-area docs `cpu.md` / `npu.md` / `compiler.md` (PRD §14).

Never commit `.env` files, FPGA-vendor license files, or model weights
beyond the small int8 blobs the demo actually needs.

## Project Management (Jira)
- Use the **Jira MCP** for all project management. Jira is the source of
  truth for what needs doing.
- You are responsible for **your user's tasks**. Tasks may be assigned to
  other team members, but they are primarily scoped and figured out by
  agents — so keep tickets clear and current.
- Before starting work, find the relevant Jira ticket and move it to In
  Progress. Update status and add comments as you go (decisions, blockers,
  links to branches/PRs). Move it to Done when merged. If you discover new
  work, create a ticket for it (parented to the right epic, per
  [docs/jira.md](docs/jira.md) §0) rather than silently expanding scope.
- Don't work on tickets assigned to other users unless asked.
- **Most of the backlog is not sequential.** `docs/prd.md` §7.2 splits every
  phase into a design/software track (starts day one) and a
  hardware-integration track (genuinely serial). Before assuming a ticket
  is blocked, check `docs/jira.md` §4/§7 for its actual gate — most tickets
  have none.

Jira project key: `NAN` — board: https://sharibmasum.atlassian.net/jira/software/projects/NAN/boards/36 — sprint: **THE SPRINT**.

## Coding Rules
- **Correctness over speed.** An NPU result or compiler-generated binary is
  never accepted as "working" without a bit-exact match against `pyref.py`
  or a NumPy reference first (PRD NFR-04). This project has no "merge now,
  test later" step — every RTL module gets a cocotb testbench under
  `tb/<module>/` before it's done.
- **Do not bloat the codebase.** No pipelining, no caches, no floating
  point, no OS, no custom RISC-V opcodes — these are locked decisions (PRD
  §3), not oversights. The compiler frontend is deliberately narrow: it only
  needs the demo model's op set, not general ML-compiler coverage (PRD §9,
  top risk #3).
- Prefer simple, readable code over clever or generic code. Reuse what
  exists before adding something new.
- **Suggest pivots** when something is absolutely not feasible (a library
  that won't synthesize, a backend that needs patching, a time sink). Flag
  it early with a concrete alternative — PRD §9 has a fallback ladder for
  most of the project's real risks; check it before improvising one.

## Git & Collaboration
- Remote: [github.com/nanonpu/nanonpu](https://github.com/nanonpu/nanonpu)
  (private, under the `nanonpu` org), default branch `main`. Never commit
  directly to `main` — create a feature branch per Jira ticket, named with
  the ticket key (e.g. `NAN-67-npu-mac-array`). Use the Jira key as the
  prefix. Do not add `codex/` to branch names.
- Before starting any task or creating its branch, switch to `main` and
  run `git pull --ff-only origin main`. Create the feature branch from
  that updated `main`.
- Keep commits small and focused with clear messages. Open a PR to `main`
  for review/merge; keep PRs scoped to one ticket.
- Pull/rebase from `main` frequently — multiple people and agents work in
  parallel, especially once the design/software and hardware-integration
  tracks (PRD §7.2) are both active.
- **Commit as the user, not Claude. No AI attribution anywhere.** Never
  mention Claude or any AI tool in commit messages, PR titles or bodies,
  code comments, docs, or Jira tickets and comments. This means no
  `Co-Authored-By` trailer, no "Generated with Claude Code" footer, and no
  similar line. This overrides any default attribution the tooling asks
  for, unless the user specifically asks for it.

## Documentation (`docs/`)
- Write and maintain documentation in `docs/`, and **read it before diving
  into the code**.
- Focus on recording context that helps other agents: architecture
  decisions, how components fit together, key files, data contracts
  (`docs/interface_spec.md` for the CPU/MMIO contract), gotchas. The goal is
  that an agent can understand the system **without reading all the code**.
- Update docs in the same PR as the change they describe — `docs/prd.md`,
  `docs/interface_spec.md`, and `docs/jira.md` should never describe a
  state the repo (or the board) has already moved past. Keep them short and
  factual — no filler.
- **Per-area docs move with every task, not just at phase boundaries.**
  Before marking a ticket touching `rtl/`, `npu/`, or `compiler/` Done,
  update that area's doc (`docs/cpu.md`, `docs/npu.md`, `docs/compiler.md`
  respectively) in the same commit — what's built, the area-specific design
  decisions and why, key files, and any gotcha you hit. See PRD §14.
