# Offline port-terminal experiments

These are exploratory branches of the simulation study. They do not alter the existing Stage 6 results or deploy a controller.

| Directory | Question |
|---|---|
| [verify](verify/README.md) | Did a simulated restart restore approved behavior and stay within budget? |
| [crane](crane/README.md) | Can a pre-motion check prevent overloads? |
| [fusion](fusion/README.md) | Can three load sensors handle persistent errors? |
| [adaptive](adaptive/README.md) | Does sensor history improve decisions under changes? |
| [hetero](hetero/README.md) | Do load, current, acceleration and resistance beat the best rule? |

The preceding shadow models and reports are in the repository root and docs/OT_SHADOW.md. Each subdirectory keeps its own source snapshot for independent reproduction. Results include failed runs. The hetero comparison did not meet the across-condition superiority criterion.

The repository includes code, fitted model parameters, summaries and compressed episode logs. To expand the logs into a fresh working copy run python unpack_logs.py from this directory. Large generated sensor arrays are reproducible from the pinned generators and seeds. Use a separate scratch directory containing only the Python sources to regenerate a run. The README files in each experiment document the original standalone packages, where raw arrays and checksums may also have been included. Do not mix generated and archived runs.

[Shared disturbance follow-up and paired audit](shared/README.md) compares matched thresholds and preserves both the original run and follow-up.
