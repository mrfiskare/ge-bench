# ge-vita-companion integration plan for ge-bench

Instructions for the agent working on ge-bench. Start when your current task is finished and the working tree is
clean. Delete this file in the last commit of the integration.

## Context

[ge-vita-companion](https://github.com/mrfiskare/ge-vita-companion) gives agents access to a physical PS Vita through
`tools/vitactl.py`: verified file transfer, launching allowed test apps and collecting their logs. ge-bench is
complete in software, and `docs/protocol.md` leaves device transport to "the lab's existing transport".
ge-vita-companion can be that transport. ge-bench stays a tool that reads files; it gains no device-control code
and no dependency.

Read ge-vita-companion's `docs/integration.md` and `docs/validation.md` first.

## Steps

1. **Document the transport in `docs/protocol.md`.** In "Deferred hardware evidence gate", name ge-vita-companion
   as the optional transport and show:

   ```sh
   export GE_VITA_COMPANION="${GE_VITA_COMPANION:-../ge-vita-companion}"
   python "$GE_VITA_COMPANION/tools/vitactl.py" status      # exit 4: report as not run
   python "$GE_VITA_COMPANION/tools/vitactl.py" download ux0:data/nativeres/bench.tsv local/bench.tsv
   ```

   Keep the existing import, validate, summary and report commands. Add that nothing may be polled or transferred
   during the 30-second warmup and the 30-second sample, and that VitaCompanion was loaded during the run. Record
   that in the notes of a run; do not change the schema for it.

2. **Update `README.md`.** Add this row at the end of the ecosystem table, and one sentence under "Practical
   measurement paths" that links to the protocol section:

   ```text
   | [ge-vita-companion](https://github.com/mrfiskare/ge-vita-companion) | Optional access to a physical Vita for hardware checks | In development |
   ```

3. **Update `initial-one-shot.md`** the same way as the other repositories. Copy the three additions from
   `../ge-capture/initial-one-shot.md`: the workspace line, the `GE_VITA_COMPANION` optional input, and the rule
   under "Testing".

4. **First device data, if a Vita is available.** Use the ge-gxm conformance log, because it needs no plugin.
   Follow `ge-vita-companion-integration-plan.md` in ge-gxm, or use the log it already produced, and import it
   with the existing ge-gxm CASE/SUITE adapter described in `docs/adapters.md`. Those values are render, readback
   and synchronization times. Label them that way, never as game or GPU performance.

5. **Live NativeRes recording: ask the owner first.** The `bench-measure` build is a taiHEN plugin that runs
   inside Adrenaline. `vitactl` does not install plugins, edit the taiHEN config or launch Adrenaline. The owner
   has to install the plugin, set the clocks and start the scene. Afterwards you can download `bench.tsv` and run
   the analysis. Until that happens, leave the hardware boxes in `docs/protocol.md` unchecked.

6. **Update the records.** Change `docs/verification.md`, `docs/acceptance.md` and the README status only for
   checks that ran on a physical Vita.

## Limits

- `cargo test`, `tools/verify-software.py` and CI must not need ge-vita-companion or a Vita.
- No reboots, plugin installs or wider `vitactl` limits without the owner's approval.
- Keep device files in the ignored `local/` or `target/`. Do not commit them, the Vita's address or any personal
  path.
- A missing metric is unavailable, not zero. Report physical-Vita results separately from host results.

## Done when

- The protocol, README and prompt describe the optional transport and its "not run" behaviour.
- A real device log was imported and reported, or the step is listed as not run with the reason.
- `cargo fmt --all -- --check`, `cargo test --workspace --locked` and
  `cargo clippy --workspace --all-targets --locked -- -D warnings` pass.
