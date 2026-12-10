"""Read-only club API smoke checks. Requires CLUB_BASE_URL and a customer access token."""
from __future__ import annotations
import os
import sys
import httpx


def main() -> int:
    base = os.environ.get("CLUB_BASE_URL", "").strip().rstrip("/")
    token = os.environ.get("CLUB_ACCESS_TOKEN", "").strip()
    if not base or not token:
        print("Set CLUB_BASE_URL and CLUB_ACCESS_TOKEN before running the club smoke checks.", file=sys.stderr)
        return 2
    try:
        with httpx.Client(base_url=base, timeout=8.0, follow_redirects=False) as client:
            health = client.get("/health")
            health.raise_for_status()
            print("PASS /health")
            status = client.get("/status")
            status.raise_for_status()
            if not status.json().get("enabled"):
                print("FAIL club feature disabled", file=sys.stderr)
                return 1
            print("PASS /status")
            missions = client.get("/club/missions", headers={"Authorization": f"Bearer {token}"})
            missions.raise_for_status()
            if not isinstance(missions.json(), list):
                print("FAIL missions response shape", file=sys.stderr)
                return 1
            print(f"PASS /club/missions ({len(missions.json())} active missions)")
            admin_token = os.environ.get("CLUB_ADMIN_TOKEN", "").strip()
            if admin_token:
                monitor = client.get("/admin/club/missions/status", headers={"Authorization": f"Bearer {admin_token}"})
                monitor.raise_for_status()
                print("PASS /admin/club/missions/status")
        return 0
    except Exception as exc:
        print(f"FAIL smoke request: {type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
