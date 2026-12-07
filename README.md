# ToneProof

ToneProof is a small-theater calibration server for synthetic measurements. Import impulse responses for each seat and physical output. Adjust each output's added delay, polarity, and frequency bands. Compare the resulting seat signal against the listening reference, then release a table for an offline synthesizer.

## Run locally

Use Python 3.12, with SQLite from the standard library. No package installation is needed. Start the service on loopback with a new database.

```bash
python3 -m toneproof.service --port 8080 --database demo.sqlite3
```

In another terminal, run the example against that empty database.

```bash
python3 examples/walkthrough.py
python3 -m toneproof.exchange output/table.json examples/probes.json output/electrical.wav
```

The example first auditions a draft with the right output wired out of phase, then reverses its polarity and releases the corrected plan. Listen to `output/draft-front.wav`, `output/corrected-front.wav` and `output/reference-front.wav` at the same player volume. They contain 250, 500 and 1000 Hz tones in that order. The first two are quieter in the draft because of cancellation. `electrical.wav` carries the three calibrated output signals before the room responses are applied.

## HTTP endpoints

Send UTF-8 JSON with a content length to measurement and revision creation endpoints. JSON objects have the exact fields shown in the fixture files. IDs are lowercase letters, digits and hyphens, starting with a letter. Use an empty database for the walkthrough or use a fresh session ID for a second measurement.

| Method and path | Result |
| --- | --- |
| GET `/health` | Readiness |
| POST `/sessions` | Import one immutable measurement. See `examples/session.json`. |
| GET `/sessions` | List measurement IDs |
| GET `/sessions/{id}` | Read the complete measurement |
| POST `/sessions/{id}/revisions` | Save a full plan as a new numbered revision. See `examples/corrected.json`. |
| GET `/sessions/{id}/revisions` | List drafts and publication status |
| GET `/sessions/{id}/revisions/{n}` | Read the saved plan and its publication status |
| GET `/sessions/{id}/revisions/{n}/report` | Per-seat, per-probe complex gains, absolute errors and pass results |
| GET `/sessions/{id}/revisions/{n}/seats/{seat}/actual.wav` | Mono listening preview |
| GET `/sessions/{id}/revisions/{n}/seats/{seat}/reference.wav` | Mono reference preview |
| POST `/sessions/{id}/revisions/{n}/release` | Publish that revision when every point passes. A repeated release is safe. |
| GET `/sessions/{id}/revisions/{n}/table` | Download the stored, published `toneproof-table/v1` JSON |

Invalid input returns 400, unknown identities 404, and an existing session ID, out-of-tolerance release, or unreleased download 409. Failed release includes the comparison report. A rejected revision never alters a previous release. Stop the server with Ctrl-C.

## Signal and table contracts

- Each measurement has one sample rate (8000–48000 Hz), an ordered list of physical output IDs, an ordered list of probes, one signed impulse response per seat and output, and a per-output `delay_budget`. A tap is a gain at a sample offset. The target for each probe in each seat has its own amplitude, arrival sample and absolute error tolerance.
- Each `delay_budget` row names one output and records the rack's pre-existing device delay (`existing`), the total delay ceiling (`total_limit`) and `in_measurement`, which says whether that existing delay is already embedded in the measured impulse responses. An existing delay may not exceed its ceiling. The list may be empty for outputs with no registered rack delay.
- A plan lists every output exactly once. Delay is a non-negative integer count of added samples, polarity is +1 or −1, and frequency intervals include both endpoints. An empty interval list mutes an output. Output order comes from the session, independent of the order of settings submitted. When a budget exists, the added delay plus the existing delay must not exceed the output's total limit; landing exactly on the limit is accepted.
- For a probe frequency, each electrical gain is the polarity times the phase rotation of its added delay, or zero outside its bands. The room transfer is the sum of each tap's gain times the phase rotation of its arrival. The listener receives the complex sum of electrical gain times room transfer over all outputs. The error is the magnitude of the difference between that complex value and the reference. A probe starts at sine phase zero and spans an integral number of samples.
- The approval report, release decision and offline table apply only the newly added delay. Seat audition (`actual.wav`, the paired player and meters) simulates the full physical chain: an existing delay whose `in_measurement` is false is added once to that output's phase rotation, while an existing delay already captured by the measurement is never compensated twice. Reference previews ignore the budget. The published `toneproof-table/v1` JSON never contains the budget.
- The PCM preview renders separate steady-state probe segments, without attack, decay, or tail. Actual and reference use the same probe level, fixed PCM scale and signed 16-bit saturation at the container bounds. This is a playback representation of predicted seat response. Approval uses the complex gains before PCM saturation.
- The offline consumer recognizes `toneproof-table/v1`, the source session ID and revision, sample rate, output order and complete channel settings. It renders the original sequence of test probes into interleaved PCM16 WAV, with one channel per named electrical output and the corresponding calibration applied. The table does not require a server connection or embed room measurements.

## Public tests

```bash
python3 -B -m unittest discover -s tests -v
```

The suite sends real HTTP requests to a loopback server with a temporary SQLite database. It covers failed intake and edits, wrong polarity, wrong delay, band selection, publication, persistence, and sample-level agreement with the audible reference and offline outputs.

## Browser workbench

Open the same service URL in a browser. Start with the synthetic room or import new measurements. Inspect the original impulse data, create a revision using the output editor, and check the seat tolerance matrix. The separate actual and reference audio tracks use exactly the service's fixed PCM scale. The paired player can switch between those two tracks at the same time position.

- A release archive stores the published table bytes, the comparison report and listening notes from the specified revision. The offline desk verifies the files against the archive manifest and lets you audition the independent electrical output; it does not insert new measurement records.
- A fieldwork sheet assigns measured seat and output identities to layout coordinates and cable labels, estimates a visit order, and prints a separate check slip for each seat. Work order notes and paths do not change the measurements or calibration references.
- Listening notes are scoped to the revision. Completing a note records its reviewer. Notes and printable reports do not change the existing release criteria.
