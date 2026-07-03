import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import datetime, timedelta

from app.database import Base
from app.deps import get_db
from app.main import app
from app.models import User, Queue, Job, RetryPolicy

# Setup clean SQLite test database
SQLALCHEMY_DATABASE_URL = "sqlite:///./test_scheduler.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture(scope="function", autouse=True)
def setup_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)

def override_get_db():
    try:
        db = TestingSessionLocal()
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)

# Helper: Create user and login
def get_auth_headers():
    # Register
    client.post("/api/v1/auth/register", json={
        "email": "testuser@example.com",
        "password": "secretpassword",
        "full_name": "Test User"
    })
    # Login
    res = client.post("/api/v1/auth/login", json={
        "email": "testuser@example.com",
        "password": "secretpassword"
    })
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}

def test_user_authentication():
    # Test Registration
    res = client.post("/api/v1/auth/register", json={
        "email": "auth@example.com",
        "password": "mypassword",
        "full_name": "Auth User"
    })
    assert res.status_code == 201
    assert res.json()["email"] == "auth@example.com"

    # Test Login
    res = client.post("/api/v1/auth/login", json={
        "email": "auth@example.com",
        "password": "mypassword"
    })
    assert res.status_code == 200
    assert "access_token" in res.json()

def test_queue_creation_with_retry_policy():
    headers = get_auth_headers()
    # Create Organization
    res = client.post("/api/v1/organizations", json={"name": "Org 1", "slug": "org-1"}, headers=headers)
    org_id = res.json()["id"]

    # Create Project
    res = client.post("/api/v1/projects", json={"name": "Proj 1", "organization_id": org_id}, headers=headers)
    proj_id = res.json()["id"]

    # Create Queue with Linear Retry Policy
    res = client.post("/api/v1/queues", json={
        "name": "stream-queue",
        "project_id": proj_id,
        "max_retries": 3,
        "concurrency_limit": 2,
        "retry_policy": {
            "strategy": "LINEAR",
            "base_delay": 5,
            "max_delay": 30
        }
    }, headers=headers)
    
    assert res.status_code == 201
    q_data = res.json()
    assert q_data["name"] == "stream-queue"
    assert q_data["concurrency_limit"] == 2
    assert q_data["retry_policy"]["strategy"] == "LINEAR"
    assert q_data["retry_policy"]["base_delay"] == 5

def test_atomic_polling_and_concurrency_boundaries():
    headers = get_auth_headers()
    # Create Org, Project, Queue
    res = client.post("/api/v1/organizations", json={"name": "Org 1", "slug": "org-1"}, headers=headers)
    org_id = res.json()["id"]
    res = client.post("/api/v1/projects", json={"name": "Proj 1", "organization_id": org_id}, headers=headers)
    proj_id = res.json()["id"]
    
    # Queue with concurrency limit = 1
    res = client.post("/api/v1/queues", json={
        "name": "limit-queue",
        "project_id": proj_id,
        "concurrency_limit": 1,
        "max_retries": 3
    }, headers=headers)
    queue_id = res.json()["id"]

    # Register worker
    client.post("/api/v1/workers", json={"id": "worker-1", "name": "Worker 1"})

    # Submit 2 jobs
    client.post("/api/v1/jobs", json={"queue_id": queue_id, "payload": {"data": "job-1"}}, headers=headers)
    client.post("/api/v1/jobs", json={"queue_id": queue_id, "payload": {"data": "job-2"}}, headers=headers)

    # Poll Job 1
    res = client.post("/api/v1/workers/poll?worker_id=worker-1")
    assert res.status_code == 200
    assert res.json() is not None
    job_1_id = res.json()["id"]

    # Poll again - should return None because queue concurrency limit is 1, and job-1 is active (CLAIMED)
    res = client.post("/api/v1/workers/poll?worker_id=worker-1")
    assert res.status_code == 200
    assert res.json() is None

    # Complete job 1
    client.post(f"/api/v1/workers/jobs/{job_1_id}/complete?worker_id=worker-1")

    # Now poll again - should return job-2
    res = client.post("/api/v1/workers/poll?worker_id=worker-1")
    assert res.status_code == 200
    assert res.json() is not None
    assert res.json()["payload"]["data"] == "job-2"

def test_exponential_backoff_retry_routing():
    headers = get_auth_headers()
    # Setup
    res = client.post("/api/v1/organizations", json={"name": "Org 1", "slug": "org-1"}, headers=headers)
    org_id = res.json()["id"]
    res = client.post("/api/v1/projects", json={"name": "Proj 1", "organization_id": org_id}, headers=headers)
    proj_id = res.json()["id"]
    
    # Queue with Exponential Retry Policy, max_retries = 2
    res = client.post("/api/v1/queues", json={
        "name": "backoff-queue",
        "project_id": proj_id,
        "max_retries": 2,
        "retry_policy": {
            "strategy": "EXPONENTIAL",
            "base_delay": 4,
            "max_delay": 60
        }
    }, headers=headers)
    queue_id = res.json()["id"]

    # Submit job
    res = client.post("/api/v1/jobs", json={"queue_id": queue_id, "payload": {"data": "fail-job"}}, headers=headers)
    job_id = res.json()["id"]

    # Register worker
    client.post("/api/v1/workers", json={"id": "worker-2", "name": "Worker 2"})

    # Claim & Fail 1st time
    client.post("/api/v1/workers/poll?worker_id=worker-2")
    res = client.post(f"/api/v1/workers/jobs/{job_id}/fail?worker_id=worker-2&error_message=Timeout")
    job_data = res.json()
    assert job_data["status"] == "SCHEDULED"
    assert job_data["retries_left"] == 1
    
    # Verify exponential delay calculation: base_delay * (2 ** (attempt - 1))
    # attempt = 1, delay = 4 * (2 ** 0) = 4 seconds.
    scheduled_at = datetime.fromisoformat(job_data["scheduled_at"].replace('Z', ''))
    now = datetime.utcnow()
    diff = (scheduled_at - now).total_seconds()
    assert 2 <= diff <= 6

def test_dlq_redirection_on_depleted_retries():
    headers = get_auth_headers()
    # Setup
    res = client.post("/api/v1/organizations", json={"name": "Org 1", "slug": "org-1"}, headers=headers)
    org_id = res.json()["id"]
    res = client.post("/api/v1/projects", json={"name": "Proj 1", "organization_id": org_id}, headers=headers)
    proj_id = res.json()["id"]
    
    # Create DLQ queue first
    res = client.post("/api/v1/queues", json={"name": "dlq-queue", "project_id": proj_id}, headers=headers)
    dlq_id = res.json()["id"]

    # Create primary queue linked to DLQ, max_retries = 1
    res = client.post("/api/v1/queues", json={
        "name": "primary-queue",
        "project_id": proj_id,
        "max_retries": 1,
        "dlq_queue_id": dlq_id
    }, headers=headers)
    primary_id = res.json()["id"]

    # Submit job
    res = client.post("/api/v1/jobs", json={"queue_id": primary_id, "payload": {"data": "fail-permanently"}}, headers=headers)
    job_id = res.json()["id"]

    # Register worker
    client.post("/api/v1/workers", json={"id": "worker-3", "name": "Worker 3"})

    # Claim & Fail job
    client.post("/api/v1/workers/poll?worker_id=worker-3")
    res = client.post(f"/api/v1/workers/jobs/{job_id}/fail?worker_id=worker-3&error_message=FatalError")
    
    job_data = res.json()
    assert job_data["status"] == "FAILED"
    assert job_data["retries_left"] == 0

    # Verify a new job has been enqueued in the DLQ (dlq_id) carrying the payload
    res = client.get(f"/api/v1/jobs?queue_id={dlq_id}", headers=headers)
    dlq_jobs = res.json()
    assert len(dlq_jobs) == 1
    assert dlq_jobs[0]["payload"]["data"] == "fail-permanently"
    assert "FatalError" in dlq_jobs[0]["error_message"]
