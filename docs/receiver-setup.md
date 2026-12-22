# RF Drone Sentinel · setup and acceptance checks

## Run a portable demonstration

Use the [online demos](https://townesbrownt.github.io/rf-drone-sentinel/), or run `python scripts/pack_site.py` from the repository and open `build/sentinel-offline/index.html`. The folder holds all five pages with their data, fonts and code inside them. It needs no server or connection, and the test bench still runs live. Links to the documentation require a connection.

On [Flight tracks](https://townesbrownt.github.io/rf-drone-sentinel/locate.html), choose each scenario:

| Test | What you should see |
| --- | --- |
| Two active links | Two colors and separate handset and aircraft estimates. Switch focus to inspect one pair. |
| Telemetry gap | Drone updates disappear between 7 and 12 seconds. Old fixes turn hollow. Speed and separation disappear once the fix expires. |
| Silent flight | Only Link 1 has observations. Enable Ground truth to reveal the second scripted flight. |
| Single receiver | The plot has one receiver and no location estimates. Turn on Ground truth to compare. |

The scenarios filter saved observations. They do not rerun the tracker or demonstrate field performance. The clock shows simulated time. The age is elapsed scenario time since the last saved estimate. Ground truth includes the scripted path and must stay off when judging the estimator. A handset is a radio endpoint. It does not establish an individual's location or identity.

## Test the virtual receiver

Open [Receiver checks](https://townesbrownt.github.io/rf-drone-sentinel/checks.html) and select **Run checks**. Each row lists the states the receiver reported, in order. Select **Save report** for a repeatable record. For the same checks with Node.js, run `node scripts/acceptance.mjs` from the repository root. A failed case returns a nonzero exit code.

The fixture supplies 100 sample pairs every 100 ms of virtual time. A disconnect clears readiness. Reconnection starts a new session and two consecutive good blocks are required. A clock offset over 50 ms rejects a block. At 500 ms without input, the last good reading expires. These thresholds apply only to this exercise.

The continuous case advances through 360,000 blocks. It verifies the order and size of the final 64 timestamps. The CLI also samples process memory. This cannot establish physical endurance, sustained sample throughput or freedom from memory leaks. Length and range checks cannot catch every in-range sample error.

## Practice protective response

Open the [response drill](https://townesbrownt.github.io/rf-drone-sentinel/response.html). Choose an official warning, then switch between a quiet radio and a missing feed. The response should still follow the warning. Change the human input to unassessed and choose agreeing reports. The exercise should still leave intent unknown. Select **Save practice record** to keep a local text example. Nothing is dispatched.

## Before buying a board

The existing FPGA design expects 12-bit complex samples at 32 MS/s. It models a slice centered on 915 MHz. It does not automatically cover 2.4 and 5 GHz radios. A board also needs a suitable RF front end and a sample interface. The top level currently exposes VGA, alert and fault outputs. No live location feed exists.

[Digilent's Cmod A7-35T](https://digilent.com/shop/cmod-a7-35t-breadboardable-artix-7-fpga-module/) uses the FPGA family and size studied here. Its listed board price exceeded the $100 target when checked. No board purchase is needed for the replay.

[Espressif's ESP32-C5 development board](https://www.espressif.com/products/devkits) is a lower-cost Wi-Fi and Bluetooth development platform. It cannot replace the wideband sample input. This release does not ship verified board firmware. A successful browser replay does not validate an antenna, clock, USB driver or physical receiver.

## Interpreting a borrowed drone test

Confirm the model and configuration with its owner. [FAA Remote ID guidance](https://www.faa.gov/uas/getting_started/remote_id) distinguishes a standard aircraft's control station report from an add-on module's takeoff report. Neither is a measurement by this simulated sensor network. Radio silence can result from missing coverage, interference or an absent transmission. It does not establish autonomous flight. Multiple transmitters can also belong to one aircraft. Keep unknowns explicit.

For a reproducible comparison record the preset, simulation time, whether truth was displayed and which tracks had fresh fixes. Run `node tests/tracks.mjs` for the observation checks or `node scripts/check_site.mjs BASE_URL TOOLKIT_DIRECTORY` with Chrome and playwright-core for the interface checks. Follow the hardware guard rules in the development workspace.
