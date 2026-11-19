# Setup guide

**Draft.** The web app and the one-command Docker setup are **not built yet**. For now, teleownermap runs as commands you type in a terminal. This guide walks through that, step by step.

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

This downloads the newest FCC and GLEIF bulk files and loads them into a local database (`data/teleownermap.duckdb`). Load FCC first, then GLEIF:

```
python -m teleownermap.ingest fcc
python -m teleownermap.ingest gleif
```

How long it takes, measured on our test machine (download time not included):

| Step | Time | Peak memory |
|---|---|---|
| FCC | about 13 minutes | about 2.6 GB |
| GLEIF | about 7 minutes | about 1.5 GB |

Each step prints a line per file as it finishes. Leave the terminal open until it's done.

Options:

- `--low-memory` — for computers with about 4 GB of RAM. Slower, but uses less memory. Example: `python -m teleownermap.ingest fcc --low-memory`
- `--no-download` — skip downloading and load the newest files you already downloaded. Use this to rebuild the database.
- `--db PATH` — use a different database file (default: `data/teleownermap.duckdb`).
- `--data-dir PATH` — use a different data folder (default: `data`).

Every download is kept unchanged in `data/snapshots/<source>/<date>/`, with a small record of where it came from and its fingerprint, so you can always check results against the exact files used.

To only download (without loading), you can run `python -m teleownermap.ingest.download fcc` or `... gleif`.

## 6. Run entity matching

After both FCC and GLEIF are loaded, find records that may be the same company or person:

```
python -m teleownermap.matching run
```

This took about 2 minutes and 1.7 GB of memory on our test machine. It saves the matches in the database and the matching models in `results/`.

Options:

- `--only org_fcc org_gleif person_fcc` — run only some of the three matching jobs: FCC companies and government bodies with each other (`org_fcc`), the same with GLEIF (`org_gleif`), FCC people with each other (`person_fcc`). Default: all three.
- `--db PATH` — use a different database file.

The same command has other parts used for checking match quality (`sample`, `label`, `label --review`, `evaluate`) and for timing evidence (`timing`). Run `python -m teleownermap.matching --help` to see them.

## 7. Run the development-case report

This checks the hand-built example cases in `ground_truth/` and writes their results to `results/dev_cases.md`:

```
python -m teleownermap.ground_truth
```

It doesn't need the downloaded data and finishes quickly. Open `results/dev_cases.md` in any text editor to read it.

## 8. Troubleshooting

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
Two commands are using the database at the same time. Only one command can use `data/teleownermap.duckdb` at once. Wait for the other command to finish (or close the other terminal), then try again.

**"No module named teleownermap"**
The private environment isn't turned on. Go to the project folder and run `source .venv/bin/activate` (macOS/Linux) or `.venv\Scripts\Activate.ps1` (Windows).

**"no download of ... ; see ..." or "no GLEIF download; run without --no-download"**
You used `--no-download` before anything was downloaded. Run the same command without `--no-download`.

**Running out of disk space**
Check you have about 20 GB free. Old snapshots in `data/snapshots/` can be deleted if you don't need them, but keep the ones your results are based on.
