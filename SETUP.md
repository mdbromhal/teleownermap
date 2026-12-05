# Setup guide

This guide walks through teleownermap step by step: install (steps 1–4), load the data (step 5), match records (step 6), look things up in the terminal or the web app (step 7) and rebuild the reports (step 8). If you have Docker, step 10 replaces steps 3–6 with two commands.

You type each command shown in a grey box into a terminal and press Enter. Lines that start with `#` are comments; you don't need to type them.

## 1. What you need

- **A computer with 8 GB of RAM.** A 4 GB computer works with the slower `--low-memory` option (step 5).
- **About 20 GB of free disk space.** The downloads are about 1 GB and the database about 8 GB; the rest is working room.
- **Python 3.11 or newer.**
- **curl**, a small download program. It's used to fetch FCC files.
- **An internet connection** for the downloads.

### Check what you have

Open a terminal:

- **macOS:** open *Terminal* (Applications → Utilities).
- **Windows:** open *PowerShell* from the Start menu.
- **Linux:** open your terminal app.

Then type:

```
python3 --version
curl --version
```

On Windows, type `python --version` instead of `python3 --version`.

If Python says 3.11 or higher, and curl prints a version, you're ready. If not:

- **Python:** install it from [python.org/downloads](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** in the installer.
- **curl:** it comes with macOS and with Windows 10 and 11. On Linux, install it with your package manager (for example `sudo apt install curl`).

## 2. Get the project

Download the project from its GitHub page (**Code → Download ZIP**) and unzip it, or use `git clone` if you know git. Then move into the project folder in your terminal, for example:

```
cd ~/Downloads/Mapping-Telecom-Ownership-Using-Tor-Anonymity-Analysis-Techniques
```

(A folder unzipped from GitHub's ZIP ends in `-main`; use the name you see.)

**Run every command in this guide from inside this folder.** The tool saves its data in a `data` folder and its results in a `results` folder here.

## 3. Install

Create a private Python environment for the tool (so it doesn't affect anything else on your computer), turn it on, and install the tool into it.

**macOS and Linux:**

```
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

**Windows (PowerShell):**

```
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

If Windows says running scripts is disabled, run this once and try the second line again:

```
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

When the environment is on, your prompt starts with `(.venv)`. **Each time you open a new terminal**, go to the project folder and run the second line again (`source .venv/bin/activate` or `.venv\Scripts\Activate.ps1`) before using the tool.

Keep the `-e` in `pip install -e .`: it makes the tool use the `data` folder inside the project.

Optional extras (most users don't need these):

- `pip install -e ".[figures]"` — adds matplotlib, for drawing the paper's figures.
- `pip install -e ".[dev]"` — adds the testing and code-style tools, for developers.

## 4. Your secret key

The tool never stores people's home addresses, personal phone numbers or emails in plain text. It stores scrambled versions ("keyed hashes") made with a secret key that is unique to your computer.

**You don't need to do anything to create it.** The key is made automatically the first time you load data (step 5) and saved here:

- **macOS / Linux:** `~/.config/teleownermap/hmac.key`
- **Windows:** `C:\Users\<your name>\.config\teleownermap\hmac.key`

Things to know:

- **Back the key up somewhere safe and private.** If you lose it, the database has to be rebuilt from the downloads (step 5 with `--no-download`).
- **Don't share it.** Anyone with both your key and your database could try to work out the hidden values.
- The key is kept outside the `data` folder on purpose, so copying the data folder doesn't copy the key.
- To keep the key somewhere else, set the environment variable `TELEOWNERMAP_HMAC_KEY_FILE` to the file's full path before running the tool.
- On macOS and Linux the file is made readable only by you. On Windows, check that the folder isn't shared or synced to a cloud drive.

## 5. Download and load the data

The tool uses four public sources. FCC and GLEIF are downloaded for you; the Robocall Mitigation Database (RMD) and NANPA's numbering file you download yourself in a browser.

### 5a. FCC and GLEIF

This downloads the newest FCC and GLEIF bulk files and loads them into a local database (`data/teleownermap.duckdb`). Load FCC first, then GLEIF:

```
python -m teleownermap.ingest fcc
python -m teleownermap.ingest gleif
```

Each step prints a line per file as it finishes. Leave the terminal open until it's done.

Options:

- `--low-memory` — for computers with about 4 GB of RAM. Slower, but uses less memory. Example: `python -m teleownermap.ingest fcc --low-memory`
- `--no-download` — skip downloading and load the newest files you already downloaded. Use this to rebuild the database.
- `--db PATH` — use a different database file (default: `data/teleownermap.duckdb`).
- `--data-dir PATH` — use a different data folder (default: `data`).

Every download is kept unchanged in `data/snapshots/<source>/<date>/`, with a small record of where it came from and its fingerprint, so you can always check results against the exact files used.

To only download (without loading), you can run `python -m teleownermap.ingest.download fcc` or `... gleif`.

### 5b. Robocall Mitigation Database (RMD)

The RMD lists every voice provider that filed a robocall mitigation certification with the FCC.

1. Open the RMD welcome page, <https://fccprod.servicenowservices.com/rmd?id=rmd_welcome>, and download the CSV export of all filings.
2. Make a folder named after today's date and put the file in it, for example `data/snapshots/rmd/2026-11-23/Robocall_Mitigation_Database.csv`.
3. Load it (after FCC, since it attaches filings to FCC's FRNs):

```
python -m teleownermap.ingest rmd
```

It loads the newest file under `data/snapshots/rmd/`. Use `--path FILE` for another file and `--label YYYY-MM-DD` to set the snapshot date (default: the folder name). Loading the same snapshot again replaces the earlier load. The contact person's phone number and address are stored only as scrambled hashes (step 4).

### 5c. NANP phone-number blocks (NANPA)

NANPA's report says which company holds each block of 10,000 phone numbers (area code + prefix), by its Operating Company Number (OCN).

1. Open <https://nanpa.com/reports/co-code-reports/cocodes_assign> and download the all-states **"Utilized"** file, `CoCodeAssignment_Utilized_AllStates_Public.txt`.
2. Put it in a dated folder, for example `data/snapshots/nanpa/2026-11-23/CoCodeAssignment_Utilized_AllStates_Public.txt`.
3. Load it:

```
python -m teleownermap.ingest nanp
```

**This loads into its own file, `data/nanp_staging.duckdb`, not the main database**, so search (step 7) doesn't show NANP companies yet; `results/nanp_coverage.md` (step 8) reports what it holds. To load it into the main database instead, add `--db data/teleownermap.duckdb`.

### How long loading takes

Measured on our test machine (download time not included):

| Step | Time | Peak memory |
|---|---|---|
| FCC | about 13 minutes | about 2.6 GB |
| GLEIF | about 7 minutes | about 1.5 GB |
| RMD | not timed (one 11,600-row file) | — |
| NANP | about 30 seconds | — |

### Optional: Form 602 exhibits

Some ownership filings attach PDF exhibits that the bulk files don't contain. The FCC's website blocks automated downloads, so you download them in a browser and import them:

```
python -m teleownermap.exhibits list <file number or FRN>
python -m teleownermap.exhibits add <file number or FRN> <number from list> <downloaded file>
```

`plan` and `walk` list every exhibit to download for one or more FRNs. Run `python -m teleownermap.exhibits --help` for details.

## 6. Run entity matching

After FCC, GLEIF and RMD are loaded, find records that may be the same company or person:

```
python -m teleownermap.matching run
```

This took about 2 minutes and 1.7 GB of memory on our test machine. It saves the matches in the database and the matching models in `results/`. If you load the RMD after matching, run matching again so RMD names are included.

Options:

- `--only org_fcc org_gleif person_fcc` — run only some of the three matching jobs: FCC companies and government bodies with each other (`org_fcc`), the same with GLEIF (`org_gleif`), FCC people with each other (`person_fcc`). Default: all three.
- `--db PATH` — use a different database file.

The same command has other parts used for checking match quality (`sample`, `label`, `label --review`, `evaluate`) and for timing evidence (`timing`). Run `python -m teleownermap.matching --help` to see them.

**NANP companies** are matched separately, by name only (NANPA's file has no addresses), against FCC, RMD and GLEIF names. This reads the main database without changing it and saves its "possibly same" candidates in `data/nanp_staging.duckdb` (about 1 minute):

```
python -m teleownermap.matching.nanp run
```

**RMD names in a database matched before the RMD was loaded.** You don't need this on a fresh install: if you follow steps 5–6 in order, `matching run` already includes RMD names. Our own database was matched before the RMD import and was kept unchanged, so RMD providers were matched separately with the saved matching models (no retraining), reading the main database without changing it and saving "possibly same" candidates in `data/rmd_staging.duckdb` (about 1 minute):

```
python -m teleownermap.matching.rmd run
```

The NANP and RMD candidates were checked on a hand-labeled sample with `python -m teleownermap.matching.staging_label label` and `python -m teleownermap.matching.staging_eval`; run either with `--help` to see how.

All matches are suggestions ("possibly same", unverified), never merges.

## 7. Look things up

Search the database by name or ID, see everything recorded about one entity, or see who owns it on a date. These commands only read the database:

```
python -m teleownermap.api find northstar wireless
python -m teleownermap.api find 0023917453
python -m teleownermap.api person john muleta
python -m teleownermap.api describe frn:0023917453
python -m teleownermap.api ownership frn:0023917453 2026-10-25
```

- `find` searches companies, governments and other non-person parties by name, or by FRN, LEI or RMD number.
- `person` searches people by name (word order doesn't matter).
- `describe` shows names, IDs, licenses, ownership and control statements with their source records, and "possibly same" candidates.
- `ownership` shows who owns and controls an entity on a date, in three views side by side (documented; plus unverified matches; plus Form 602 named upstream parties), each owner with a lower and upper probability.

Contact details and hash values are never shown. The README has the same lookups from Python.

**In your browser (web app).** The same searches, plus an ownership graph you can click through to each link's source record. Install the web extra once, then start it:

```
pip install -e ".[web]"
python webapp/app.py
```

It prints a line like `Open http://localhost:8770/?token=...`. Open that link in your browser. The token changes each time the app starts and every page needs it, so keep the link private. The app answers only on this computer, reads the database without changing it, and can't start while a load or matching run (steps 5–6) is using the database. Press Ctrl+C to stop it. Options: `--port 8771` for another port, `--db PATH` for another database file. With Docker, step 10 starts it for you.

**Confirm or reject matches.** Each entity's "Possibly the same" list shows the records the tool thinks may be the same company or person, never merged. To record your own judgment, start the app with `--reviews`. Each candidate then gets Confirm, Reject and Unsure buttons. A confirmed match counts in the documented view; a rejected one is left out of the unverified view; Unsure puts it back to unreviewed. Decisions are only ever added (the newest wins), and they are not encrypted, so keep personal details out of the notes. With `--reviews` the app opens the database read-write, so nothing else can use it at the same time, and any report you rerun afterwards includes your decisions. The same from the terminal:

```
python -m teleownermap.review confirm MATCH_ID --note "same LEI in the exhibit"
python -m teleownermap.review reject MATCH_ID
python -m teleownermap.review list          # current decisions (--all for every one)
python -m teleownermap.review export audit.csv   # every decision, oldest first
```

**Who holds a phone number?** After loading and matching NANP (steps 5c and 6), look up any U.S. phone number (or just its area code and prefix):

```
python -m teleownermap.matching.nanp lookup "(907) 200-1234"
```

It shows the block's state and rate center, the company NANPA assigned the block to (its OCN and name), other OCNs with the same name, and the FCC/RMD/GLEIF records that may be the same company, each with its score and labeled unverified. It answers for the block of 10,000 numbers, not the subscriber: a pooled block may be split among carriers, and a number may have been ported to another carrier.

## 8. Rebuild the reports

Each command writes a report to `results/`. Open the `.md` files in any text editor.

| Report | Command | Needs | Time |
|---|---|---|---|
| Development cases (`dev_cases.md`) | `python -m teleownermap.ground_truth` | nothing downloaded | seconds |
| Negative controls (`negative_controls.md`) | `python -m teleownermap.negative_controls` | FCC, GLEIF, matching | about 6 minutes |
| Negative-control scores (`negative_control_scores.md`) | `python -m teleownermap.known_parties score` | negative controls | seconds |
| Planted structures (`planted.md`) | see below | FCC, GLEIF, matching | not timed |
| RMD coverage (`rmd_coverage.md`) | `python -m teleownermap.rmd_coverage` | RMD | about 30 seconds |
| NANP coverage (`nanp_coverage.md`) | `python -m teleownermap.matching.nanp report` | NANP, NANP matching | under a minute |
| RMD matching (`rmd_matching.md`) | `python -m teleownermap.rmd_matching` | the separate RMD matching run (step 6) | seconds |
| Held-out case study (`case_study.md`) | `python -m teleownermap.case_study` | FCC, GLEIF, matching | about 10 seconds |
| Paper tables (`paper_tables.md`, `.tex`) | `python -m teleownermap.paper_tables` | the reports above | seconds |
| Paper figures (`figures/`) | `python scripts/make_result_figures.py` | paper tables; `pip install -e ".[figures]"` | seconds |

Run the paper tables and figures last: they read the other reports.

**Merge variants (optional).** The paper compares three versions: the main database, variant A (the NANP data and the stored NANP/RMD "possibly same" links loaded into a copy) and variant B (a copy with the NANP data and all matching rerun). Each lives in its own copy, so the main database never changes; each copy is about 9 GB:

```
cp data/teleownermap.duckdb data/teleownermap.merged_a.duckdb
python -m teleownermap.merge_staging --db data/teleownermap.merged_a.duckdb --nanp --links

cp data/teleownermap.duckdb data/teleownermap.merged_b.duckdb
cp data/nanp_staging.duckdb data/nanp_staging.merged_b.duckdb
python -m teleownermap.merge_staging --db data/teleownermap.merged_b.duckdb --nanp
python -m teleownermap.matching run --db data/teleownermap.merged_b.duckdb --model-dir results/merged_b
python -m teleownermap.matching.nanp run --staging data/nanp_staging.merged_b.duckdb --main data/teleownermap.merged_b.duckdb --model-dir results/merged_b
python -m teleownermap.merge_staging --db data/teleownermap.merged_b.duckdb --links --no-rmd --nanp-staging data/nanp_staging.merged_b.duckdb
python -m teleownermap.matching evaluate --db data/teleownermap.merged_b.duckdb --rescore --out results/merged_b/match_eval.md
```

Then rerun the reports above for each copy with `--db` and an output path under `results/merged_a/` or `results/merged_b/` (and for the main database under `results/merged_current/`), build each folder's tables with `python -m teleownermap.paper_tables --db <copy> --results <folder> --out <folder>`, and compare them with `python -m teleownermap.merged_compare` (writes `results/merged_vs_current.md`).

The planted-structure test works on a clearly marked copy of the database, never the original:

```
python -m teleownermap.planted make-copy
python -m teleownermap.planted plant
python -m teleownermap.planted run
```

## 9. Troubleshooting

**"refused the request (HTTP 403); stopping" (or HTTP 429)**
The FCC or GLEIF server refused the download. The tool stops on purpose rather than disguising itself to get around a block. Wait a few hours (or a day) and try again. Files you already downloaded are kept, and editions you already have aren't downloaded again.

**"curl is not installed; see the setup guide"**
Install curl (step 1). FCC files are downloaded with curl.

**The computer slows to a crawl, or the command stops with an out-of-memory error**
Close other programs and run the step again with `--low-memory`, for example:

```
python -m teleownermap.ingest fcc --low-memory
```

**"Could not set lock on file ... Conflicting lock is held"**
Two commands are using the database at the same time. A command that changes the database (loading, matching) needs it to itself; commands that only read it (lookups, reports) can run side by side. Wait for the other command to finish (or close the other terminal), then try again. The same applies to `data/nanp_staging.duckdb`.

**"No module named teleownermap"**
The private environment isn't turned on. Go to the project folder and run `source .venv/bin/activate` (macOS/Linux) or `.venv\Scripts\Activate.ps1` (Windows).

**"no download of ... ; see ..." or "no GLEIF download; run without --no-download"**
You used `--no-download` before anything was downloaded. Run the same command without `--no-download`.

**"no RMD export under data/snapshots/rmd/<date>/" or "no CoCodeAssignment_Utilized_AllStates_Public.txt under data/snapshots/nanpa/<date>/"**
The RMD and NANPA files aren't downloaded automatically. Download them as in steps 5b and 5c and put them in a dated folder.

**Running out of disk space**
Check you have about 20 GB free. Old snapshots in `data/snapshots/` can be deleted if you don't need them, but keep the ones your results are based on.

## 10. Run with Docker (instead of steps 3–6)

If you have [Docker Desktop](https://www.docker.com/products/docker-desktop/) (macOS, Windows) or Docker Engine with Compose (Linux), you can skip installing Python and run everything in a container. Docker uses the same steps and order as steps 5–6, and the same `data` folder.

**Once, before the first run**, make three folders in the project folder:

```
mkdir -p data secrets docker-results
```

- `data` holds the downloads and the database, as in step 5.
- `secrets` holds your secret key (`secrets/hmac.key`, made on the first load; see step 4). It is kept out of `data` and out of git. Back it up.
- `docker-results` gets the matching models that step 6 writes, so a Docker run never changes the project's own `results` folder.

On Linux, if `id -u` doesn't print 1000, make a file named `.env` in the project folder so the files Docker writes belong to you:

```
echo "UID=$(id -u)" > .env
echo "GID=$(id -g)" >> .env
```

**1. Load the data (once, takes hours).** Put the RMD and NANPA files in their dated folders first if you want them (steps 5b and 5c); otherwise they're skipped with a message. Then:

```
docker compose run --rm setup
```

This downloads and loads FCC and GLEIF, loads RMD and NANP if their files are there, and runs entity matching (step 6). For a computer with about 4 GB of RAM, use `LOW_MEMORY=1 docker compose run --rm setup` instead. To see the steps without running them, use `SETUP_DRY_RUN=1 docker compose run --rm setup`.

**2. Start the app (each time):**

```
docker compose up
```

It prints a line like `Open http://localhost:8770/?token=...`. Open that link in your browser. The token changes each time the app starts, and every page needs it, so keep the link private. The app only answers on this computer (port 8770), and it reads the database without changing it. Press Ctrl+C to stop it.

To update the data later, stop the app and run step 1 again.
