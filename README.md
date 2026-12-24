# dsh-superagent-test
Test repository for dsh-superagent

## Status

This repository is used to test dsh-superagent.

## FX conversion

`fx.py` converts an amount to CNY using the daily reference rates in
`data/rates.json`.

```sh
python3 fx.py 100 USD
python3 fx.py 100 USD --at 2026-12-22T12:00:00+08:00
python3 fx.py 100 USD --at 2026-12-22T12:00:00+08:00 --json
python3 -m unittest discover -s tests -v
```

Each key under `rates` is a rate date on the rate feed's calendar. The
`rate_timezone` field says which timezone defines that date; the bundled data
is UTC, where the day rolls at 00:00 UTC. The requested instant is converted
to that timezone before its date is looked up, so the server's local date is
never used for rate selection.

`--at` is an ISO-8601 timestamp. Without it the script uses the current server
wall-clock time. `--data` selects another rate table.
