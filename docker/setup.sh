#!/bin/sh
# One-time setup inside Docker (`docker compose run --rm setup`): the same steps and order as
# SETUP.md steps 5-6. FCC and GLEIF are downloaded; RMD and NANP are loaded only if you have
# already put their hand-downloaded files in data/snapshots/. SETUP_DRY_RUN=1 only prints
# the steps. LOW_MEMORY=1 passes --low-memory (about 4 GB of RAM).
set -eu
cd /app

run() {
    echo "+ $*"
    if [ -z "${SETUP_DRY_RUN:-}" ]; then
        "$@"
    fi
}

for d in data results /secrets; do
    if [ ! -w "$d" ]; then
        echo "Can't write to $d inside the container."
        echo "Create the folders yourself before the first run (see SETUP.md):"
        echo "    mkdir -p data secrets docker-results"
        exit 1
    fi
done

lm=""
if [ -n "${LOW_MEMORY:-}" ]; then
    lm="--low-memory"
fi

# shellcheck disable=SC2086  # $lm is empty or one flag
run python -m teleownermap.ingest fcc $lm
# shellcheck disable=SC2086
run python -m teleownermap.ingest gleif $lm

if ls data/snapshots/rmd/*/*.csv >/dev/null 2>&1; then
    run python -m teleownermap.ingest rmd
else
    echo "Skipping RMD: no CSV under data/snapshots/rmd/<date>/ (SETUP.md step 5b)."
fi

nanp=0
if ls data/snapshots/nanpa/*/CoCodeAssignment_Utilized_AllStates_Public.txt >/dev/null 2>&1; then
    run python -m teleownermap.ingest nanp
    nanp=1
else
    echo "Skipping NANP: no CoCodeAssignment_Utilized_AllStates_Public.txt under" \
         "data/snapshots/nanpa/<date>/ (SETUP.md step 5c)."
fi

run python -m teleownermap.matching run
if [ "$nanp" = 1 ]; then
    run python -m teleownermap.matching.nanp run
fi

echo "Setup done. Start the app with: docker compose up"
