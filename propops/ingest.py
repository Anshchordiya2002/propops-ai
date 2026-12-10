"""CLI: ingest a JSON file of enquiries, triage them, print what a human must see.

    python -m propops.ingest data/enquiries.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from propops.config import get_settings
from propops.db import SessionLocal, init_db
from propops.schemas import EnquiryIn
from propops.services import receptionist


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)

    init_db()
    settings = get_settings()
    payloads = [EnquiryIn.model_validate(row) for row in json.loads(args.path.read_text())]

    new_count = dup_count = 0
    with SessionLocal() as session:
        for payload in payloads:
            enquiry, created = receptionist.ingest(session, payload)
            if created:
                receptionist.triage_enquiry(session, enquiry, settings)
                new_count += 1
            else:
                dup_count += 1

        rows = session.query(type(enquiry)).all()  # noqa: F821 - enquiry bound above
        print(f"\n{'ID':<4}{'URGENCY':<12}{'CATEGORY':<15}{'CONF':<7}{'REVIEW':<8}SUBJECT")
        print("-" * 86)
        for e in rows:
            print(
                f"{e.id:<4}{(e.urgency or '-'):<12}{(e.category or '-'):<15}"
                f"{(e.confidence or 0):<7.2f}{('YES' if receptionist.needs_review(e, settings) else '-'):<8}"
                f"{e.subject[:34]}"
            )

        pending = receptionist.queue(session, settings)
        emergencies = [e for e in rows if e.urgency == "emergency"]
        print(
            f"\n{len(rows)} enquiries · {new_count} newly ingested · {dup_count} duplicates skipped"
        )
        print(f"{len(emergencies)} emergencies · {len(pending)} awaiting human review")
        print(f"provider: {receptionist.llm_calls(session, 1)[0].provider if receptionist.llm_calls(session, 1) else 'n/a'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
