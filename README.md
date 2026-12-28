# Restore a Neo4j Aura snapshot

`restore_snapshot.py` uses the [Neo4j Aura API](https://neo4j.com/docs/aura/platform/api/specification/) to:

- list the snapshots of an instance,
- **restore** a snapshot over the same instance (overwrites its data), or
- **clone** a snapshot into a **new** instance (`--clone`), leaving the source untouched.

## Setup

1. Create API credentials in Aura Console: *Account settings > API credentials*.
2. Install dependencies:
   ```bash
   python3 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
3. Create your `.env` file:
   ```bash
   cp .env.example .env
   ```
   ```
   AURA_CLIENT_ID=your-client-id
   AURA_CLIENT_SECRET=your-client-secret
   AURA_INSTANCE_ID=your-instance-id
   ```
   `.env` is git-ignored. Variables already set in your shell take precedence over `.env`.

## Usage

```
restore_snapshot.py [INSTANCE_ID] (--list | --latest | --snapshot-id ID)
                    [--date YYYY-MM-DD] [--clone [--name NAME]] [--yes] [--no-wait]
```

`INSTANCE_ID` is optional; it defaults to `AURA_INSTANCE_ID` from `.env`.

| Option | Description |
|---|---|
| `--list` | List snapshots and exit. |
| `--latest` | Use the most recent completed snapshot. |
| `--snapshot-id ID` | Use a specific snapshot. |
| `--date YYYY-MM-DD` | Only consider snapshots from that day (with `--list`, `--latest`, or `--snapshot-id` for older snapshots). |
| `--clone` | Restore into a new instance instead of overwriting. |
| `--name NAME` | Name of the new instance (only with `--clone`; default `<source name>-restored`). |
| `--yes` | Skip the overwrite confirmation prompt. |
| `--no-wait` | Return right after the request instead of waiting for the instance to be `running`. |

### Examples

```bash
# See what is available
.venv/bin/python restore_snapshot.py --list
.venv/bin/python restore_snapshot.py --list --date 2026-12-20

# Overwrite the instance with the latest snapshot (asks you to type "restore")
.venv/bin/python restore_snapshot.py --latest

# Overwrite with a specific snapshot, non-interactively
.venv/bin/python restore_snapshot.py --snapshot-id <SNAPSHOT_ID> --yes

# Restore into a new instance
.venv/bin/python restore_snapshot.py --latest --clone --name my-restored-db

# Use a different instance than the one in .env
.venv/bin/python restore_snapshot.py <OTHER_INSTANCE_ID> --list
```

## Notes

- **In-place restore overwrites all current data** in the instance. Use `--clone` if you want to inspect the snapshot first or keep the current data.
- **Clone credentials are shown only once.** The new instance's connection URL, username and password are printed right after the request; save them immediately.
- A clone copies the source instance's version, region, memory, type, tenant and cloud provider, and creates a new (billable) instance. Aura plan limits apply.
- Restores and clones can take several minutes. The script polls every 15 seconds for up to an hour.
- API errors are printed with the HTTP status and response body, and the script exits non-zero.
