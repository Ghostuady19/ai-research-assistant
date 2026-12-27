"""Opt-in live RLS test using two pre-existing Supabase test users.

Set SUPABASE_TEST_URL, SUPABASE_TEST_PUBLISHABLE_KEY,
SUPABASE_TEST_USER_A_JWT, and SUPABASE_TEST_USER_B_JWT.
No accounts are created and the temporary workspace is deleted by user A.
"""

import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

import pytest


@pytest.mark.integration
def test_workspace_rows_are_isolated_between_two_authenticated_users():
    names = (
        "SUPABASE_TEST_URL",
        "SUPABASE_TEST_PUBLISHABLE_KEY",
        "SUPABASE_TEST_USER_A_JWT",
        "SUPABASE_TEST_USER_B_JWT",
    )
    values = {name: os.getenv(name) for name in names}
    if not all(values.values()):
        pytest.skip("Set the four SUPABASE_TEST_* variables to run live two-user RLS tests")

    base_url = values["SUPABASE_TEST_URL"].rstrip("/")
    api_key = values["SUPABASE_TEST_PUBLISHABLE_KEY"]

    def request(user_token, method, path, payload=None):
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        req = Request(
            f"{base_url}/rest/v1/{path}",
            data=body,
            method=method,
            headers={
                "apikey": api_key,
                "Authorization": f"Bearer {user_token}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Prefer": "return=representation",
            },
        )
        with urlopen(req, timeout=20) as response:
            raw = response.read()
            return json.loads(raw.decode("utf-8")) if raw else []

    user_request = Request(
        f"{base_url}/auth/v1/user",
        headers={"apikey": api_key, "Authorization": "Bearer " + values["SUPABASE_TEST_USER_A_JWT"]},
    )
    user_a = json.loads(urlopen(user_request, timeout=20).read().decode("utf-8"))
    workspace_id = str(uuid4())
    created = False
    try:
        workspace = request(
            values["SUPABASE_TEST_USER_A_JWT"],
            "POST",
            "research_workspaces?select=id",
            {"id": workspace_id, "name": "RLS integration test"},
        )
        assert workspace and workspace[0]["id"] == workspace_id
        created = True
        request(
            values["SUPABASE_TEST_USER_A_JWT"],
            "POST",
            "research_workspace_members",
            {"workspace_id": workspace_id, "user_id": user_a["id"], "role": "owner"},
        )

        owner_rows = request(
            values["SUPABASE_TEST_USER_A_JWT"],
            "GET",
            "research_workspaces?" + urlencode({"select": "id", "id": f"eq.{workspace_id}"}),
        )
        other_user_rows = request(
            values["SUPABASE_TEST_USER_B_JWT"],
            "GET",
            "research_workspaces?" + urlencode({"select": "id", "id": f"eq.{workspace_id}"}),
        )
        assert [row["id"] for row in owner_rows] == [workspace_id]
        assert other_user_rows == []
    finally:
        if created:
            request(
                values["SUPABASE_TEST_USER_A_JWT"],
                "DELETE",
                "research_workspaces?" + urlencode({"id": f"eq.{workspace_id}"}),
            )
