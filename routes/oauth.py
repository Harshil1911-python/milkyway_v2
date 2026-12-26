"""OAuth 2.0 endpoints for Milkyway MCP (Claude remote connector)."""
from __future__ import annotations

import os
from urllib.parse import urlencode

from flask import Blueprint, request, redirect, jsonify, render_template

from core.oauth_store import (
    ensure_oauth_tables,
    get_client,
    client_redirects,
    create_auth_code,
    consume_auth_code,
    verify_pkce,
    issue_tokens,
    authenticate_user,
)

oauth_bp = Blueprint("oauth", __name__)


def _public_base() -> str:
    base = os.environ.get("PUBLIC_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL")
    if base:
        return base.rstrip("/")
    return request.url_root.rstrip("/")


@oauth_bp.route("/.well-known/oauth-authorization-server")
def oauth_as_metadata():
    ensure_oauth_tables()
    base = _public_base()
    return jsonify(
        {
            "issuer": base,
            "authorization_endpoint": f"{base}/oauth/authorize",
            "token_endpoint": f"{base}/oauth/token",
            "registration_endpoint": f"{base}/oauth/register",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256", "plain"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
            "scopes_supported": ["mcp"],
        }
    )


@oauth_bp.route("/.well-known/oauth-protected-resource")
@oauth_bp.route("/.well-known/oauth-protected-resource/mcp")
def oauth_protected_resource():
    base = _public_base()
    return jsonify(
        {
            "resource": f"{base}/mcp",
            "authorization_servers": [base],
            "scopes_supported": ["mcp"],
            "bearer_methods_supported": ["header"],
        }
    )


@oauth_bp.route("/oauth/register", methods=["POST"])
def oauth_register():
    """Dynamic client registration (RFC 7591 subset) for Claude connectors."""
    ensure_oauth_tables()
    data = request.get_json(silent=True) or {}
    import secrets
    from core.db import connect

    client_id = "dyn-" + secrets.token_urlsafe(16)
    redirects = data.get("redirect_uris") or []
    if isinstance(redirects, str):
        redirects = [redirects]
    if not redirects:
        return (
            jsonify(
                {
                    "error": "invalid_client_metadata",
                    "error_description": "redirect_uris required",
                }
            ),
            400,
        )
    name = data.get("client_name") or "MCP Client"
    conn = connect()
    try:
        conn.execute(
            """INSERT INTO oauth_clients (client_id, client_secret, name, redirect_uris)
               VALUES (?, NULL, ?, ?)""",
            (client_id, name, "\n".join(redirects)),
        )
        conn.commit()
    finally:
        conn.close()
    return jsonify(
        {
            "client_id": client_id,
            "client_id_issued_at": int(__import__("time").time()),
            "redirect_uris": redirects,
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
        }
    )


@oauth_bp.route("/oauth/authorize", methods=["GET", "POST"])
def oauth_authorize():
    ensure_oauth_tables()
    client_id = request.values.get("client_id") or ""
    redirect_uri = request.values.get("redirect_uri") or ""
    state = request.values.get("state") or ""
    scope = request.values.get("scope") or "mcp"
    code_challenge = request.values.get("code_challenge")
    code_challenge_method = request.values.get("code_challenge_method") or "S256"
    response_type = request.values.get("response_type") or "code"

    client = get_client(client_id)
    error = None

    if not client:
        error = "Unknown client_id. Use dynamic registration or milkyway-mcp-public."
    elif redirect_uri and redirect_uri not in client_redirects(client):
        # Dynamic / public clients: accept https redirects and remember them (reconnect)
        if client_id.startswith("dyn-") or client_id == "milkyway-mcp-public":
            if redirect_uri.startswith("https://") or redirect_uri.startswith("http://localhost") or redirect_uri.startswith("http://127.0.0.1"):
                try:
                    from core.db import connect
                    conn = connect()
                    try:
                        existing = client_redirects(client)
                        if redirect_uri not in existing:
                            existing.append(redirect_uri)
                            conn.execute(
                                "UPDATE oauth_clients SET redirect_uris=? WHERE client_id=?",
                                ("\n".join(existing), client_id),
                            )
                            conn.commit()
                            client = get_client(client_id) or client
                    finally:
                        conn.close()
                except Exception as e:
                    print("[milkyway] oauth redirect remember:", e)
            else:
                error = "redirect_uri is not registered for this client."
        else:
            error = "redirect_uri is not registered for this client."
    elif response_type != "code":
        error = "Only response_type=code is supported."

    if request.method == "POST" and not error:
        email = (request.form.get("email") or "").strip()
        password = request.form.get("password") or ""
        user = authenticate_user(email, password)
        if not user:
            error = "Invalid email or password. Default: admin@milkyway.com / admin123"
        else:
            code = create_auth_code(
                client_id=client_id,
                user_id=user["id"],
                redirect_uri=redirect_uri,
                code_challenge=code_challenge,
                code_challenge_method=code_challenge_method,
                scope=scope,
            )
            params = {"code": code}
            if state:
                params["state"] = state
            sep = "&" if "?" in redirect_uri else "?"
            return redirect(f"{redirect_uri}{sep}{urlencode(params)}")

    return render_template(
        "oauth/authorize.html",
        error=error,
        client_name=(client or {}).get("name") or client_id or "MCP Client",
        client_id=client_id,
        redirect_uri=redirect_uri,
        state=state,
        scope=scope,
        code_challenge=code_challenge or "",
        code_challenge_method=code_challenge_method,
        response_type=response_type,
    )


@oauth_bp.route("/oauth/token", methods=["POST"])
def oauth_token():
    ensure_oauth_tables()
    data = request.form if request.form else (request.get_json(silent=True) or {})
    grant = data.get("grant_type")

    if grant == "authorization_code":
        code = data.get("code")
        redirect_uri = data.get("redirect_uri") or ""
        code_verifier = data.get("code_verifier") or ""
        client_id = data.get("client_id") or ""

        record = consume_auth_code(code)
        if not record:
            return jsonify({"error": "invalid_grant", "error_description": "code invalid or expired"}), 400
        if redirect_uri and record["redirect_uri"] != redirect_uri:
            return jsonify({"error": "invalid_grant", "error_description": "redirect_uri mismatch"}), 400
        if client_id and record["client_id"] != client_id:
            return jsonify({"error": "invalid_client"}), 400
        if record.get("code_challenge"):
            if not verify_pkce(code_verifier, record["code_challenge"], record.get("code_challenge_method")):
                return jsonify({"error": "invalid_grant", "error_description": "PKCE verification failed"}), 400

        tokens = issue_tokens(
            user_id=record["user_id"],
            client_id=record["client_id"],
            scope=record.get("scope") or "mcp",
            access_hours=720 * 24,
        )
        return jsonify(tokens)

    if grant == "refresh_token":
        from core.db import connect

        refresh = data.get("refresh_token")
        conn = connect()
        try:
            row = conn.execute(
                "SELECT * FROM oauth_tokens WHERE refresh_token = ?", (refresh,)
            ).fetchone()
            if not row:
                return jsonify({"error": "invalid_grant"}), 400
            # Rotate: drop previous tokens for this client/user so reconnect is clean
            try:
                conn.execute(
                    "DELETE FROM oauth_tokens WHERE user_id=? AND client_id=? AND refresh_token != ?",
                    (row["user_id"], row["client_id"], refresh),
                )
                conn.commit()
            except Exception:
                pass
            tokens = issue_tokens(
                user_id=row["user_id"],
                client_id=row["client_id"],
                scope=row["scope"] or "mcp",
                access_hours=720 * 24,  # long-lived for stable AI connections
            )
            # Remove the used refresh token row after rotation
            try:
                conn.execute("DELETE FROM oauth_tokens WHERE refresh_token=?", (refresh,))
                conn.commit()
            except Exception:
                pass
            return jsonify(tokens)
        finally:
            conn.close()

    return jsonify({"error": "unsupported_grant_type"}), 400
