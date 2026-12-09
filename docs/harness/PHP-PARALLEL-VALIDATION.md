# PHP parallel suite — adoption evidence

This is a one-time technical reference, not routine agent context.

The integrated sequential candidate was benchmarked in disposable GitHub Actions runners using the pinned development dependency ParaTest 7.20.0. Only three development packages were added; Composer confirmed every existing package record unchanged. PHP 8.3.37, PHPUnit 12.5.39, SQLite :memory:. Two samples per mode, alternating 1/2/4/4/2/1.

| OS | Sequential mean | Two processes | Four processes | Four-process reduction |
| --- | ---: | ---: | ---: | ---: |
| Linux | 21.507s | 12.865s | 9.398s | 56.3% |
| Windows | 66.145s | 40.590s | 27.194s | 58.9% |

Each of the twelve successful runs verified 988 test identities and 10922 assertions with no failures, errors or skipped tests in JUnit. The Windows CRLF-sensitive inventory schema assertion was normalized without changing its required enum or assertion count. Linux run 48212647825 job 147992478717; Windows run 48213703192 job 147996067280. Both are experimental PR #75, not merged. Composer lock delta run 48215039367 job 148000579750.

Default for new declarative packets: exact four-process full suite when the reviewed package is installed and matches the lock reference; otherwise exact sequential full suite, selected before execution. CI always uses the pinned parallel suite. Historic packet definitions remain unchanged. Do not auto-retry failed parallel execution sequentially to convert a failure into PASS. Independent QA should verify local Windows installation, test isolation, complete coverage, and actual timing; runner results do not predict the owner's machine. No recurring benchmark workflow, telemetry agent or routine owner input. Existing CI warnings about missing disposable .env are not used to infer failure or suppressed by changing tests.
