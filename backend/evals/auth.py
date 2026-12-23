"""Officer credentials for the eval runner (the officer view shows the policy reasons)."""

from app import auth


def officer_headers(client) -> dict:
    name = next(iter(auth.accounts()))
    token, _ = auth.issue_token(name)
    return {"Authorization": f"Bearer {token}"}
