"""CLI برای صف، زمان‌بندی و اجرای Worker."""

from __future__ import annotations

import argparse
import asyncio
import os
import socket
import sys
from datetime import datetime, timezone

from myd_bizdata.adapters.osm import OpenStreetMapAdapter, build_osm_source
from .repository import IngestionRepository
from .worker import IngestionWorker


def configured_adapters() -> dict[str, object]:
    endpoint = os.getenv("MYD_OSM_ENDPOINT")
    if not endpoint:
        return {}
    required = ("MYD_OSM_SOUTH", "MYD_OSM_WEST", "MYD_OSM_NORTH",
                "MYD_OSM_EAST", "MYD_OSM_CITY")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise SystemExit("تنظیمات ناقص OSM: " + ", ".join(missing))
    return {
        "openstreetmap.overpass": OpenStreetMapAdapter(
            endpoint=endpoint,
            south=float(os.environ["MYD_OSM_SOUTH"]),
            west=float(os.environ["MYD_OSM_WEST"]),
            north=float(os.environ["MYD_OSM_NORTH"]),
            east=float(os.environ["MYD_OSM_EAST"]),
            city=os.environ["MYD_OSM_CITY"],
            country_code=os.getenv("MYD_OSM_COUNTRY_CODE", "IR"),
            timeout_seconds=int(os.getenv("MYD_OSM_TIMEOUT_SECONDS", "45")),
            max_elements=int(os.getenv("MYD_OSM_MAX_ELEMENTS", "5000")),
        )
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="مدیریت صف و Worker در MYD BizData")
    sub = parser.add_subparsers(dest="command", required=True)

    enqueue = sub.add_parser("enqueue", help="ثبت یک اجرای فوری")
    enqueue.add_argument("source_id")
    enqueue.add_argument("--max-attempts", type=int, default=3)

    schedule = sub.add_parser("schedule", help="ثبت یا به‌روزرسانی زمان‌بندی منبع")
    schedule.add_argument("source_id")
    schedule.add_argument("--every-seconds", type=int, required=True)
    schedule.add_argument("--disabled", action="store_true")

    register_osm = sub.add_parser("register-osm", help="ثبت OSM به‌صورت غیرفعال تا زمان بازبینی")
    register_osm.add_argument("--endpoint", required=True)
    register_osm.add_argument("--policy-url", required=True)

    worker_parser = sub.add_parser("worker", help="اجرای Worker")
    worker_parser.add_argument("--once", action="store_true")
    worker_parser.add_argument("--poll-interval", type=float, default=5.0)
    worker_parser.add_argument("--lease-seconds", type=int, default=300)
    worker_parser.add_argument("--worker-id", default=f"{socket.gethostname()}-{os.getpid()}")
    worker_parser.add_argument("--min-request-interval", type=float, default=1.0)

    status = sub.add_parser("status", help="نمایش وضعیت منابع و اجراها")
    status.add_argument("--limit", type=int, default=25)

    args = parser.parse_args()
    repository = IngestionRepository()

    if args.command == "register-osm":
        source = build_osm_source(
            endpoint=args.endpoint, endpoint_policy_url=args.policy_url,
            reviewed_at=None, enabled=False,
        )
        repository.register_source(source)
        print(f"منبع {source.source_id} ثبت شد؛ تا زمان بازبینی مجوز غیرفعال می‌ماند.")
    elif args.command == "enqueue":
        job_id = repository.enqueue(args.source_id, max_attempts=args.max_attempts)
        print(f"job_id={job_id}")
    elif args.command == "schedule":
        schedule_id = repository.schedule_source(
            args.source_id, interval_seconds=args.every_seconds,
            enabled=not args.disabled,
        )
        print(f"schedule_id={schedule_id}")
    elif args.command == "status":
        import json
        print(json.dumps(repository.operational_status(limit=args.limit),
                         ensure_ascii=False, default=str, indent=2))
    elif args.command == "worker":
        adapters = configured_adapters()
        worker = IngestionWorker(
            repository, adapters, worker_id=args.worker_id,
            min_interval_seconds=args.min_request_interval,
            lease_seconds=args.lease_seconds,
        )
        if args.once:
            processed = asyncio.run(worker.run_once())
            print("processed" if processed else "idle")
        else:
            asyncio.run(worker.run_forever(poll_interval_seconds=args.poll_interval))


if __name__ == "__main__":
    main()
