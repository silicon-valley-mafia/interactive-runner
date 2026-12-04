# Profiles

One folder per profile: `setup.sh` (optional, runs on the runner before the session) and `exec.sh`
(optional, wraps every command). Select one with the workflow input `profile: <folder name>`.

| profile | purpose |
|---|---|
| `example` | template + self-test: exports one variable, wraps commands with a log line |

How to write one: [../docs/CUSTOMIZE.md](../docs/CUSTOMIZE.md).
