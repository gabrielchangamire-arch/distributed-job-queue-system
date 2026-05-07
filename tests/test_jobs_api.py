def test_submit_job(client):
    res = client.post("/jobs", json={"type": "echo", "payload": {"hello": "world"}})
    assert res.status_code == 202
    body = res.json()
    assert body["status"] == "pending"
    assert body["idempotent_replay"] is False
    assert body["id"]


def test_get_job(client):
    submit = client.post("/jobs", json={"type": "echo", "payload": {}}).json()
    res = client.get(f"/jobs/{submit['id']}")
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == submit["id"]
    assert body["type"] == "echo"
    assert body["status"] == "pending"
    assert body["retry_count"] == 0


def test_get_job_not_found(client):
    assert client.get("/jobs/missing").status_code == 404


def test_list_jobs(client):
    for i in range(3):
        client.post("/jobs", json={"type": "echo", "payload": {"i": i}})
    res = client.get("/jobs")
    assert res.status_code == 200
    items = res.json()
    assert len(items) >= 3


def test_idempotency_returns_same_id(client):
    payload = {"type": "echo", "payload": {"x": 1}, "idempotency_key": "abc-123"}
    a = client.post("/jobs", json=payload).json()
    b = client.post("/jobs", json=payload).json()
    assert a["id"] == b["id"]
    assert b["idempotent_replay"] is True


def test_invalid_type_rejected(client):
    assert client.post("/jobs", json={"type": "not-a-real-type"}).status_code == 422
