import uuid

from fastapi.testclient import TestClient

from app.main import app


def test_prometheus_metrics_endpoint_and_bounded_labels():
    client = TestClient(app)

    # Trigger a normal route and a parameterized 404 route
    r_health = client.get("/api/v1/health")
    assert r_health.status_code == 200

    random_job_id = str(uuid.uuid4())
    r_job = client.get(f"/api/v1/jobs/{random_job_id}")
    assert r_job.status_code == 404

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    body = r_metrics.text

    expected_metrics = [
        "synthforge_http_requests_total",
        "synthforge_http_request_duration_seconds",
        "synthforge_jobs_total",
        "synthforge_job_duration_seconds",
        "synthforge_job_failures_total",
        "synthforge_active_jobs",
        "synthforge_redis_up",
        "synthforge_celery_workers_up",
    ]
    for metric_name in expected_metrics:
        assert metric_name in body, f"Missing metric: {metric_name}"

    # Ensure parameterized route template is used and raw UUID is NOT leaked as a label
    assert 'path="/jobs/{job_id}"' in body
    assert random_job_id not in body
