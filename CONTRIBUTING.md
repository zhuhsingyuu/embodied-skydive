# Contributing

Start with a single reproducible case. A failing run is useful when another person can replay it.

## Before opening a pull request

1. Use Python 3.10+ to run `python3 scripts/evidence.py` without installing packages. For a controller change, install the corresponding environment from the [gripper guide](docs/guide.zh-CN.md) or the [arm guide](benchmarks/arms/README.md).
2. Include a regression test and run `./run.sh test` for the main runtime. An offline smoke test is `./run.sh stream --case clear --fast`. Use real time for latency claims.
3. Record the exact command, seed range, controller, input modality, simulator version and expected behavior. Identify privileged simulation inputs. Include failed attempts in the denominator and keep new trials separate from development examples.
4. Keep credentials, environment files, machine paths, service identifiers, raw audio, budget databases and downloads out of commits. Report security concerns privately to the maintainer. Avoid publishing working credentials in issues.
5. Update both overview files if the user-facing workflow changes. Run `git diff --check` and check that reported values can be recomputed from the supplied data.

## Experiment reports

Use a new output directory for each trial. To share a result, include the smallest necessary sanitized trace, control condition, scoring rule and reproduction steps. Separate physical motion from command dispatch and real models from local policies. Do not include third-party model weights or media that you lack permission to distribute.

Contributions are provided under the repository's [Apache-2.0 license](LICENSE).
