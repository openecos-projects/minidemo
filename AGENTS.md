# Repository conventions

- Resolve project paths from the repository root or the current script location.
- Keep machine-specific tool and PDK paths in environment variables or ignored `.local/` files.
- Preserve vendor RTL and its provenance; implement modified IP in separate sources.
- Put generated files, regressions and proof artifacts in `build/` or `out/`, never alongside tracked source.
- Maintain one development history. Access earlier complete designs through version tags instead of copied release directories.
- Keep `.baseline_snapshot/` unchanged if it exists locally; it is excluded from builds and Git.
- Validate changes with the relevant tests. Bind acceptance claims to the exact source and tool inputs; do not present historical reports as verification of modified scripts.
- Keep README navigation, commands, filelists and verification scope consistent with the current tree.
