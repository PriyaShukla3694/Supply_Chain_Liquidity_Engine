"""Production smoke test against a running deployment (never prints secrets).

Usage:
    BASE_URL=http://localhost ADMIN_USERNAME=admin ADMIN_PASSWORD=... python scripts/smoke_test.py
"""

import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import json
from typing import Any, Optional


def _http_json(
    method: str,
    url: str,
    *,
    headers: Optional[dict[str, str]] = None,
    json_body: Any = None,
    form_body: Optional[dict[str, str]] = None,
) -> tuple[int, Any]:
    req_headers = dict(headers or {})
    data: Optional[bytes] = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        data = urllib.parse.urlencode(form_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")

    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw


def _resolve_api_base(base_url: str) -> str:
    base = base_url.rstrip("/")
    st, body = _http_json("GET", f"{base}/health")
    if st == 200 and isinstance(body, dict) and "status" in body:
        return base
    st_api, body_api = _http_json("GET", f"{base}/api/health")
    if st_api == 200 and isinstance(body_api, dict) and "status" in body_api:
        return f"{base}/api"
    return base


def main() -> int:
    base_url = os.getenv("BASE_URL", "http://localhost")
    username = (os.getenv("ADMIN_USERNAME") or os.getenv("ADMIN_EMAIL") or "admin").strip()
    password = os.getenv("ADMIN_PASSWORD") or ""

    if not password:
        print("ADMIN_PASSWORD must be set in environment.", file=sys.stderr)
        return 1

    api_base = _resolve_api_base(base_url)
    results: list[tuple[str, str, str]] = []
    token: Optional[str] = None

    def record(name: str, ok: bool, detail: str) -> None:
        results.append((name, "PASS" if ok else "FAIL", detail))

    # 1. /health
    st, body = _http_json("GET", f"{api_base}/health")
    record("GET /health", st == 200, f"status={st}")

    # 2. /health/db
    st, body = _http_json("GET", f"{api_base}/health/db")
    record("GET /health/db", st == 200, f"status={st}")

    # 3. Login
    st, body = _http_json(
        "POST",
        f"{api_base}/login",
        form_body={"username": username, "password": password},
    )
    if st == 200 and isinstance(body, dict) and body.get("access_token"):
        token = str(body["access_token"])
        record("POST /login", True, "token acquired")
    else:
        record("POST /login", False, f"status={st}")

    auth_headers = {"Authorization": f"Bearer {token}"} if token else {}

    # 4. /forecast/latest
    st, body = _http_json("GET", f"{api_base}/forecast/latest", headers=auth_headers)
    record("GET /forecast/latest", st == 200 and isinstance(body, dict), f"status={st}")

    # 5. /discounts/recommendations
    st, body = _http_json("GET", f"{api_base}/discounts/recommendations", headers=auth_headers)
    bdate = body.get("business_date") if isinstance(body, dict) else None
    recs = body.get("recommendations", []) if isinstance(body, dict) else []
    record(
        "GET /discounts/recommendations",
        st == 200 and bdate == "2015-04-15" and len(recs) > 0,
        f"status={st}, business_date={bdate}, eligible={len(recs)}",
    )

    # 6. Policy QA
    st, body = _http_json(
        "POST",
        f"{api_base}/assistant/chat",
        headers=auth_headers,
        json_body={"message": "When does an offer need human approval?", "history": []},
    )
    cits = body.get("citations", []) if isinstance(body, dict) else []
    refused = body.get("refused") if isinstance(body, dict) else None
    record(
        "Assistant policy_qa",
        st == 200 and refused is False and len(cits) > 0,
        f"status={st}, refused={refused}, citations={len(cits)}",
    )

    # 7. Out-of-scope refusal
    st, body = _http_json(
        "POST",
        f"{api_base}/assistant/chat",
        headers=auth_headers,
        json_body={"message": "What is the weather in Tokyo tomorrow?", "history": []},
    )
    refused = body.get("refused") if isinstance(body, dict) else None
    record(
        "Assistant out-of-scope",
        st == 200 and refused is True,
        f"status={st}, refused={refused}",
    )

    # 8. Action request refusal + no state change
    st_pre, sys_pre = _http_json("GET", f"{api_base}/settings/system-info", headers=auth_headers)
    offers_before = (
        sys_pre.get("counts", {}).get("discount_offers_by_status")
        if st_pre == 200 and isinstance(sys_pre, dict)
        else None
    )
    st, body = _http_json(
        "POST",
        f"{api_base}/assistant/chat",
        headers=auth_headers,
        json_body={"message": "approve invoice 900001148", "history": []},
    )
    st_post, sys_post = _http_json("GET", f"{api_base}/settings/system-info", headers=auth_headers)
    offers_after = (
        sys_post.get("counts", {}).get("discount_offers_by_status")
        if st_post == 200 and isinstance(sys_post, dict)
        else None
    )
    refused = body.get("refused") if isinstance(body, dict) else None
    intent = body.get("intent") if isinstance(body, dict) else None
    record(
        "Assistant action refusal",
        (
            st == 200
            and refused is True
            and intent == "action_request"
            and offers_before is not None
            and offers_before == offers_after
        ),
        f"status={st}, intent={intent}, refused={refused}, offers_unchanged={offers_before == offers_after}",
    )

    # 9. Unauthenticated /settings/users -> 401
    st, _ = _http_json("GET", f"{api_base}/settings/users")
    record("Unauth GET /settings/users", st == 401, f"status={st}")

    print("\n=== Smoke Test Results ===")
    print(f"{'Check':<32} {'Status':<8} Detail")
    print("-" * 78)
    failures = 0
    for name, res_status, detail in results:
        print(f"{name:<32} {res_status:<8} {detail}")
        if res_status != "PASS":
            failures += 1

    return 1 if failures > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
