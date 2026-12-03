"""Generated from the route table: every route declares exactly one policy,
and every role gets exactly what that policy allows.

A new route without a policy fails `test_every_route_declares_one_policy`;
one with the wrong policy fails the matrix below.
"""

from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute

import main
from security.deps import RANK

# Routers are included lazily in this FastAPI version, so collect the routes
# from the modules main.py includes, plus the app's own (health).
ROUTES = [r for m in main.ROUTER_MODULES for r in m.router.routes if isinstance(r, APIRoute)] + [
    r for r in main.app.routes if isinstance(r, APIRoute)
]

# Routes whose side effects the matrix should not trigger for real; their
# policy is still checked for anonymous and too-low roles.
NO_SUCCESS_CALL = {
    ("POST", "/backup/restore"),
    ("POST", "/reports/email"),
    ("POST", "/auth/logout"),
}


def policies(route: APIRoute) -> list[str]:
    found = []
    for dep in route.dependant.dependencies:
        policy = getattr(dep.call, "policy", None)
        if policy:
            found.append(policy)
    return found


def test_every_route_declares_one_policy():
    missing = [f"{sorted(r.methods)} {r.path}" for r in ROUTES if len(policies(r)) != 1]
    assert not missing, f"routes without exactly one policy: {missing}"


def test_policy_counts_are_what_we_expect():
    counts: dict[str, int] = {}
    for r in ROUTES:
        counts[policies(r)[0]] = counts.get(policies(r)[0], 0) + 1
    # Public is only health, the sign-in status and sign-in itself.
    assert counts["public"] == 3, counts


def _cases():
    for r in ROUTES:
        for method in sorted(r.methods):
            yield pytest.param(method, r.path, policies(r)[0], id=f"{method} {r.path}")


def _url(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


@pytest.mark.parametrize("method,path,policy", list(_cases()))
def test_matrix(method, path, policy, client_for):
    url = _url(path)
    # Anonymous.
    status = client_for(None).request(method, url, json={}).status_code
    if policy == "public":
        assert status != 401, f"{method} {path} must be public"
        return
    assert status == 401, f"anonymous {method} {path} -> {status}"
    for role in ("viewer", "member", "admin"):
        allowed = RANK[role] >= RANK[policy]
        if allowed and (method, path) in NO_SUCCESS_CALL:
            continue
        status = client_for(role).request(method, url, json={}).status_code
        if allowed:
            assert status not in (401, 403), f"{role} {method} {path} -> {status}, should be allowed"
        else:
            assert status == 403, f"{role} {method} {path} -> {status}, should be 403"


def test_state_changes_need_the_csrf_header(member):
    r = member.request("POST", "/budget/add", json={}, csrf=False)
    assert r.status_code == 403
    assert "X-Requested-With" in r.json()["detail"]


def test_backup_schedule_is_admin_only(member, admin):
    assert member.patch("/settings", json={"backup.hour": 4}).status_code == 403
    assert member.patch("/settings", json={"budget.smallCategoryThreshold": 250}).status_code == 200
    assert admin.patch("/settings", json={"backup.hour": 4}).status_code == 200
