"""Request helpers for the local test client and its idempotency keys."""

from uuid import uuid4


def command(client, path, data, key=None, method="POST"):
    return client.request(
        method,
        "/api/v1/" + path,
        json=data,
        headers={"Idempotency-Key": key or str(uuid4())},
    )


def call(client, method, path, body=None, *, key=None, status=200):
    response = client.request(
        method,
        "/api/v1/" + path,
        json=body,
        headers={"Idempotency-Key": key or str(uuid4())},
    )
    assert response.status_code == status, response.text
    return response.json()


def get(client, path):
    result = client.get("/api/v1/" + path)
    assert result.is_success, result.text
    return result.json()


def save(client, path, body, *, key=None, method="POST"):
    result = command(client, path, body, key=key, method=method)
    assert result.is_success, result.text
    return result.json()
