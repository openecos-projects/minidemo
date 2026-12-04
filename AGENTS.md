# Repository conventions

- Resolve project paths from the repository root or the current script location.
- Keep machine-specific tool and PDK paths in environment variables or ignored `.local/` files.
- Preserve vendor RTL and its provenance; implement modified IP in separate sources.
- Put generated files, regressions and proof artifacts in `build/` or `out/`, never alongside tracked source.
- Maintain one development history. Access earlier complete designs through version tags instead of copied release directories.
- Keep `.baseline_snapshot/` unchanged if it exists locally; it is excluded from builds and Git.
- Validate changes with the relevant tests. Bind acceptance claims to the exact source and tool inputs; do not present historical reports as verification of modified scripts.
- Keep README navigation, commands, filelists and verification scope consistent with the current tree.
- For each new IP, first audit and retain the original implementation, define its contract, build independent verification, and iterate standalone synthesis/STA. Integrate into the SoC only after standalone acceptance passes; then rerun system simulation, synthesis and STA.
- Keep each accepted IP on a new local branch based on the previous accepted branch. Do not push unless explicitly requested.
- Prioritize correctness, then reachable frequency and application performance, then area. Record any deliberate changes to legacy behavior and any open timing/model limitations.
- Fix an existing IP or its constraints on that IP's branch, then propagate the fix to every later dependent branch before continuing development. Do not create a permanent fix branch unless requested.
