"""Stores job applications in a small SQLite database. No AI in this file."""

import sqlite3
from datetime import date

STATUSES = ("applied", "interview", "offer", "rejected", "withdrawn")


class TrackerError(Exception):
    """A problem the agent can read and explain, such as an unknown company."""


class Tracker:
    def __init__(self, path: str = "applications.db", today=date.today):
        self.today = today
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY,
                company TEXT NOT NULL,
                role TEXT NOT NULL,
                status TEXT NOT NULL,
                applied_on TEXT NOT NULL,
                updated_on TEXT NOT NULL,
                UNIQUE (company COLLATE NOCASE, role COLLATE NOCASE)
            )"""
        )

    def close(self):
        self.db.close()

    def add(self, company: str, role: str, applied_on: str | None = None) -> dict:
        company, role = company.strip(), role.strip()
        if not company or not role:
            raise TrackerError("Both a company and a role are needed.")
        today = self.today()
        try:
            applied = date.fromisoformat(applied_on) if applied_on else today
        except ValueError:
            raise TrackerError("The date must look like 2026-12-31.") from None
        if applied > today:
            raise TrackerError("The date is in the future.")
        try:
            with self.db:
                self.db.execute(
                    "INSERT INTO applications (company, role, status, applied_on, updated_on)"
                    " VALUES (?, ?, 'applied', ?, ?)",
                    (company, role, applied.isoformat(), applied.isoformat()),
                )
        except sqlite3.IntegrityError:
            raise TrackerError(f"{role} at {company} is already in the list.") from None
        return self._one(company, role)

    def list(self, status: str | None = None) -> list[dict]:
        rows = self.db.execute(
            "SELECT * FROM applications WHERE ? IS NULL OR status = ? ORDER BY applied_on, id",
            (status, status),
        )
        return [self._row(r) for r in rows]

    def set_status(self, company: str, status: str, role: str | None = None) -> dict:
        if status not in STATUSES:
            raise TrackerError(f"Status must be one of: {', '.join(STATUSES)}.")
        found = self._one(company, role)
        with self.db:
            self.db.execute(
                "UPDATE applications SET status = ?, updated_on = ? WHERE id = ?",
                (status, self.today().isoformat(), found["id"]),
            )
        return self._one(found["company"], found["role"])

    def follow_ups(self, days: int = 7) -> list[dict]:
        """Applications still waiting for a reply after this many days."""
        return [a for a in self.list("applied") if a["days_since_update"] >= days]

    def _one(self, company: str, role: str | None) -> dict:
        rows = self.db.execute(
            "SELECT * FROM applications WHERE company = ? COLLATE NOCASE"
            " AND (? IS NULL OR role = ? COLLATE NOCASE)",
            (company.strip(), role, role),
        ).fetchall()
        if not rows:
            raise TrackerError(f"No application found for {company}.")
        if len(rows) > 1:
            roles = ", ".join(r["role"] for r in rows)
            raise TrackerError(f"{company} has more than one application ({roles}). Say which role.")
        return self._row(rows[0])

    def _row(self, row) -> dict:
        waited = self.today() - date.fromisoformat(row["updated_on"])
        return {**dict(row), "days_since_update": waited.days}
