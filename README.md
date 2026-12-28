# Keyscope | Local Password Lab

A Python password-guessing simulator with a polished browser interface based on the original Keyscope design. Python executes every comparison. HTML, CSS, and JavaScript provide the interface. Tkinter and pip packages are not required.

![Keyscope password lab with the numeric example loaded](docs/screenshot.png)

## Start

Use Python 3.10 or newer. Open a terminal in this folder and run:

```text
python app.py
```

Your default browser opens the app automatically. Keep the terminal open. The usual address is `http://127.0.0.1:8765`; if that port is occupied, the app prints another local address. Press Ctrl+C in the terminal to stop the application. On Windows, `py -3 app.py` also works if the Python launcher is installed.

Optional flags: `python app.py --no-browser --port 8765`.

## Try these examples

Use the Quick scenarios in the sidebar, then click Run simulation:

- **1234 / Numeric**: Brute force with digits, maximum length 4. Found in exactly 2,345 comparisons.
- **hello123 / Dictionary**: The 18th built-in dictionary entry. Found in 18 comparisons.
- **ruhi123 / Word + number**: The separate base-word field contains `ruhi`; numeric suffix length is 3. Generates `ruhi`, `ruhi0`, ..., `ruhi00`, ..., `ruhi123`. Found in 235 comparisons. The target is never automatically added to the guesses.

The Show button reveals the test password. Stop cancels the worker. Reset and Clear session cancel the current worker and clear current inputs and results.

## Methods and limits

Dictionary tests 64 built-in passwords followed by your custom entries. Enter one word per line, with up to 200 words of at most 128 characters. Duplicates are removed. Spaces, uppercase, symbols, and Unicode are supported in custom entries.

Brute force generates combinations shortest first. Choose digits, lowercase, digits plus lowercase, letters plus digits, or letters plus digits plus ASCII symbols. Default maximum length is 4; the hard maximum is 12. Increasing length does not guarantee finding a target, because all shorter combinations are tested first.

Word + number tests each supplied base word alone, then every numeric suffix from length 1 to the configured maximum, default 3 and hard maximum 6.

All methods default to 10 seconds and 100,000 comparisons. Hard limits are 60 seconds and 1,000,000 comparisons. Candidates are generated lazily rather than held in a huge list. The worker checks cancellation and both budgets before each comparison and yields briefly every 256 guesses. Python publishes progress at most 20 times per second; the browser reads state every 100 ms during a run.

The progress bar reports used attempt budget, not estimated remaining time. An early match can end a search before 100%. An out-of-space brute-force target produces zero attempts with an explicit explanation. Not found can also mean exhaustion or a reached budget. A failed search never establishes that a password is secure.

This exercise compares candidate strings directly. It teaches guessing order and bounded search; it does not reproduce password-hashing costs or real authentication systems.

## Local operation and privacy

The native app uses a loopback HTTP server bound only to `127.0.0.1`. In Docker it listens inside the container on `0.0.0.0`; Compose publishes the port only on the Windows host loopback address. Browser inputs travel only to the Python process on the same computer. There are no external service requests, cloud uploads, Wi-Fi operations, account logins, packet captures, or attack targets.

Passwords, custom words, and progress remain in process/browser memory. There is no file storage, browser storage, analytics, or request-body logging. A random in-memory session token and same-origin checks protect local API calls. Application responses disable caching. Reset clears application references; forensic erasure of Python/browser memory is not guaranteed.

The original published Keyscope site is separate from this local Python application. Use the address printed by `python app.py` for real Python execution.

## Understand the project

- `engine.py`: configuration, lazy candidate generation, actual comparisons, limits, progress snapshots.
- `app.py`: local HTTP server, one background worker, start/stop/reset operations, transient progress.
- `web/index.html`: accessible page structure and controls.
- `web/styles.css`: original Keyscope visual system.
- `web/simulator.css`: experiment cards, method selector, live console, responsive layouts.
- `web/simulator.js`: form controls and communication with the local Python engine. No guessing algorithm is hidden in the UI.
- `test_simulator.py`: standard-library engine and local HTTP integration tests.

The How it works page contains explanations suitable for a class demonstration. No em dash characters are used in the project.

## Tests

```text
python -m unittest -v
```

Tests verify real comparison counts, all methods, extended character sets, dictionary/custom entries, limits, Stop/Reset, invalid input, and local API access checks. Tests use synthetic sample passwords only and require no Tkinter or desktop display.


## Docker

Docker support is included. With Docker Desktop running, open a terminal in this folder:

```text
docker compose up --build -d
```

Open http://127.0.0.1:8765 manually. You do not also run `python app.py`. Use `docker compose ps` for status, `docker compose logs -f` for messages, and `docker compose down` to stop and remove this project's containers. Rebuild after source changes with `docker compose up --build -d`.

Docker downloads the standard Python 3.12 image automatically on the first build. No Python or pip installation is needed on the host for this route.

For a different local port, set `KEYSCOPE_PORT=8766` in a `.env` file in this folder before starting Compose. The internal and external ports stay matched so the local Host/Origin checks remain valid.
