# ruff: noqa: I001
"""Opt-in live RLS test using two pre-created Supabase test accounts.

Set SUPABASE_TEST_USER_A_ID/TOKEN and SUPABASE_TEST_USER_B_ID/TOKEN to two
distinct confirmed users in a disposable test project. The fixture creates and
deletes only its own uniquely named workspace.
"""
import json
import os
import uuid
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pytest

BASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
API_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
USER_A_ID = os.getenv("SUPABASE_TEST_USER_A_ID", "")
USER_A_TOKEN = os.getenv("SUPABASE_TEST_USER_A_TOKEN", "")
USER_B_ID = os.getenv("SUPABASE_TEST_USER_B_ID", "")
USER_B_TOKEN = os.getenv("SUPABASE_TEST_USER_B_TOKEN", "")

pytestmark = pytest.mark.integration


def rest_request(token, method, path, payload=None):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = Request(
        f"{BASE_URL}/rest/v1/{path}",
        data=body,
        method=method,
        headers={
            "apikey": API_KEY,
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Prefer": "return=representation",
        },
    )
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read()
            return response.status, json.loads(raw.decode("utf-8")) if raw else None
    except HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


@pytest.fixture(scope="module")
def isolated_workspace():
    required = (BASE_URL, API_KEY, USER_A_ID, USER_A_TOKEN, USER_B_ID, USER_B_TOKEN)
    if not all(required):
        pytest.skip("Set both Supabase test-user IDs/tokens and project URL/key to run live RLS tests")
    if USER_A_ID == USER_B_ID or USER_A_TOKEN == USER_B_TOKEN:
        pytest.fail("The two RLS test accounts must be distinct")

    name = f"RLS integration {uuid.uuid4()}"
    status, rows = rest_request(
        USER_A_TOKEN,
        "POST",
        "research_workspaces?select=id",
        {"name": name, "owner_id": USER_A_ID},
    )
    assert status in {200, 201}, f"Could not create isolated test workspace: {rows}"
    workspace_id = rows[0]["id"]
    try:
        status, rows = rest_request(
            USER_A_TOKEN,
            "POST",
            "research_workspace_members",
            {"workspace_id": workspace_id, "user_id": USER_A_ID, "role": "owner"},
        )
        assert status in {200, 201}, f"Could not create owner membership: {rows}"
        yield workspace_id
    finally:
        rest_request(USER_A_TOKEN, "DELETE", f"research_workspaces?id=eq.{workspace_id}")


def test_other_user_cannot_read_workspace_or_membership(isolated_workspace):
    workspace_id = isolated_workspace
    query = urlencode({"select": "id", "id": f"eq.{workspace_id}"})
    status, rows = rest_request(USER_B_TOKEN, "GET", f"research_workspaces?{query}")
    assert status == 200
    assert rows == []

    query = urlencode({"select": "workspace_id", "workspace_id": f"eq.{workspace_id}"})
    status, rows = rest_request(USER_B_TOKEN, "GET", f"research_workspace_members?{query}")
    assert status == 200
    assert rows == []


def test_other_user_cannot_insert_into_workspace(isolated_workspace):
    workspace_id = isolated_workspace
    status, result = rest_request(
        USER_B_TOKEN,
        "POST",
        "research_documents",
        {
            "workspace_id": workspace_id,
            "created_by": USER_B_ID,
            "filename": "cross-tenant.txt",
            "content_hash": uuid.uuid4().hex,
            "byte_size": 12,
            "status": "ready",
        },
    )
    assert status in {401, 403}, f"Cross-tenant insert unexpectedly succeeded: {result}"


def test_owner_can_read_own_workspace(isolated_workspace):
    workspace_id = isolated_workspace
    query = urlencode({"select": "id", "id": f"eq.{workspace_id}"})
    status, rows = rest_request(USER_A_TOKEN, "GET", f"research_workspaces?{query}")
    assert status == 200
    assert len(rows) == 1
    assert rows[0]["id"] == workspace_id
