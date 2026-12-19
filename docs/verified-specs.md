# Verified specs

Facts the simulator is allowed to use. Each has a source. Anything marked **unverified** must not drive a README number until it is confirmed.

ExpressLRS source quoted below is `ExpressLRS/ExpressLRS` master at commit `593b24aac31513faa7eaf452835dd6877de16800` (read 2026-12-16).
- FHSS: [src/lib/FHSS/FHSS.cpp](https://github.com/ExpressLRS/ExpressLRS/blob/593b24aac31513faa7eaf452835dd6877de16800/src/lib/FHSS/FHSS.cpp)
- Air rates: [src/src/common.cpp](https://github.com/ExpressLRS/ExpressLRS/blob/593b24aac31513faa7eaf452835dd6877de16800/src/src/common.cpp), field names in [src/include/common.h](https://github.com/ExpressLRS/ExpressLRS/blob/593b24aac31513faa7eaf452835dd6877de16800/src/include/common.h)

## 1. ExpressLRS 900 MHz (primary target)

### Channel plan, FCC915 domain (verified)
`{"FCC915", 903500000, 926900000, 40, 915000000}` in `FHSS.cpp`:
- 40 channels, 903.5 MHz to 926.9 MHz.
- Spacing = (926.9 - 903.5) / (40 - 1) = **0.600 MHz** (code: `freq_spread = (stop - start) / (count - 1)`).
- Channel *k* = 903.5 + 0.6 *k* MHz, *k* = 0..39.
- AU915 (for reference): 20 channels, 915.5-926.9 MHz.

### Hop sequence (verified)
From `FHSSrandomiseFHSSsequenceBuild`:
- Sequence length = floor(256 / 40) * 40 = 240 hops, built from a seed (derived from the binding phrase).
- The sequence is split into blocks of 40. Every block is a permutation of all 40 channels, so **each channel is used exactly once per 40 hops**.
- **The sync channel is always first in every block.** Sync channel = `freq_count / 2` = channel 20 = **915.5 MHz**. So every 40th hop lands on 915.5 MHz. This is a strong, public signature for the classifier.
- The other 39 positions are shuffled with a seeded PRNG (Fisher-Yates style swaps within the block).
- We do not need or use the PRNG to decode anything; the simulator only needs "a seeded permutation per block with the sync channel first".

### Air rates on SX127x radios (verified)
Columns: bw, sf, cr, preamble, TLM ratio, FHSShopInterval (packets per hop), packet interval (us), payload, numOfSends. Time on air from `ExpressLRS_AirRateRFperf`.

| Mode | Modulation | SF | Packet interval | Hop every | Dwell per hop | Time on air | Telemetry |
|---|---|---|---|---|---|---|---|
| 200 Hz | LoRa BW 500 kHz, CR 4/7 | 6 | 5 ms | 4 pkts | 20 ms | 4.38 ms | 1:64 |
| 100 Hz 8ch | LoRa BW 500 kHz, CR 4/8 | 6 | 10 ms | 4 | 40 ms | 6.69 ms | 1:32 |
| 100 Hz | LoRa BW 500 kHz, CR 4/7 | 7 | 10 ms | 4 | 40 ms | 8.77 ms | 1:32 |
| 50 Hz | LoRa BW 500 kHz, CR 4/7 | 8 | 20 ms | 4 | 80 ms | 18.56 ms | 1:16 |
| 25 Hz | LoRa BW 500 kHz, CR 4/7 | 9 | 40 ms | 2 | 80 ms | 29.95 ms | 1:8 |
| 50 Hz DVDA | LoRa BW 500 kHz, CR 4/7 | 6 | 5 ms (each packet sent 4x) | 2 | 10 ms | 4.38 ms | 1:64 |

Dwell per hop = packet interval x hop interval (derived). LoRa symbol time = 2^SF / BW, e.g. SF6 at 500 kHz = 128 us.

### Air rates on LR1121 / LR2021 radios (verified, newer hardware)
Same table plus two faster 900 MHz modes:
- **1000 Hz 8ch: GFSK** 300 kbps, 100 kHz deviation, 467 kHz RX bandwidth, 1 ms packet interval, hop every 2 packets (2 ms dwell), telemetry 1:128.
- **250 Hz: LoRa** BW 500 kHz, SF5, CR 4/8, 4 ms interval, hop every 4 (16 ms dwell).

This reconciles the brief's open question: SX127x tops out at 200 Hz; the "1000 Hz on 915" figure is the LR1121 GFSK mode.

### Sync and telemetry (verified)
- Sync packets are sent on the sync channel every 600 ms while disconnected, every 5000 ms while connected (`SyncPktIntervalDisconnected/Connected`, all 900 MHz SX127x rates).
- Every Nth packet (TLM ratio) is a telemetry reply transmitted **by the receiver on the drone**, on the current hop channel. So one link is really two emitters at different power and position, sharing a hop schedule.

### FCC compliance check (derived)
LoRa BW 500 kHz means 20 dB bandwidth >= 250 kHz, so 15.247 requires >= 25 channels and <= 0.4 s occupancy per 10 s. ELRS uses 40 channels; at 200 Hz each channel is visited once per 40 x 20 ms = 0.8 s, so about 12.5 visits x 20 ms = 0.25 s per 10 s. Compliant, and a useful sanity check for the simulator.

## 2. TBS Crossfire 900 MHz (mostly unverified)
- Max update rate 150 Hz (brief, oscarliang.com). Uses 915 MHz in the US version ([TBS Crossfire manual](https://www.team-blacksheep.com/media/files/tbs-crossfire-manual.pdf)).
- Uses frequency hopping ([reverse-engineering write-up via Hackaday](https://hackaday.com/tag/tbs-crossfire)).
- **Unverified:** channel count, spacing, modulation per mode (forum claims 150 Hz is not LoRa and 50 Hz is LoRa: [IntoFPV](https://intofpv.com/t-crsf-lora), anecdotal), dwell. Next source to check: the FCC ID filing for the Crossfire TX ([fcc.report QOS-TXMICRO](https://fcc.report/FCC-ID/QOS-TXMICRO/5048810.pdf)), whose operational description should list the hop channels.
- Simulator plan until then: model "Crossfire-like" as a parameterized FSK/LoRa hopper and say so in the README.

## 3. Confusers (legitimate hoppers in 902-928 MHz)

### LoRaWAN US915 (verified, one item to confirm)
- Uplink: 64 x 125 kHz channels, 902.3-914.9 MHz, 200 kHz spacing ([Semtech coexistence paper](https://lora-developers.semtech.com/library/tech-papers-and-guides/coexistence-of-lorawan-and-uhf-rfid), [TTN US915](https://www.thethingsnetwork.org/docs/lorawan/regional-parameters/us915/)).
- Uplink: 8 x 500 kHz channels from 903.0 MHz, 1.6 MHz step ([MultiTech ChannelPlan_US915](https://os.mbed.com/teams/MultiTech/code/libmDot-mbed5//file/acc0468b9aec/plans/ChannelPlan_US915.h)). Confirm against LoRa Alliance RP002.
- Downlink: 8 x 500 kHz from 923.3 MHz, 600 kHz step; RX2 default 923.3 MHz at DR8 (TTN, MultiTech).
- Uplink dwell limit 400 ms per message (TTN).
- Behavior: devices pick a random channel per uplink, sparse and bursty (seconds to minutes apart), not a fast regular hop. Key contrast with ELRS: also LoRa chirps, but no 5-20 ms cadence and 125 kHz bandwidth on most uplinks.

### UHF RFID readers, EPC Gen2 (verified example plan)
- Common FCC plan: 50 channels x 500 kHz, 902.75-927.25 MHz ([vendor FCC filing TQ4XC2600](https://fcc.report/FCC-ID/TQ4XC2600/3821361.pdf)).
- Dwell up to 0.4 s per channel; with < 250 kHz 20 dB bandwidth the 15.247 window is 20 s, so ~50 channels are cycled before reuse ([ST AN5807](https://www.st.com/resource/en/application_note/an5807-frequency-hopping-strategies-for-st25ru3993-stmicroelectronics.pdf), [47 CFR 15.247](https://www.law.cornell.edu/cfr/text/47/15.247)).
- Signal: continuous-wave carrier with ASK/PR-ASK reader commands, tags backscatter. Key contrast: long dwell (100s of ms), near-continuous duty cycle.

### AMI smart meters (partly verified)
- Landis+Gyr Series 5: RF Mesh IP uses IEEE 802.15.4 SUN FSK, 400 kHz spacing, 50/150/200 kbps; legacy RF Mesh uses 2-FSK/2-GFSK, 100-300 kHz spacing, 9.6-300 kbps ([L+G product sheet](https://landisgyr.com/content/dam/landisgyr/products/product-sheets/devices/2510%20LG%20Series%205%20Network%20Node%20PS%20digital.pdf)).
- Itron NAN: FHSS in 902-928 MHz, FSK or OFDM ([Itron spec](https://na.itron.com/o/commerce-media/accounts/-1/attachments/3812761)).
- **Unverified:** hop channel count and dwell per vendor. Simulator plan: FSK bursts of a few ms to tens of ms, random channel, low duty cycle, on a 400 kHz grid.

### Z-Wave US (verified, not a hopper)
- Fixed channels 908.4 MHz and 916.0 MHz; FSK/GFSK at 9.6 / 40 / 100 kbps ([Silicon Labs selector guide](https://pages.silabs.com/rs/634-SLU-379/images/Z-Wave-Selector-Guide-SiliconLabs.pdf), [Silicon Labs regions](https://www.silabs.com/wireless/z-wave/global-regions)). Per-rate channel pairing unresolved; does not matter for detection.
- Role in the simulator: fixed-frequency bursty FSK that must not be called a hopper.

## 4. Regulation (verified)
47 CFR 15.247, 902-928 MHz FHSS ([Cornell LII](https://www.law.cornell.edu/cfr/text/47/15.247)):
- 20 dB BW < 250 kHz: >= 50 channels, <= 0.4 s per 20 s. 20 dB BW >= 250 kHz: >= 25 channels, <= 0.4 s per 10 s. Max 20 dB BW 500 kHz.
- Power: 1 W with >= 50 channels, 0.25 W with 25-49.

## 5. Field conditions (for `sentinel.bench.field_scene`)
- **Air-to-ground fading (verified):** measured Rician K-factor in L-band (about 970 MHz, just above our band) is 12 dB near-urban and 14 dB suburban ([Matolak and Sun, Part III](https://scholarcommons.sc.edu/elct_facpub/317)), and 12.8 dB over hills ([Part II](https://scholarcommons.sc.edu/elct_facpub/320)). Scenes draw K from 0 to 14 dB, so most are harsher than those averages.
- **Delay spread (partly verified):** the same study reports 10-60 ns average RMS at C-band with a maximum near 4 us; the L-band figures were not found. Scenes draw a mean path delay from 10 to 500 ns.
- **Clock error (partly verified):** ExpressLRS documentation says links tolerate up to 50 ppm relative crystal error, with typical crystals near 10 ppm ([ExpressLRS](https://www.expresslrs.org/hardware/crystal-frequency-error), written for its 2.4 GHz parts). Scenes draw up to +/-50 ppm.
- **Assumptions, no source:** 20 us RMS packet jitter, 10 % missing packets, Doppler 5-60 Hz (60 Hz is 20 m/s at 915 MHz), other emitters up to 40 dB above the noise, and a LoRaWAN gateway sending a 500 kHz downlink every 100 ms on average.

## Open items
1. Crossfire channel plan and modulation (FCC filing).
2. LoRaWAN US915 500 kHz uplink plan against RP002.
3. AMI hop count and dwell from an FCC test report.
