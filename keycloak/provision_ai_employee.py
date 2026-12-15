#!/usr/bin/env python3

import base64
import getpass
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError

BASE = "http://localhost:8080"
REALM = "rollingstone-procurement"

API_CLIENT = "ai-employee-api"
MANAGEMENT_CLIENT = "ai-employee-management-client"
SCOPE_NAME = "access-ai-employee-api"

SERVICE_URL = "http://localhost:8085"

ROLES = {
    "ai-employee.read": "Read AI employee management information",
    "ai-employee.manage": "Manage AI employee configuration",
    "ai-employee.schedule": "Manage AI employee schedules",
    "ai-employee.policy": "Manage delegated authority policies",
    "ai-employee.supervise": "Suspend and resume AI employees",
    "ai-employee.execute": "Execute authorized employee responsibilities"
}

ADMIN_BASE = f"{BASE}/admin/realms/{REALM}"

def request(method, url, payload=None, token=None, form=False,
            expected=(200, 201, 204)):

    headers = {"Accept": "application/json"}
    data = None

    if token:
        headers["Authorization"] = f"Bearer {token}"

    if payload is not None:
        if form:
            headers["Content-Type"] = (
                "application/x-www-form-urlencoded"
            )
            data = urlencode(payload).encode()
        else:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode()

    req = Request(
        url,
        data=data,
        headers=headers,
        method=method
    )

    try:
        with urlopen(req, timeout=30) as response:
            status = response.status
            body = response.read().decode()
    except HTTPError as exc:
        status = exc.code
        body = exc.read().decode()

    if status not in expected:
        raise RuntimeError(
            f"{method} {url} returned HTTP {status}"
        )

    if not body:
        return None

    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return body


print("\n==============================================")
print(" AI EMPLOYEE KEYCLOAK PROVISIONING")
print("==============================================\n")

username = input("Keycloak admin username [admin]: ").strip()
username = username or "admin"

password = getpass.getpass("Keycloak admin password: ")

admin_token = request(
    "POST",
    f"{BASE}/realms/master/protocol/openid-connect/token",
    {
        "grant_type": "password",
        "client_id": "admin-cli",
        "username": username,
        "password": password
    },
    form=True
)["access_token"]

del password

def admin(method, path="", payload=None, expected=(200, 201, 204)):
    return request(
        method,
        ADMIN_BASE + path,
        payload,
        token=admin_token,
        expected=expected
    )


realm = admin("GET")

assert realm["realm"] == REALM

print(f"PASS: Connected to realm {REALM}")


# -------------------------------------------------
# 1. Create realm roles
# -------------------------------------------------

print("\n========== REALM ROLES ==========")

for name, description in ROLES.items():

    admin(
        "POST",
        "/roles",
        {
            "name": name,
            "description": description,
            "composite": False
        },
        expected=(201, 409)
    )

    role = admin("GET", f"/roles/{name}")

    assert role["name"] == name

    print(f"PASS: {name}")


read_role = admin("GET", "/roles/ai-employee.read")


# -------------------------------------------------
# 2. Create resource server and management client
# -------------------------------------------------

print("\n========== OAUTH2 CLIENTS ==========")

def ensure_client(client_id, configuration):

    existing = admin(
        "GET",
        "/clients?" + urlencode({"clientId": client_id})
    )

    matches = [
        client for client in existing
        if client["clientId"] == client_id
    ]

    payload = {
        "clientId": client_id,
        "protocol": "openid-connect",
        "enabled": True,
        "publicClient": False,
        "standardFlowEnabled": False,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "fullScopeAllowed": False,
        "authorizationServicesEnabled": False,
        **configuration
    }

    if not matches:
        admin("POST", "/clients", payload)
    else:
        current = matches[0]
        current.update(payload)

        admin(
            "PUT",
            f"/clients/{current['id']}",
            current
        )

    result = admin(
        "GET",
        "/clients?" + urlencode({"clientId": client_id})
    )

    client = next(
        c for c in result
        if c["clientId"] == client_id
    )

    print(f"PASS: Client {client_id}")

    return client["id"]


api_id = ensure_client(
    API_CLIENT,
    {
        "name": "AI Employee Management Resource Server",
        "description": "Audience for the AI Employee REST API",
        "serviceAccountsEnabled": False,
        "bearerOnly": True
    }
)

management_id = ensure_client(
    MANAGEMENT_CLIENT,
    {
        "name": "AI Employee Management Client",
        "description": "Read-only management API service account",
        "serviceAccountsEnabled": True,
        "bearerOnly": False,
        "clientAuthenticatorType": "client-secret",
        "attributes": {
            "access.token.lifespan": "300"
        }
    }
)


# -------------------------------------------------
# 3. Create dedicated client scope
# -------------------------------------------------

print("\n========== CLIENT SCOPE ==========")

scopes = admin("GET", "/client-scopes")

scope = next(
    (s for s in scopes if s["name"] == SCOPE_NAME),
    None
)

if scope is None:

    admin(
        "POST",
        "/client-scopes",
        {
            "name": SCOPE_NAME,
            "description": "Access AI Employee Management API",
            "protocol": "openid-connect",
            "attributes": {
                "include.in.token.scope": "true",
                "display.on.consent.screen": "false"
            }
        }
    )

    scopes = admin("GET", "/client-scopes")

    scope = next(
        s for s in scopes
        if s["name"] == SCOPE_NAME
    )

scope_id = scope["id"]

print(f"PASS: Client scope {SCOPE_NAME}")


# -------------------------------------------------
# 4. Configure protocol mappers
# -------------------------------------------------

print("\n========== PROTOCOL MAPPERS ==========")

def ensure_mapper(mapper):

    path = f"/client-scopes/{scope_id}/protocol-mappers/models"

    existing = admin("GET", path)

    current = next(
        (m for m in existing if m["name"] == mapper["name"]),
        None
    )

    if current is None:
        admin("POST", path, mapper)
    else:
        mapper["id"] = current["id"]

        admin(
            "PUT",
            f"{path}/{current['id']}",
            mapper
        )

    print(f"PASS: Mapper {mapper['name']}")


ensure_mapper({
    "name": "ai-employee-api-audience",
    "protocol": "openid-connect",
    "protocolMapper": "oidc-audience-mapper",
    "consentRequired": False,
    "config": {
        "included.client.audience": API_CLIENT,
        "access.token.claim": "true",
        "id.token.claim": "false"
    }
})

ensure_mapper({
    "name": "ai-employee-realm-roles",
    "protocol": "openid-connect",
    "protocolMapper": "oidc-usermodel-realm-role-mapper",
    "consentRequired": False,
    "config": {
        "claim.name": "realm_access.roles",
        "jsonType.label": "String",
        "multivalued": "true",
        "access.token.claim": "true",
        "id.token.claim": "false",
        "userinfo.token.claim": "false"
    }
})


# -------------------------------------------------
# 5. Restrict scope and assign to management client
# -------------------------------------------------

print("\n========== ROLE SCOPE MAPPINGS ==========")

scope_role_path = (
    f"/client-scopes/{scope_id}/scope-mappings/realm"
)

current_scope_roles = admin("GET", scope_role_path)

unwanted = [
    r for r in current_scope_roles
    if r["name"] != "ai-employee.read"
]

if unwanted:
    admin("DELETE", scope_role_path, unwanted)

admin("POST", scope_role_path, [read_role])

# Remove direct role mappings from the management client.
direct_role_path = (
    f"/clients/{management_id}/scope-mappings/realm"
)

direct_roles = admin("GET", direct_role_path)

if direct_roles:
    admin("DELETE", direct_role_path, direct_roles)

# Keep the basic client scope for standard identity claims.
default_scopes = admin(
    "GET",
    f"/clients/{management_id}/default-client-scopes"
)

for s in default_scopes:
    if s["name"] != "basic":
        admin(
            "DELETE",
            f"/clients/{management_id}/default-client-scopes/{s['id']}"
        )

optional_scopes = admin(
    "GET",
    f"/clients/{management_id}/optional-client-scopes"
)

for s in optional_scopes:
    if s["id"] != scope_id:
        admin(
            "DELETE",
            f"/clients/{management_id}/optional-client-scopes/{s['id']}"
        )

admin(
    "PUT",
    f"/clients/{management_id}/optional-client-scopes/{scope_id}"
)

print("PASS: Full Scope Allowed disabled")
print("PASS: Dedicated optional client scope assigned")
print("PASS: Scope restricted to ai-employee.read")


# -------------------------------------------------
# 6. Configure management service account
# -------------------------------------------------

print("\n========== SERVICE ACCOUNT ==========")

service_account = admin(
    "GET",
    f"/clients/{management_id}/service-account-user"
)

user_id = service_account["id"]

user_role_path = f"/users/{user_id}/role-mappings/realm"

current_roles = admin("GET", user_role_path)

unwanted_roles = [
    r for r in current_roles
    if r["name"] != "ai-employee.read"
]

if unwanted_roles:
    admin(
        "DELETE",
        user_role_path,
        unwanted_roles
    )

admin(
    "POST",
    user_role_path,
    [read_role]
)

# Remove existing client-role grants from this dedicated
# management service account.
mappings = admin(
    "GET",
    f"/users/{user_id}/role-mappings"
)

for mapping in mappings.get("clientMappings", {}).values():

    assigned_roles = mapping.get("mappings", [])

    if assigned_roles:
        admin(
            "DELETE",
            f"/users/{user_id}/role-mappings/clients/{mapping['id']}",
            assigned_roles
        )

effective_roles = admin(
    "GET",
    f"{user_role_path}/composite"
)

assert {r["name"] for r in effective_roles} == {
    "ai-employee.read"
}, "Unexpected effective service account roles"

print("PASS: Management service account has read-only authority")


# -------------------------------------------------
# 7. Retrieve confidential client secret
# -------------------------------------------------

secret_response = admin(
    "GET",
    f"/clients/{management_id}/client-secret"
)

client_secret = secret_response.get("value")

assert client_secret, "Management client secret unavailable"

print("PASS: Management client secret retrieved securely")


# -------------------------------------------------
# 8. Acquire and inspect access token
# -------------------------------------------------

print("\n========== ACCESS TOKEN VALIDATION ==========")

token_response = request(
    "POST",
    f"{BASE}/realms/{REALM}/protocol/openid-connect/token",
    {
        "grant_type": "client_credentials",
        "client_id": MANAGEMENT_CLIENT,
        "client_secret": client_secret,
        "scope": SCOPE_NAME
    },
    form=True
)

access_token = token_response["access_token"]

payload = access_token.split(".")[1]
payload += "=" * (-len(payload) % 4)

claims = json.loads(
    base64.urlsafe_b64decode(payload)
)

audience = claims.get("aud", [])

if isinstance(audience, str):
    audience = [audience]

realm_roles = claims.get(
    "realm_access", {}
).get("roles", [])

assert set(audience) == {API_CLIENT}, (
    f"Unexpected audience: {audience}"
)

assert claims["iss"] == f"{BASE}/realms/{REALM}"

assert claims["azp"] == MANAGEMENT_CLIENT

assert set(realm_roles) == {"ai-employee.read"}, (
    f"Unexpected token roles: {realm_roles}"
)

assert SCOPE_NAME in claims.get("scope", "").split()

print(json.dumps({
    "iss": claims["iss"],
    "sub": claims["sub"],
    "azp": claims["azp"],
    "aud": audience,
    "scope": claims["scope"],
    "realm_access": {
        "roles": realm_roles
    }
}, indent=4))

print("PASS: Audience isolation")
print("PASS: Authorized party")
print("PASS: Least-privilege realm roles")


# -------------------------------------------------
# 9. Validate all seven REST APIs
# -------------------------------------------------

print("\n========== LIVE REST API VALIDATION ==========")

root = "/api/v1/ai-employees"
employee = f"{root}/AI-EMP-001"

endpoints = [
    root,
    employee,
    f"{employee}/responsibilities",
    f"{employee}/schedules",
    f"{employee}/authority-policies",
    f"{employee}/execution-limits",
    f"{employee}/executions"
]

request(
    "GET",
    SERVICE_URL + root,
    expected=(401,)
)

print("PASS: Anonymous request rejected with HTTP 401")

for endpoint in endpoints:

    result = request(
        "GET",
        SERVICE_URL + endpoint,
        token=access_token,
        expected=(200,)
    )

    assert isinstance(result, dict)
    assert result.get("success") is True, (
        f"API did not report success: {endpoint}"
    )

    print(f"PASS: HTTP 200 {endpoint}")


# -------------------------------------------------
# 10. Validate cross-domain audience rejection
# -------------------------------------------------

print("\n========== CROSS-DOMAIN ISOLATION ==========")

request(
    "GET",
    "http://localhost:8081/api/v1/suppliers",
    token=access_token,
    expected=(401,)
)

print("PASS: AI Employee token rejected by Supplier API")


# -------------------------------------------------
# 11. Save credentials securely outside repository
# -------------------------------------------------

credential_dir = Path.home() / ".rollingstone"

credential_dir.mkdir(mode=0o700, exist_ok=True)

credential_file = credential_dir / "ai-employee-management.json"

credentials = {
    "issuer": f"{BASE}/realms/{REALM}",
    "client_id": MANAGEMENT_CLIENT,
    "client_secret": client_secret,
    "scope": SCOPE_NAME,
    "audience": API_CLIENT
}

fd = os.open(
    credential_file,
    os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
    0o600
)

os.fchmod(fd, 0o600)

with os.fdopen(fd, "w") as file:
    json.dump(credentials, file, indent=4)
    file.write("\n")

print(f"\nPASS: Credentials saved to {credential_file}")
print("PASS: Credential file permissions restricted to 600")

print("\n==============================================")
print(" STEP 105.3 KEYCLOAK PROVISIONING PASSED")
print("==============================================\n")

