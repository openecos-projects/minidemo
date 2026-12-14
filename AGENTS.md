# Repository conventions

- Resolve project paths from the repository root or the current script location. Keep machine-specific tool and PDK paths in environment variables or ignored `.local/` files.
- Use English Conventional Commits. Separate upstream imports, independently testable IP implementation, SoC integration and unrelated IO/backend changes. Keep direct tests with the implementation.
- Document current interfaces, configuration, usage, validation scope and planned work. Keep development chronology, history-rewrite records and version-compatibility narratives outside project documentation.
- Preserve third-party sources, licenses and provenance. Implement modified IP in separate sources.
- Put generated files, regressions and proof artifacts in `build/` or `out/`. Keep any local `.baseline_snapshot/` directory unchanged and excluded from builds and Git.
- Bind acceptance claims to exact source and tool inputs. Preserve failed checks and open timing/model limitations; documentation changes do not establish new hardware acceptance.
- Keep README navigation, commands, filelists and verification scope consistent with the current branch's design.
- For each new IP, define its contract, build independent verification and evaluate standalone performance before SoC integration. Then rerun system simulation, synthesis and STA for the selected implementation configuration.
- Create each new IP branch from the accepted development branch. Do not push unless explicitly requested.
- Prioritize correctness, reachable frequency and application performance, then area.
- Submit an IP or constraint fix on its owning branch, then propagate it to every later dependent branch before continuing development.
