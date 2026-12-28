#!/usr/bin/env python3
"""Restore a Neo4j Aura snapshot via the Aura API.

Credentials (create them in Aura Console > Account settings > API credentials),
put them in a .env file next to this script (see .env.example):
    AURA_CLIENT_ID=...
    AURA_CLIENT_SECRET=...
    AURA_INSTANCE_ID=...      # optional; can instead be passed as an argument

Usage:
    python restore_snapshot.py [INSTANCE_ID] --list [--date YYYY-MM-DD]
    python restore_snapshot.py [INSTANCE_ID] --latest
    python restore_snapshot.py [INSTANCE_ID] --snapshot-id SNAPSHOT_ID [--yes] [--no-wait]
    python restore_snapshot.py [INSTANCE_ID] --latest --clone [--name NEW_NAME]

WARNING: a normal restore OVERWRITES the current data in the instance with the snapshot.
With --clone the snapshot is restored into a NEW instance and the source is untouched.
"""
import argparse
import os
import sys
import time

import requests
from dotenv import load_dotenv

BASE_URL = "https://api.neo4j.io"
TIMEOUT = 30


def get_token(client_id: str, client_secret: str) -> str:
    resp = requests.post(
        f"{BASE_URL}/oauth/token",
        auth=(client_id, client_secret),
        data={"grant_type": "client_credentials"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


class Aura:
    def __init__(self, token: str):
        self.s = requests.Session()
        self.s.headers.update(
            {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        )

    def _req(self, method: str, path: str, **kw):
        resp = self.s.request(method, f"{BASE_URL}/v1{path}", timeout=TIMEOUT, **kw)
        if not resp.ok:
            sys.exit(f"API error {resp.status_code} on {method} {path}: {resp.text}")
        return resp.json() if resp.content else {}

    def instance(self, instance_id: str) -> dict:
        return self._req("GET", f"/instances/{instance_id}")["data"]

    def snapshots(self, instance_id: str, date: str | None = None) -> list[dict]:
        params = {"date": date} if date else None
        return self._req("GET", f"/instances/{instance_id}/snapshots", params=params)["data"]

    def restore(self, instance_id: str, snapshot_id: str) -> dict:
        return self._req("POST", f"/instances/{instance_id}/snapshots/{snapshot_id}/restore")

    def clone(self, source: dict, snapshot_id: str, name: str) -> dict:
        """Create a new instance from a snapshot, copying the source's configuration."""
        body = {"name": name, "source_instance_id": source["id"], "source_snapshot_id": snapshot_id}
        for key in ("version", "region", "memory", "type", "tenant_id", "cloud_provider"):
            if source.get(key):
                body[key] = source[key]
        return self._req("POST", "/instances", json=body)["data"]


def print_snapshots(snaps: list[dict]) -> None:
    if not snaps:
        print("No snapshots found.")
        return
    print(f"{'SNAPSHOT_ID':<40} {'TIMESTAMP':<28} {'TYPE':<10} STATUS")
    for sn in snaps:
        print(
            f"{sn.get('snapshot_id', ''):<40} {sn.get('timestamp', ''):<28} "
            f"{sn.get('profile', ''):<10} {sn.get('status', '')}"
        )


def wait_until_running(aura: Aura, instance_id: str, poll: int = 15, max_wait: int = 3600) -> None:
    start = time.time()
    # Give the API a moment to flip the status to "restoring".
    time.sleep(5)
    while time.time() - start < max_wait:
        status = aura.instance(instance_id).get("status")
        print(f"  instance status: {status}")
        if status == "running":
            return
        time.sleep(poll)
    sys.exit("Timed out waiting for the instance to return to 'running'.")


def main() -> None:
    # Load .env from the script's folder (real environment variables take precedence).
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("instance_id", nargs="?",
                    help="Aura instance ID (default: AURA_INSTANCE_ID from .env)")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true", help="list snapshots and exit")
    g.add_argument("--latest", action="store_true", help="restore the most recent completed snapshot")
    g.add_argument("--snapshot-id", help="restore this snapshot")
    ap.add_argument("--date", help="with --list/--latest: only snapshots from YYYY-MM-DD")
    ap.add_argument("--clone", action="store_true",
                    help="restore into a NEW instance instead of overwriting this one")
    ap.add_argument("--name", help="with --clone: name of the new instance (default: <source>-restored)")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    ap.add_argument("--no-wait", action="store_true", help="don't wait for the restore to finish")
    args = ap.parse_args()
    if args.name and not args.clone:
        ap.error("--name only makes sense with --clone")
    args.instance_id = args.instance_id or os.environ.get("AURA_INSTANCE_ID")
    if not args.instance_id:
        ap.error("instance_id not given and AURA_INSTANCE_ID is not set in .env")

    cid, secret = os.environ.get("AURA_CLIENT_ID"), os.environ.get("AURA_CLIENT_SECRET")
    if not cid or not secret:
        sys.exit("Set AURA_CLIENT_ID and AURA_CLIENT_SECRET environment variables.")

    aura = Aura(get_token(cid, secret))
    inst = aura.instance(args.instance_id)
    print(f"Instance: {inst.get('name')} ({args.instance_id}) status={inst.get('status')}")

    snaps = aura.snapshots(args.instance_id, args.date)
    if args.list:
        print_snapshots(snaps)
        return

    if args.latest:
        done = [s for s in snaps if s.get("status") == "Completed"]
        if not done:
            sys.exit("No completed snapshots found.")
        snap = max(done, key=lambda s: s["timestamp"])
    else:
        snap = next((s for s in snaps if s.get("snapshot_id") == args.snapshot_id), None)
        if snap is None:
            sys.exit(f"Snapshot {args.snapshot_id} not found for this instance "
                     "(try --list; use --date if it is not in the default window).")

    print(f"Snapshot: {snap['snapshot_id']} taken {snap.get('timestamp')} ({snap.get('profile')})")
    if args.clone:
        name = args.name or f"{inst.get('name', 'instance')}-restored"
        new = aura.clone(inst | {"id": args.instance_id}, snap["snapshot_id"], name)
        print(f"Clone requested: new instance '{name}' ({new.get('id')}).")
        print("Credentials are shown ONLY ONCE - store them now:")
        for k in ("connection_url", "username", "password"):
            print(f"  {k}: {new.get(k)}")
        if not args.no_wait:
            wait_until_running(aura, new["id"])
            print("New instance is running.")
        return

    if not args.yes:
        ans = input("This will OVERWRITE the instance's current data. Type 'restore' to continue: ")
        if ans.strip() != "restore":
            sys.exit("Aborted.")

    aura.restore(args.instance_id, snap["snapshot_id"])
    print("Restore requested.")
    if not args.no_wait:
        wait_until_running(aura, args.instance_id)
        print("Restore complete; instance is running.")


if __name__ == "__main__":
    main()
