"""Reset the workspace to the demo data (for a video take or the public demo).

    ../../venv/Scripts/python -m app.demo --yes      (from services/api)

Deletes every document, case, decision, activity entry and stored file, then
loads the sample sets in data/samples/seed/, reads and matches them right here,
and makes a few review decisions as the demo user (DEMO_USER_ID/DEMO_USER_NAME).
AI answers come from the cache, so a reset costs no AI calls after the first time.
Stop the background worker while this runs.
"""

import argparse
import sys

from sqlalchemy import func, select

from app.config import settings
from app.db import SessionLocal
from app.models import Job, JobStatus
from app.services.audit import Actor
from app.services.demo import (
    make_demo_decisions,
    pending_cases,
    sample_files,
    seed_sets,
    wipe_workspace,
)
from app.services.uploads import create_batch_from_uploads
from app.storage import get_storage
from app.worker import process_next_job

# Who the seeded uploads are recorded as (not n8n: a script loads them).
SEED_ACTOR = Actor("Demo data")


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset the workspace to demo data.")
    parser.add_argument(
        "--yes", action="store_true", help="really delete everything first"
    )
    if not parser.parse_args().yes:
        print("This deletes ALL documents, cases and activity. Run with --yes.")
        return 1

    settings.n8n_webhook_url = ""  # no alerts or Sheets rows for demo data
    storage = get_storage()

    with SessionLocal() as session:
        wipe_workspace(session, storage)
        session.commit()
        print("Workspace emptied (the AI cache is kept).")
        for folder in seed_sets():
            files = sample_files(folder)
            create_batch_from_uploads(
                session,
                storage,
                files,
                f"Demo data: {', '.join(file.filename for file in files)}",
                settings.max_upload_mb,
                uploaded_by=SEED_ACTOR,
            )
        print(f"Loaded {len(seed_sets())} document sets.")

    jobs = 0
    while True:
        with SessionLocal() as session:
            if process_next_job(session, storage) is None:
                break
        jobs += 1
        if jobs % 10 == 0:
            print(f"  {jobs} jobs done...")
    print(f"Read and matched ({jobs} jobs).")
    with SessionLocal() as session:
        waiting = session.scalar(
            select(func.count(Job.id)).where(Job.status == JobStatus.QUEUED)
        )
    if waiting:
        print(f"{waiting} job(s) will be retried later: start the worker to finish.")

    reviewer = Actor(settings.demo_user_name, settings.demo_user_id)
    with SessionLocal() as session:
        counts = make_demo_decisions(session, pending_cases(session), reviewer)
        session.commit()
    print(
        f"Decisions as {reviewer.name}: "
        + ", ".join(f"{count} {what}" for what, count in counts.items())
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
