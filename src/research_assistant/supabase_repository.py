import hashlib
import json
import mimetypes
import uuid
from datetime import UTC, datetime
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from research_assistant.config import get_settings
from research_assistant.embeddings import embed_text
from research_assistant.models import Source


class SupabaseRepository:
    """Small PostgREST repository using the caller's JWT so database RLS remains authoritative."""

    def __init__(self, access_token: str, user_id: str, selected_workspace_id: str | None = None):
        settings = get_settings()
        if not settings.supabase_url or not settings.supabase_publishable_key:
            raise RuntimeError("SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY are required")
        if not access_token:
            raise RuntimeError("A verified Supabase access token is required")
        self.base_url = settings.supabase_url.rstrip("/")
        self.api_key = settings.supabase_publishable_key
        self.access_token = access_token
        self.user_id = user_id
        self._selected_workspace_id = selected_workspace_id
        self._workspace_id: str | None = None

    def _request(self, method: str, path: str, payload: object | None = None) -> object:
        url = f"{self.base_url}/rest/v1/{path}"
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        request = Request(
            url,
            data=body,
            method=method,
            headers={
                "apikey": self.api_key,
                "Authorization": f"Bearer {self.access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Prefer": "return=representation",
            },
        )
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Supabase database request failed ({exc.code}): {detail}") from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError("Supabase database is temporarily unavailable") from exc

    def _storage_request(
        self,
        method: str,
        path: str,
        raw: bytes | None = None,
        media_type: str = "application/octet-stream",
    ) -> object:
        url = f"{self.base_url}/storage/v1/{path}"
        request = Request(
            url,
            data=raw,
            method=method,
            headers={
                "apikey": self.api_key,
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": media_type,
                "x-upsert": "true",
            },
        )
        try:
            with urlopen(request, timeout=60) as response:
                raw_response = response.read()
                return json.loads(raw_response.decode("utf-8")) if raw_response else None
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Supabase Storage request failed ({exc.code}): {detail}") from exc
        except (URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise RuntimeError("Supabase Storage is temporarily unavailable") from exc

    def _delete_storage_object(self, object_path: str) -> None:
        payload = json.dumps({"prefixes": [object_path]}).encode("utf-8")
        request = Request(
            f"{self.base_url}/storage/v1/object/research-documents",
            data=payload,
            method="DELETE",
            headers={
                "apikey": self.api_key,
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=30):
                return
        except (HTTPError, URLError, TimeoutError):
            return

    def list_workspaces(self) -> list[dict]:
        query = urlencode({
            "select": "workspace_id,role,created_at",
            "order": "created_at.asc",
        })
        memberships = self._request("GET", f"research_workspace_members?{query}")
        workspace_ids = [item["workspace_id"] for item in memberships]
        if not workspace_ids:
            self.workspace_id()
            return self.list_workspaces()
        ids = ",".join(workspace_ids)
        workspaces = self._request(
            "GET",
            "research_workspaces?" + urlencode({
                "select": "id,name,owner_id,created_at",
                "id": f"in.({ids})",
                "order": "created_at.asc",
            }),
        )
        roles = {item["workspace_id"]: item["role"] for item in memberships}
        return [{**item, "role": roles.get(item["id"], "member")} for item in workspaces]

    def workspace_id(self) -> str:
        if self._workspace_id:
            return self._workspace_id
        if self._selected_workspace_id:
            try:
                uuid.UUID(self._selected_workspace_id)
            except (TypeError, ValueError, AttributeError) as exc:
                raise PermissionError("The selected workspace ID is invalid") from exc
            query = urlencode({
                "select": "workspace_id",
                "workspace_id": f"eq.{self._selected_workspace_id}",
                "user_id": f"eq.{self.user_id}",
                "limit": "1",
            })
            membership = self._request("GET", f"research_workspace_members?{query}")
            if not membership:
                raise PermissionError("You are not a member of the selected workspace")
            self._workspace_id = self._selected_workspace_id
            return self._workspace_id
        query = urlencode({"select": "workspace_id", "order": "created_at.asc", "limit": "1"})
        memberships = self._request("GET", f"research_workspace_members?{query}")
        if memberships:
            self._workspace_id = memberships[0]["workspace_id"]
            return self._workspace_id

        owner_query = urlencode(
            {"select": "id", "owner_id": f"eq.{self.user_id}", "order": "created_at.asc", "limit": "1"}
        )
        owned = self._request("GET", f"research_workspaces?{owner_query}")
        if owned:
            workspace_id = owned[0]["id"]
        else:
            created = self._request("POST", "research_workspaces?select=id", {"name": "My Research Workspace"})
            workspace_id = created[0]["id"]
        self._request(
            "POST",
            "research_workspace_members",
            {"workspace_id": workspace_id, "user_id": self.user_id, "role": "owner"},
        )
        self._workspace_id = workspace_id
        return workspace_id

    @staticmethod
    def _vector_literal(vector: list[float]) -> str:
        return "[" + ",".join(format(value, ".9g") for value in vector) + "]"

    def enqueue_document(
        self, filename: str, raw_bytes: bytes, media_type: str | None = None
    ) -> tuple[str, int]:
        """Persist original bytes and enqueue all extraction, chunking, and embedding work."""
        workspace_id = self.workspace_id()
        digest = hashlib.sha256(raw_bytes).hexdigest()
        query = urlencode(
            {
                "select": "id,status",
                "workspace_id": f"eq.{workspace_id}",
                "content_hash": f"eq.{digest}",
                "limit": "1",
            }
        )
        existing = self._request("GET", f"research_documents?{query}")
        if existing and existing[0].get("status") != "failed":
            return existing[0]["id"], 0

        document_id = existing[0]["id"] if existing else str(uuid.uuid4())
        object_path = f"{workspace_id}/{document_id}/{quote(filename, safe='')}"
        media_type = media_type or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        document_payload = {
            "id": document_id,
            "workspace_id": workspace_id,
            "created_by": self.user_id,
            "filename": filename,
            "content_hash": digest,
            "media_type": media_type,
            "byte_size": len(raw_bytes),
            "storage_bucket": "research-documents",
            "storage_path": object_path,
            "status": "queued",
        }
        if existing:
            self._request(
                "DELETE",
                f"research_document_chunks?document_id=eq.{document_id}&workspace_id=eq.{workspace_id}",
            )
            self._delete_storage_object(object_path)
            self._request("PATCH", f"research_documents?id=eq.{document_id}", document_payload)
        else:
            self._request("POST", "research_documents", document_payload)

        jobs = self._request(
            "POST",
            "research_ingestion_jobs?select=id",
            {
                "workspace_id": workspace_id,
                "document_id": document_id,
                "created_by": self.user_id,
                "status": "queued",
            },
        )
        job_id = jobs[0]["id"]
        try:
            self._storage_request(
                "POST", f"object/research-documents/{object_path}", raw_bytes, media_type
            )
            self.record_audit_event(
                "document.ingestion_queued",
                "document",
                document_id,
                {"filename": filename, "job_id": job_id, "byte_size": len(raw_bytes)},
            )
        except Exception as exc:
            self._request(
                "PATCH",
                f"research_ingestion_jobs?id=eq.{job_id}",
                {
                    "status": "failed",
                    "error_message": str(exc)[:1000],
                    "finished_at": datetime.now(UTC).isoformat(),
                },
            )
            self._request(
                "PATCH", f"research_documents?id=eq.{document_id}", {"status": "failed"}
            )
            raise
        return document_id, 0

    def list_documents(self) -> list[dict]:
        workspace_id = self.workspace_id()
        query = urlencode(
            {
                "select": "id,filename,created_at,status,byte_size,media_type,storage_bucket,storage_path",
                "workspace_id": f"eq.{workspace_id}",
                "order": "created_at.desc",
            }
        )
        documents = self._request("GET", f"research_documents?{query}")
        for document in documents:
            count_query = urlencode(
                {
                    "select": "id",
                    "document_id": f"eq.{document['id']}",
                    "workspace_id": f"eq.{workspace_id}",
                }
            )
            document["chunk_count"] = len(self._request("GET", f"research_document_chunks?{count_query}"))
        return documents

    def list_ingestion_jobs(self, limit: int = 50) -> list[dict]:
        workspace_id = self.workspace_id()
        query = urlencode(
            {
                "select": "id,document_id,status,attempts,error_message,created_at,started_at,finished_at,available_at",
                "workspace_id": f"eq.{workspace_id}",
                "order": "created_at.desc",
                "limit": str(max(1, min(limit, 100))),
            }
        )
        return self._request("GET", f"research_ingestion_jobs?{query}")

    def create_research_run(
        self, question: str, answer: str, sources: list[dict], metadata: dict | None = None
    ) -> str:
        settings = get_settings()
        rows = self._request(
            "POST",
            "research_runs?select=id",
            {
                "workspace_id": self.workspace_id(),
                "created_by": self.user_id,
                "question": question,
                "answer": answer,
                "provider": settings.generation_provider,
                "model": settings.openai_model if settings.generation_provider == "openai" else (
                    settings.ollama_chat_model if settings.generation_provider == "ollama" else None
                ),
                "status": "completed",
                "sources": sources,
                "metadata": metadata or {},
            },
        )
        run_id = rows[0]["id"]
        self.record_audit_event(
            "research.completed",
            "research_run",
            run_id,
            {"question": question[:500], "source_count": len(sources)},
        )
        return run_id

    def list_research_runs(self, limit: int = 50) -> list[dict]:
        query = urlencode(
            {
                "select": "id,question,answer,provider,model,status,sources,metadata,created_at",
                "workspace_id": f"eq.{self.workspace_id()}",
                "order": "created_at.desc",
                "limit": str(max(1, min(limit, 100))),
            }
        )
        return self._request("GET", f"research_runs?{query}")

    def record_audit_event(
        self, event_type: str, resource_type: str | None = None,
        resource_id: str | None = None, details: dict | None = None,
    ) -> None:
        self._request(
            "POST",
            "research_audit_events",
            {
                "workspace_id": self.workspace_id(),
                "actor_id": self.user_id,
                "event_type": event_type,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "details": details or {},
            },
        )

    def list_audit_events(self, limit: int = 50) -> list[dict]:
        query = urlencode(
            {
                "select": "id,actor_id,event_type,resource_type,resource_id,details,created_at",
                "workspace_id": f"eq.{self.workspace_id()}",
                "order": "created_at.desc",
                "limit": str(max(1, min(limit, 100))),
            }
        )
        return self._request("GET", f"research_audit_events?{query}")

    def search_chunks(self, query_text: str, top_k: int = 5) -> list[Source]:
        workspace_id = self.workspace_id()
        document_query = urlencode(
            {"select": "id,filename", "workspace_id": f"eq.{workspace_id}", "limit": "1000"}
        )
        document_rows = self._request("GET", f"research_documents?{document_query}")
        documents = {item["id"]: item["filename"] for item in document_rows}
        chunk_query = urlencode(
            {
                "select": "document_id,chunk_index,content,embedding_1536,embedding_768",
                "workspace_id": f"eq.{workspace_id}",
                "limit": "1000",
            }
        )
        chunks = self._request("GET", f"research_document_chunks?{chunk_query}")
        lexical_terms = {term.casefold() for term in query_text.split() if len(term) > 1}
        lexical = []
        for item in chunks:
            content_terms = set(item["content"].casefold().split())
            overlap = len(lexical_terms & content_terms)
            if overlap:
                lexical.append((overlap, item))
        lexical.sort(key=lambda pair: pair[0], reverse=True)
        scores: dict[tuple[str, int], dict] = {}
        for rank, (_, item) in enumerate(lexical[: max(top_k * 5, 20)], 1):
            key = (item["document_id"], item["chunk_index"])
            scores[key] = {"item": item, "score": 1 / (60 + rank), "method": "keyword"}

        try:
            query_vector = embed_text(query_text)
        except (RuntimeError, ValueError):
            query_vector = None
        if query_vector:
            dimension = len(query_vector)
            if dimension not in (768, 1536):
                raise RuntimeError(f"Unsupported embedding dimension: {dimension}")
            rpc = "search_research_chunks_1536" if dimension == 1536 else "search_research_chunks_768"
            semantic = self._request(
                "POST",
                f"rpc/{rpc}",
                {
                    "p_workspace_id": workspace_id,
                    "p_query_embedding": self._vector_literal(query_vector),
                    "p_match_count": max(top_k * 5, 20),
                },
            )
            lexical_keys = {(item["document_id"], item["chunk_index"]) for _, item in lexical}
            for rank, item in enumerate(semantic, 1):
                key = (item["document_id"], item["chunk_index"])
                if key not in scores:
                    scores[key] = {"item": item, "score": 0.0, "method": "semantic"}
                scores[key]["score"] += 1 / (60 + rank)
                scores[key]["method"] = "hybrid" if key in lexical_keys else "semantic"

        ordered = sorted(scores.values(), key=lambda entry: entry["score"], reverse=True)
        return [
            Source(
                document_id=entry["item"]["document_id"],
                filename=documents.get(entry["item"]["document_id"], "Unknown document"),
                chunk_index=entry["item"]["chunk_index"],
                text=entry["item"]["content"],
                score=round(entry["score"], 6),
                retrieval=entry["method"],
            )
            for entry in ordered[:top_k]
        ]
