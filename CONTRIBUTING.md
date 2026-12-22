# RF Drone Sentinel · developer guide

Start with the [working demos and scope](README.md). The [original brief](docs/BRIEF.md) describes the project goals. Historical decisions live in the design log.

## Where changes belong

| Area | Source of truth | Check |
| --- | --- | --- |
| Signal and detector behavior | [Python reference](src/sentinel/) | [Software tests](tests/) |
| FPGA logic | [RTL](rtl/) and [ROM export](scripts/export_roms.py) | [Hardware benches](tb/) and [simulator selection](tests/test_rtl.py) |
| Pages and style | [One stylesheet](docs/sentinel.css) and [shared modules](docs/app/) | [Browser checks](scripts/check_site.mjs) and [page tests](tests/test_site.py) |
| Browser detector | [Worker modules](docs/try/) | [Browser parity tests](tests/test_try_js.py) and [pipeline benchmark](scripts/bench_pipeline.mjs) |
| Flight tracks | [Scenario data exporter](scripts/export_locate_demo.py), [state](docs/app/replay.js) and [view](docs/app/map.js) | [Scenario checks](tests/tracks.mjs) |
| Evidence | [Stored result files](results/) and [figure scripts](scripts/) | [Generated README section](scripts/update_readme_results.py) and [figure tests](tests/test_figures.py) |

## Verify a change

Use Python 3.13 or newer, uv and a recent Node.js. From the repository root, install the locked environment and run the relevant checks. The hardware guard uses workstation sensors. The [Linux workflow](.github/workflows/ci.yml) runs the reference tests and both hardware simulators.

```sh
uv sync --locked
node tests/tracks.mjs
uv run python scripts/health.py -- uv run pytest -q -rs
```

Check the skip summary. Icarus and Verilator run separately in CI. A passing software run alone does not verify the RTL. [Setup checks](docs/receiver-setup.md) cover offline playback and example observations. Use the resource guard for long local jobs and benchmarks.

## Change or add a page

The pages share one design. Reuse it before adding to it:

- **Two surfaces.** The page itself is a paper sheet. Anything the receiver would show goes on a dark `.screen`. Take colors from the variables in [`sentinel.css`](docs/sentinel.css), never from a page.
- **Shared parts.** [`page.js`](docs/app/page.js) has the helpers, [`player.js`](docs/app/player.js) runs playback, [`evidence.js`](docs/app/evidence.js) works out why a burst was called, and [`packet-clock.js`](docs/app/packet-clock.js) draws the dial.
- **One menu.** It follows a signal through the project. A new page joins the menu on every page, the packer and the browser checks.

With Chrome installed and `playwright-core` in some folder, serve `docs/` and run `node scripts/check_site.mjs http://127.0.0.1:8000/ FOLDER`. It opens every page at 1280, 390 and 320 pixels wide. Run it again on the packed copy to check offline use. CI runs both.

## Preserve evidence

Keep the receive-only scope, the Copper display and reduced-motion behavior. Compare any changed integer behavior against the Python reference before changing RTL or browser code. Keep simulated results, synthesis estimates and physical measurements distinct. Use fresh evaluation seeds after tuning.

The results generator replaces everything between the README results markers. Change the [generator](scripts/update_readme_results.py) for generated text. Keep hand-written navigation outside those markers. Regenerate figures and ROMs only from their source definitions and review the resulting diff.

## Keep the repository easy to navigate

- Update the [README](README.md) when a default, capability, limitation or entry point changes. Describe the current behavior once.
- Keep reviewable changes together. Use short commit subjects naming the component and the outcome. Separate generated data refreshes from software changes.
- Put a brief user-visible summary in the [changelog](CHANGELOG.md). Put the rationale, alternatives and tradeoffs in the [design log](docs/design-log.md). Link the existing explanation instead of repeating it.
- Keep local runs, private inputs and scratch files outside tracked paths. Before committing, inspect `git status --short`, `git diff --cached --stat` and `git diff --cached --check`. Check relative links from the file containing them.
