"""Local certificate & evidence management.

- Captures only the relevant certificate element (element-level screenshot).
- Saves PNG images and matching JSON metadata locally.
- Organizes records by year / week / batch / session.
- Unique filenames + SHA-256 duplicate hashing.
- Maintains a local JSON certificate index.
- Optionally copies approved files to a local Google Drive sync folder.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CERT_ROOT = os.path.join(BASE_DIR, "certificates")
INDEX_PATH = os.path.join(CERT_ROOT, "_index.json")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def week_folder(when: datetime | None = None) -> tuple[str, str]:
    when = when or datetime.now()
    iso = when.isocalendar()
    return str(when.year), f"WEEK_{iso.week:02d}"


def unique_filename(stem: str, ext: str, folder: str) -> str:
    """Ensure a unique filename inside `folder`; never overwrite evidence."""
    os.makedirs(folder, exist_ok=True)
    candidate = f"{stem}{ext}"
    n = 1
    while os.path.exists(os.path.join(folder, candidate)):
        candidate = f"{stem}_{n}{ext}"
        n += 1
    return os.path.join(folder, candidate)


class EvidenceManager:
    """Saves captured certificates + metadata and keeps the local index."""

    def __init__(self, db, drive_folder: str = "", dedupe: bool = True):
        self.db = db
        self.drive_folder = drive_folder or ""
        self.dedupe = dedupe

    # ------------------------------------------------------------------
    @staticmethod
    def _rel(image_path: str) -> str:
        """relpath against BASE_DIR, tolerating another drive letter:
        certificates live on G: while the project lives on C:, and
        os.path.relpath raises ValueError across mounts."""
        try:
            return os.path.relpath(image_path, BASE_DIR)
        except ValueError:
            return image_path

    def save_certificate(self, session: dict, participant: dict | None,
                         image_bytes: bytes, width: int | None = None,
                         height: int | None = None,
                         stage_details: dict | None = None) -> dict:
        """Persist one certificate image (PNG only) to Google Drive only. No JSON metadata saved.
        Deduplicates by SHA256 - if same certificate exists, reuses existing file."""
        session_id = session["session_id"]
        batch_id = session.get("batch_id", "")
        when = datetime.now()
        year, week = week_folder(when)

        digest = sha256_bytes(image_bytes)
        duplicate = self.dedupe and self.db.certificate_exists(digest)
        # Force PNG only
        ext = ".png"

        safe_name = (participant or {}).get("full_name", session_id)
        safe_name = "".join(c if c.isalnum() else "_" for c in safe_name)
        # Certificate naming: certificate_id + name (no batch prefix, no hyphens)
        cert_id = digest[:12]  # Use first 12 chars of SHA256 as certificate ID
        stem = f"{cert_id}_{safe_name}"
        
        # Save directly to Google Drive folder only
        drive = self.drive_folder
        if not drive or not os.path.isdir(drive):
            # Fallback to local if no drive configured
            folder = os.path.join(CERT_ROOT, year, week, "certificates")
        else:
            folder = os.path.join(drive, "cerTIFIED", "certificates", year, week)
        os.makedirs(folder, exist_ok=True)
        
        # If duplicate, find existing file and reuse it
        if duplicate:
            existing = self.db.get_certificate_by_sha(digest)
            if existing and existing.get("image_path") and os.path.exists(existing["image_path"]):
                image_path = existing["image_path"]
                self.db.log(
                    f"Certificate duplicate - reusing existing: "
                    f"{self._rel(image_path)}",
                    session_id=session_id,
                )
                record = {
                    "session_id": session_id,
                    "participant_name": (participant or {}).get("full_name"),
                    "batch_id": batch_id,
                    "year": year,
                    "week": week,
                    "image_path": image_path,
                    "sha256": digest,
                    "image_width": width,
                    "image_height": height,
                    "captured_at": when.isoformat(timespec="seconds"),
                }
                self.db.update_session(session_id, certificate_path=image_path)
                self._update_index()
                record["duplicate"] = True
                return record
        
        # Not duplicate - save new file
        image_path = os.path.join(folder, f"{stem}{ext}")
        # Ensure unique filename (should not happen with SHA256 dedup, but safety)
        n = 1
        while os.path.exists(image_path):
            image_path = os.path.join(folder, f"{stem}_{n}{ext}")
            n += 1
        
        with open(image_path, "wb") as fh:
            fh.write(image_bytes)

        record = {
            "session_id": session_id,
            "participant_name": (participant or {}).get("full_name"),
            "batch_id": batch_id,
            "year": year,
            "week": week,
            "image_path": image_path,
            "sha256": digest,
            "image_width": width,
            "image_height": height,
            "captured_at": when.isoformat(timespec="seconds"),
        }
        if not duplicate:
            self.db.insert_certificate(record)
            self.db.update_session(session_id, certificate_path=image_path)
        else:
            existing = self.db.get_certificate_by_sha(digest)
            if existing and existing.get("image_path"):
                self.db.update_session(session_id,
                                       certificate_path=existing["image_path"])
        self._update_index()
        self.db.log(
            f"Certificate {'(duplicate) ' if duplicate else ''}saved: "
            f"{self._rel(image_path)}",
            session_id=session_id,
        )
        record["duplicate"] = duplicate
        return record

    # ------------------------------------------------------------------
    def save_screenshot(self, session_id: str, data: bytes,
                        tag: str = "diagnostic") -> str:
        """Save a diagnostic screenshot under QA/<year>/<week>/screenshots."""
        when = datetime.now()
        year, week = week_folder(when)
        folder = os.path.join(BASE_DIR, "QA", year, week, "screenshots")
        path = unique_filename(f"{session_id}_{tag}", ".png", folder)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def save_report(self, name: str, content: str) -> str:
        when = datetime.now()
        year, week = week_folder(when)
        folder = os.path.join(BASE_DIR, "QA", year, week, "reports")
        os.makedirs(folder, exist_ok=True)
        path = unique_filename(name, ".json", folder)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        return path

    # ------------------------------------------------------------------
    def _update_index(self) -> None:
        certs = self.db.list_certificates(limit=5000)
        index = {
            "updated_at": datetime.now().isoformat(timespec="seconds"),
            "count": len(certs),
            "certificates": certs,
        }
        os.makedirs(CERT_ROOT, exist_ok=True)
        tmp = INDEX_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(index, fh, indent=2)
        os.replace(tmp, INDEX_PATH)

    def browse(self) -> list[dict]:
        """List captured certificates for the dashboard gallery.
        Only returns certificates with existing files (local or Drive)."""
        all_certs = self.db.list_certificates(limit=500)
        valid = []
        for cert in all_certs:
            path = cert.get("image_path", "")
            if path and os.path.exists(path):
                valid.append(cert)
        return valid

    @staticmethod
    def open_image(path: str) -> bool:
        """Open an image with the default local viewer (Windows)."""
        try:
            os.startfile(path)  # noqa: S606 — Windows local viewer
            return True
        except (OSError, AttributeError):
            return False