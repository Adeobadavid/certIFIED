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
    def save_certificate(self, session: dict, participant: dict | None,
                         image_bytes: bytes, width: int | None = None,
                         height: int | None = None,
                         stage_details: dict | None = None) -> dict:
        """Persist one certificate image (PNG or PDF) + JSON metadata."""
        session_id = session["session_id"]
        batch_id = session.get("batch_id", "")
        when = datetime.now()
        year, week = week_folder(when)

        digest = sha256_bytes(image_bytes)
        duplicate = self.dedupe and self.db.certificate_exists(digest)
        is_pdf = image_bytes[:5] == b"%PDF-"
        ext = ".pdf" if is_pdf else ".png"

        safe_name = (participant or {}).get("full_name", session_id)
        safe_name = "".join(c if c.isalnum() else "_" for c in safe_name)
        stem = f"{batch_id}_{session_id.split('-')[-1]}_{safe_name}"
        folder = os.path.join(CERT_ROOT, year, week, "certificates")
        image_path = unique_filename(stem, ext, folder)
        with open(image_path, "wb") as fh:
            fh.write(image_bytes)

        meta = {
            "session_id": session_id,
            "batch_id": batch_id,
            "participant_name": (participant or {}).get("full_name"),
            "participant_email": (participant or {}).get("email"),
            "date": when.strftime("%Y-%m-%d"),
            "time": when.strftime("%H:%M:%S"),
            "datetime": when.isoformat(timespec="seconds"),
            "year": year,
            "week": week,
            "kind": "pdf" if is_pdf else "png",
            "image_file": os.path.basename(image_path),
            "image_width": width,
            "image_height": height,
            "sha256": digest,
            "duplicate_of_existing": duplicate,
            "stage_details": stage_details or {},
        }
        metadata_path = unique_filename(stem, ".json", folder)
        with open(metadata_path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, indent=2)

        record = {
            "session_id": session_id,
            "participant_name": meta["participant_name"],
            "batch_id": batch_id,
            "year": year,
            "week": week,
            "image_path": image_path,
            "metadata_path": metadata_path,
            "sha256": digest,
            "image_width": width,
            "image_height": height,
            "captured_at": meta["datetime"],
        }
        if not duplicate:
            self.db.insert_certificate(record)
            self.db.update_session(session_id, certificate_path=image_path)
            self._copy_to_drive(image_path, metadata_path)
        else:
            existing = self.db.get_certificate_by_sha(digest)
            if existing and existing.get("image_path"):
                self.db.update_session(session_id,
                                       certificate_path=existing["image_path"])
        self._update_index()
        self.db.log(
            f"Certificate {'(duplicate) ' if duplicate else ''}saved: "
            f"{os.path.relpath(image_path, BASE_DIR)}",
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
    def _copy_to_drive(self, image_path: str, metadata_path: str) -> None:
        """Copy approved files to the local Google Drive sync folder, if any."""
        drive = self.drive_folder
        if not drive or not os.path.isdir(drive):
            return
        try:
            cert_rel = os.path.relpath(image_path, CERT_ROOT)
            dest = os.path.join(drive, "cerTIFIED", "certificates",
                                os.path.dirname(cert_rel))
            os.makedirs(dest, exist_ok=True)
            shutil.copy2(image_path, os.path.join(dest,
                                                  os.path.basename(image_path)))
            shutil.copy2(metadata_path, os.path.join(dest,
                                                     os.path.basename(metadata_path)))
        except OSError:
            pass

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
        """List captured certificates for the dashboard gallery."""
        return self.db.list_certificates(limit=500)

    @staticmethod
    def open_image(path: str) -> bool:
        """Open an image with the default local viewer (Windows)."""
        try:
            os.startfile(path)  # noqa: S606 — Windows local viewer
            return True
        except (OSError, AttributeError):
            return False