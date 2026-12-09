# PHP parallel suite — adoption evidence

This is a one-time technical reference, not routine agent context.

The integrated sequential candidate was benchmarked in disposable GitHub Actions runners using the pinned development dependency ParaTest 7.20.0. Only three development packages were added; Composer confirmed every existing package record unchanged. PHP 8.3.37, PHPUnit 12.5.39, SQLite :memory:. Two samples per mode, alternating 1/2/4/4/2/1.

| OS | Sequential mean | Two processes | Four processes | Four-process reduction |
| --- | ---: | ---: | ---: | ---: |
| Linux | 21.507s | 12.865s | 9.398s | 56.3% |
| Windows | 66.145s | 40.590s | 27.194s | 58.9% |

Each of the twelve successful runs verified 988 test identities and 10922 assertions with no failures, errors or skipped tests in JUnit. The Windows CRLF-sensitive inventory schema assertion was normalized without changing its required enum or assertion count. Linux run 48212647825 job 147992478717; Windows run 48213703192 job 147996067280. Both are experimental PR #75, not merged. Composer lock delta run 48215039367 job 148000579750.

Default for new declarative packets: exact four-process full suite when the reviewed package is installed and matches the lock reference; otherwise exact sequential full suite, selected before execution. CI always uses the pinned parallel suite. Historic packet definitions remain unchanged. Do not auto-retry failed parallel execution sequentially to convert a failure into PASS. Independent QA should verify local Windows installation, test isolation, complete coverage, and actual timing; runner results do not predict the owner's machine. No recurring benchmark workflow, telemetry agent or routine owner input. Existing CI warnings about missing disposable .env are not used to infer failure or suppressed by changing tests.

## Independent owner-machine benchmark (Windows)

OpenCode's focused independent QA of `4124ebdffeaec652dc29de02d52718b468fb70c6` reported an isolated detached Windows worktree, portable PHP 8.3.37, Composer installation from the candidate lock, ParaTest 7.20.0, SQLite in memory and JUnit XML outside the tree. All four executions reported the same 988 tests and 10922 assertions, OK.

| Sample | Sequential | Four processes |
| --- | ---: | ---: |
| 1 | 150.7s | 88.7s |
| 2 | 139.3s | 88.9s |
| Mean | 145.0s | 88.8s |

Measured mean saving: 56.2s per complete PHP suite (38.8%, 1.63x throughput). This compares modes within the optimized candidate, not the entire historic harness. The worktree was removed after QA. System PHP 8.2.12 was incompatible with Laravel 13; the benchmark used portable PHP 8.3.37. Ensure the ordinary OpenCode environment uses its existing compatible PHP runtime before enabling the parallel suite; do not change the system runtime automatically. No separate local incremental-cache overhead measurement was reported. No repeated benchmark is required for a parser-only correction with unchanged PHP suite and dependencies.
