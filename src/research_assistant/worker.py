"""Standalone Supabase ingestion worker.

Run as a separately supervised process with a server-only Supabase secret key:
    python -m research_assistant.worker
"""

import json
import logging
import socket
import time
from datetime import UTC, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode
from urllib.request import Request, urlopen

from research_assistant.config import get_settings
from research_assistant.embeddings import embed_text
from research_assistant.ingestion import chunk_text, extract_text
from research_assistant.supabase_repository import SupabaseRepository

logger = logging.getLogger("research_assistant.worker")


class IngestionWorker:
    """Claims queue rows atomically and processes them with a private server credential."""

    def __init__(self) -> None:
        settings = get_settings()
        if not settings.supabase_url or not (settings.supabase_secret_key or settings.supabase_service_role_key):
            raise RuntimeError(
                "SUPABASE_URL and SUPABASE_SECRET_KEY (or legacy SUPABASE_SERVICE_ROLE_KEY) are required for the worker"
            )
        self.base_url = settings.supabase_url.rstrip("/")
        self.key = settings.supabase_secret_key or settings.supabase_service_role_key
        self.use_bearer = not bool(settings.supabase_secret_key)
        self.worker_id = settings.worker_id or socket.gethostname()
        self.batch_size = max(1, min(settings.worker_batch_size, 10))
        self.lease_seconds = max(30, min(settings.worker_lease_seconds, 3600))

    def _request(self, method: str, path: str, payload: object | None = None) -> object:
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {
            "apikey": self.key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Prefer": "return=representation",
        }
        if self.use_bearer:
            headers["Authorization"] = f"Bearer {self.key}"
        request = Request(
            f"{self.base_url}/rest/v1/{path}",
            data=body,
            method=method,
            headers=headers,
        )
        try:
            with urlopen(request, timeout=45) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Worker database request failed ({exc.code}): {detail}") from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError("Worker database service is temporarily unavailable") from exc

    def _download(self, bucket: str, object_path: str) -> bytes:
        encoded_path = quote(unquote(object_path), safe="/")
        headers = {"apikey": self.key}
        if self.use_bearer:
            headers["Authorization"] = f"Bearer {self.key}"
        request = Request(
            f"{self.base_url}/storage/v1/object/{bucket}/{encoded_path}",
            headers=headers,
        )
        try:
            with urlopen(request, timeout=90) as response:
                return response.read()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Worker could not download source file ({exc.code}): {detail}") from exc
        except (URLError, TimeoutError) as exc:
            raise RuntimeError("Worker Storage service is temporarily unavailable") from exc

    def claim(self) -> list[dict]:
        rows = self._request(
            "POST",
            "rpc/claim_research_ingestion_jobs",
            {
                "p_worker_id": self.worker_id,
                "p_limit": self.batch_size,
                "p_lease_seconds": self.lease_seconds,
            },
        )
        return rows or []

    def _finish_failure(self, job: dict, message: str) -> None:
        attempts = int(job.get("attempts", 1))
        maximum = int(job.get("max_attempts", 3))
        retry = attempts < maximum
        delay = min(3600, 30 * (2 ** max(0, attempts - 1)))
        available_at = (datetime.now(UTC) + timedelta(seconds=delay)).isoformat()
        self._request(
            "PATCH",
            f"research_ingestion_jobs?id=eq.{job['id']}",
            {
                "status": "queued" if retry else "failed",
                "error_message": message[:1000],
                "available_at": available_at,
                "locked_at": None,
                "locked_by": None,
                "finished_at": None if retry else datetime.now(UTC).isoformat(),
            },
        )
        if job.get("document_id"):
            self._request(
                "PATCH",
                f"research_documents?id=eq.{job['document_id']}",
                {"status": "queued" if retry else "failed"},
            )
        self._request(
            "POST",
            "research_audit_events",
            {
                "workspace_id": job["workspace_id"],
                "actor_id": None,
                "event_type": "document.ingestion_retry_scheduled" if retry else "document.ingestion_failed",
                "resource_type": "document",
                "resource_id": job.get("document_id"),
                "details": {"job_id": job["id"], "attempt": attempts, "retry": retry},
            },
        )

    def process(self, job: dict) -> None:
        job_id = job["id"]
        document_id = job.get("document_id")
        if not document_id:
            raise RuntimeError("Ingestion job has no document_id")
        query = urlencode(
            {
                "select": "id,workspace_id,filename,storage_bucket,storage_path",
                "id": f"eq.{document_id}",
                "workspace_id": f"eq.{job['workspace_id']}",
                "limit": "1",
            }
        )
        documents = self._request("GET", f"research_documents?{query}")
        if not documents:
            raise RuntimeError("Ingestion document metadata is missing")
        document = documents[0]
        if not document.get("storage_bucket") or not document.get("storage_path"):
            raise RuntimeError("Ingestion document has no stored source object")
        self._request(
            "DELETE",
            "research_document_chunks?document_id=eq." + document_id + "&workspace_id=eq." + job["workspace_id"],
        )
        raw = self._download(document["storage_bucket"], document["storage_path"])
        text = extract_text(document["filename"], raw)
        if not text.strip():
            raise ValueError("Document is empty or contains no extractable text")
        settings = get_settings()
        chunks = chunk_text(text, settings.chunk_size, settings.chunk_overlap)
        rows = []
        for index, chunk in enumerate(chunks):
            if index and index % 10 == 0:
                self._request(
                    "PATCH",
                    "research_ingestion_jobs?id=eq." + job_id + "&locked_by=eq." + quote(self.worker_id),
                    {"locked_at": datetime.now(UTC).isoformat()},
                )
            row = {
                "document_id": document_id,
                "workspace_id": job["workspace_id"],
                "chunk_index": index,
                "content": chunk,
                "embedding_provider": settings.embedding_provider,
                "embedding_model": (
                    settings.openai_embedding_model
                    if settings.embedding_provider == "openai"
                    else settings.ollama_embedding_model
                    if settings.embedding_provider == "ollama"
                    else None
                ),
            }
            try:
                vector = embed_text(chunk)
            except (RuntimeError, ValueError):
                vector = None
            if vector:
                if len(vector) == 1536:
                    row["embedding_1536"] = SupabaseRepository._vector_literal(vector)
                elif len(vector) == 768:
                    row["embedding_768"] = SupabaseRepository._vector_literal(vector)
                else:
                    raise RuntimeError(f"Unsupported embedding dimension: {len(vector)}")
            rows.append(row)
        for offset in range(0, len(rows), 100):
            self._request("POST", "research_document_chunks", rows[offset : offset + 100])
        self._request(
            "PATCH",
            f"research_documents?id=eq.{document_id}",
            {"status": "ready"},
        )
        self._request(
            "PATCH",
            f"research_ingestion_jobs?id=eq.{job_id}",
            {
                "status": "completed",
                "error_message": None,
                "finished_at": datetime.now(UTC).isoformat(),
                "locked_at": None,
                "locked_by": None,
            },
        )
        self._request(
            "POST",
            "research_audit_events",
            {
                "workspace_id": job["workspace_id"],
                "actor_id": None,
                "event_type": "document.ingestion_completed",
                "resource_type": "document",
                "resource_id": document_id,
                "details": {"job_id": job_id, "chunks_created": len(rows)},
            },
        )
        logger.info("Completed ingestion job %s (%s chunks)", job_id, len(rows))

    def run_once(self) -> int:
        jobs = self.claim()
        for job in jobs:
            try:
                self.process(job)
            except Exception as exc:
                logger.exception("Ingestion job %s failed", job.get("id"))
                try:
                    self._finish_failure(job, str(exc))
                except Exception:
                    logger.exception("Could not persist failure state for job %s", job.get("id"))
        return len(jobs)

    def run_forever(self) -> None:
        settings = get_settings()
        poll_seconds = max(0.5, settings.worker_poll_seconds)
        logger.info("Worker %s started; polling every %.1fs", self.worker_id, poll_seconds)
        while True:
            claimed = self.run_once()
            if not claimed:
                time.sleep(poll_seconds)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    IngestionWorker().run_forever()


if __name__ == "__main__":
    main()
