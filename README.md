# iPad LightBurn remote

Public page: https://tools.braddcorp.com/ipad-lightburn-remote/

iPad page for a two-sided LightBurn job. One big button walks a person through side 1, the flip, and side 2. The operator uses the iPad. The Mac runs LightBurn and this server.

This page is a remote control. It is not a safety system. Fire is allowed from a touch button on the same Wi-Fi, with no check that a shield is closed or that an e-stop is clear. See [docs/safety-plan.md](docs/safety-plan.md) before automating the start.

## Run

From this folder:

```bash
python3 -u server.py
```

Open the address it prints, on the iPad, on the same Wi-Fi as the Mac. The page title is **iPad LightBurn**. The listen port is **8787** on every interface. The last LAN address used was `http://10.0.10.66:8787` (the old `192.168.0.235` address is stale).

LightBurn has to be open on the galvo device before the first Next. On this Mac that device is named **FSI laz**. The first Next of a new pairing asks for **Allow** on the Mac. That dialog lasts about 30 seconds. The first Frame can ask for Accessibility once, for the process that is running `server.py`.

Stop the remote by quitting that Python process. Nothing else keeps the page up.

`index.html` is read when the server starts. A change to `server.py` or `index.html` needs the process killed and started again. Editing `state.json` moves the page without a restart. The page polls `/api/state` about every 3 seconds while the big button is idle.

## What the button does

The staff list is `~/Downloads/Staff names copy.csv`. No header. Column 1 is the full name (`%0`). Column 2 is the phone (`%1`). Row 0 is Adin Bradd. The list is not in this repo.

The job file is the iCloud file:

`~/Library/Mobile Documents/com~apple~CloudDocs/FSI jumk/small stuff.lbrn2`

Names stay as LightBurn variable text. The server only changes the current row, which side is allowed to mark, and it forces the Register outline (layer 00) to stay off. It does not move artwork.

| Step | Button | What happens |
| --- | --- | --- |
| ready | Next | Loads side 1 (logo), frames it, goes to Fire |
| fire1 | Fire | Clicks LightBurn **Start**. Goes to the flip |
| flip | Next | Closes the live framing window, loads side 2 (name and phone), frames it, goes to Fire |
| fire2 | Fire | Clicks **Start**, then advances to the next person |

**Back** returns one step and does not fire. **Skip** is only on the ready step and moves to the next person without marking.

Frame is Option-R (key code 15). Fire is a click of the toolbar button named **Start** on window 1. Option-S reports success and does not start this galvo, so Fire does not use it.

A `once` flag in `state.json` makes the side-2 Fire end the queue instead of advancing. That flag is how a single redo is kept from running the rest of the list.

Layer 00 is the card outline. It stays visible and `doOutput` stays 0. Fire does not turn it on. If that output is turned back on, a Fire will score the card edge.

## LightBurn

The server talks to LightBurn REST on `127.0.0.1:19520`.

- Pairing is `POST /api/connect` from this Mac. The HMAC secret is written to `secret.txt` (mode 600) and is not committed.
- The bearer token is hex HMAC-SHA256 of that secret and `floor(unix time / 60)`.
- Opening a job is `POST /api/file/open` with the raw `.lbrn2` body and header `X-Filename: small stuff.lbrn2`. The call returns 202. Completion is a `file_imported` event on `GET /api/events`.
- LightBurn copies the open job to a temp file under `/var/folders/.../T/lightburn-rest/<n>/`. A Save in LightBurn writes that temp file. The next Next reads the iCloud job, so a placement that was saved only in the temp file gets replaced. Copy the temp file onto the iCloud path before the next Next.
- REST cannot start a job and cannot capture the camera. This server never fires unless the iPad posts the Fire step.

Before a reload, the server closes a live framing window (Escape, then Stop / Close / Done / Cancel on a window whose title contains Fram, Preview, or Live). A save sheet is dismissed with **Don't Save**, which drops unsaved edits in the open LightBurn document.

## Current mark recipe

These live in the job file, not in the server. As of 2026-12-16:

- Side 1: 2400 mm/s, bidirectional, fill each shape on its own
- Side 2: 1800 mm/s, one direction, fill each shape on its own
- Both: 100% power, 25 kHz, crosshatch, 0.025 mm interval, 45 degrees, jump 4000 mm/s
- Register: 1500 mm/s, output off

## Files

| File | Committed | Role |
| --- | --- | --- |
| `server.py` | yes | Queue, job rewrite, LightBurn open, Frame, Fire |
| `index.html` | yes | The iPad page |
| `README.md`, `docs/` | yes | This documentation and the safety plan |
| `secret.txt` | no | LightBurn pairing secret |
| `state.json` | no | Queue cursor (`index`, `step`, optional `once`) |
| `master.lbrn2` | no | Old unused job. The iPad does not open it |

## API

- `GET /` serves the page
- `GET /api/state` returns the screen model
- `POST /api/press` runs the big button
- `POST /api/back` steps back
- `POST /api/skip` skips the ready person

There is no password on the page. Anyone on the LAN who can open port 8787 can press Fire.
