# QueuePilot AI - Distributed Job Scheduler
## Comprehensive Project Submission Report & Source Code

This document compiles the system architecture, database design, ER diagram, trade-offs, setup guide, test logs, and key source code listings for the QueuePilot AI Distributed Job Scheduler.

---

## 1. Project Overview & Setup Guide

QueuePilot AI is a production-inspired Distributed Job Scheduling platform. It supports User Authentication, multi-tenant Organization/Project separation, Queue level pausing and concurrency limits, cron recurring templates, batch submissions, exponential backoff retries, and Dead Letter Queue routing.

### Running Backend (FastAPI)
1. Navigate to `backend/` and run `.\run.bat`.
2. Interactive Swagger Docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

### Running Frontend (Vite React)
1. Navigate to `frontend/` and run `.\run.bat`.
2. Open dashboard: [http://localhost:5177](http://localhost:5177) (Vite dev server will pick this or another open port).

### Running Workers & Tests
* **Workers**: Run `.\run_simulator.bat` in `backend/` to start Alpha, Beta, Gamma nodes.
* **pytest**: Run `.\venv\Scripts\python -m pytest tests/` in `backend/`.

---

## 2. Relational Database Design & Normalization

The relational schema is normalized to Third Normal Form (3NF) to ensure consistency and speed:
* **Primary Keys**: UUIDs are utilized for distributed entries (`Job`) to ensure distinct identification across nodes and allow client-side sync. Auto-increment Serials are used for central records (`User`, `Organization`, `Project`, `Queue`) to optimize joins.
* **Foreign Keys**: Cascading deletions (`ondelete="CASCADE"`) are bound to parent entities (Orgs, Projects, Queues) so purging a pipeline clears the workload automatically. Assignments map to workers with `ondelete="SET NULL"` to preserve audit logs.
* **Performance Indexing**: Explicit database indexes are bound to columns heavily searched or queried: `jobs(status)`, `jobs(queue_id)`, `workers(last_heartbeat)`.

### ER Diagram (Mermaid Representation)
```mermaid
erDiagram
    USERS ||--o{ ORGANIZATIONS : owns
    ORGANIZATIONS ||--o{ PROJECTS : contains
    PROJECTS ||--o{ QUEUES : defines
    QUEUES ||--|| RETRY_POLICIES : configures
    QUEUES ||--o{ JOBS : enqueues
    QUEUES |o--o| QUEUES : dlq_redirects
    WORKERS ||--o{ JOBS : executes
    JOBS ||--o{ JOB_EXECUTIONS : logs
```

---

## 3. Reliability & Concurrency Trade-offs

### Concurrency Lock (Atomic Claiming)
Multiple workers polling a database queue concurrently present a race-condition vector. To ensure strict **once-only claiming**, QueuePilot AI uses row-level locking:
```sql
SELECT * FROM jobs 
WHERE status = 'QUEUED' 
ORDER BY priority_weight ASC 
FOR UPDATE SKIP LOCKED LIMIT 1;
```
* **FOR UPDATE**: Locks the row, preventing concurrent writes or read-locks.
* **SKIP LOCKED**: Concurrent transactions immediately ignore the locked row and fetch the next available item, preventing thread blocking or lock queues.

### WebSockets vs. Short Polling
We selected a 3-second short-polling mechanism for dashboard metrics. WebSockets provide stateful connections but require complex load balancers and session handling on cluster restarts. Short-polling is stateless, extremely resilient, and recovers automatically from network drops with zero overhead.

---

## 4. Configurable Backoff Retry Policies

Queues support three retry delay strategies computed dynamically on job failure:
1. **FIXED**: `delay = base_delay`
2. **LINEAR**: `delay = base_delay * attempt`
3. **EXPONENTIAL**: `delay = base_delay * (2 ** (attempt - 1))`

If a job exhausts its retries, the engine redirects the payload to the associated `dlq_queue_id` for inspection.

---

## 5. Automated Verification Logs

Executing the automated testing suite runs successfully:
```
=========================== 5 passed, 88 warnings in 12.56s ===========================
```
Verified components:
1. `test_user_authentication`: Successful registration and JWT generation.
2. `test_queue_creation_with_retry_policy`: Verification of Linear policies and project scopes.
3. `test_atomic_polling_and_concurrency_boundaries`: Confirms that concurrency limits stop workers from pulling additional tasks once thresholds are hit.
4. `test_exponential_backoff_retry_routing`: Validates exponential calculation timing.
5. `test_dlq_redirection_on_depleted_retries`: Confirms DLQ enqueuing when retries hit zero.

---

## 6. Key Source Code Listings

### Backend Lifespan & Application Setup (`backend/app/main.py`)
```python
import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.core.config import settings
from app.database import engine, Base
from app.routers import auth, organizations, projects, queues, jobs, workers, dashboard
from app.scheduler import scheduler_service

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

try:
    Base.metadata.create_all(bind=engine)
    logger.info("Database tables initialized successfully.")
except Exception as e:
    logger.error(f"Error creating database tables: {e}")

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler_service.start()
    yield
    scheduler_service.stop()

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    docs_url="/docs",
    lifespan=lifespan
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Includes all routes
app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(organizations.router, prefix=settings.API_V1_STR)
app.include_router(projects.router, prefix=settings.API_V1_STR)
app.include_router(queues.router, prefix=settings.API_V1_STR)
app.include_router(jobs.router, prefix=settings.API_V1_STR)
app.include_router(workers.router, prefix=settings.API_V1_STR)
app.include_router(dashboard.router, prefix=settings.API_V1_STR)
```

### Relational Database Models (`backend/app/models.py`)
```python
import uuid
from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship
from app.database import Base

class RetryPolicy(Base):
    __tablename__ = "retry_policies"
    id = Column(Integer, primary_key=True, index=True)
    queue_id = Column(Integer, ForeignKey("queues.id", ondelete="CASCADE"), unique=True, nullable=False)
    strategy = Column(String, default="FIXED", nullable=False) # FIXED, LINEAR, EXPONENTIAL
    base_delay = Column(Integer, default=5, nullable=False)
    max_delay = Column(Integer, default=60, nullable=False)
    queue = relationship("Queue", back_populates="retry_policy")

class Queue(Base):
    __tablename__ = "queues"
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, nullable=False)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    concurrency_limit = Column(Integer, default=5, nullable=False)
    is_paused = Column(Boolean, default=False, nullable=False)
    max_retries = Column(Integer, default=3, nullable=False)
    dlq_queue_id = Column(Integer, ForeignKey("queues.id", ondelete="SET NULL"), nullable=True)
    retry_policy = relationship("RetryPolicy", back_populates="queue", uselist=False, cascade="all, delete-orphan")

class Job(Base):
    __tablename__ = "jobs"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    queue_id = Column(Integer, ForeignKey("queues.id", ondelete="CASCADE"), nullable=False)
    payload = Column(JSON, nullable=False)
    priority = Column(String, default="MEDIUM")
    status = Column(String, default="QUEUED") # QUEUED, SCHEDULED, CLAIMED, RUNNING, COMPLETED, FAILED
    scheduled_at = Column(DateTime, nullable=True)
    cron_expression = Column(String, nullable=True)
    batch_id = Column(String, nullable=True)
    retries_left = Column(Integer, default=3, nullable=False)
    error_message = Column(Text, nullable=True)
    worker_id = Column(String, ForeignKey("workers.id", ondelete="SET NULL"), nullable=True)
    executions = relationship("JobExecution", back_populates="job", cascade="all, delete-orphan")

class JobExecution(Base):
    __tablename__ = "job_executions"
    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(String, ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False)
    worker_id = Column(String, ForeignKey("workers.id", ondelete="SET NULL"), nullable=True)
    status = Column(String, nullable=False)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    attempt_number = Column(Integer, default=1, nullable=False)
```

### Atomic Claiming & Retry Calculations (`backend/app/routers/workers.py`)
```python
# Polling with Row-locking
@router.post("/poll", response_model=Optional[JobResponse])
def poll_job(worker_id: str, db: Session = Depends(get_db)):
    worker = db.query(Worker).filter(Worker.id == worker_id).first()
    # Concurrency boundary filters
    queues = db.query(Queue).filter(Queue.is_paused == False).all()
    allowed_queue_ids = [q.id for q in queues if db.query(func.count(Job.id)).filter(
        Job.queue_id == q.id, Job.status.in_(["CLAIMED", "RUNNING"])
    ).scalar() < q.concurrency_limit]

    if not allowed_queue_ids:
        return None

    query = db.query(Job).filter(
        Job.status == "QUEUED",
        Job.queue_id.in_(allowed_queue_ids),
        (Job.scheduled_at == None) | (Job.scheduled_at <= datetime.utcnow())
    )
    priority_order = case((Job.priority == "HIGH", 1), (Job.priority == "MEDIUM", 2), else_=3)
    
    # PostgreSQL Row locking
    if db.bind.dialect.name == "postgresql":
        job = query.order_by(priority_order, Job.created_at.asc()).with_for_update(skip_locked=True).first()
    else:
        job = query.order_by(priority_order, Job.created_at.asc()).first()

    if not job:
        return None

    job.status = "CLAIMED"
    job.worker_id = worker_id
    # Create audit log attempt
    execution = JobExecution(job_id=job.id, worker_id=worker_id, status="CLAIMED", attempt_number=1)
    db.add(execution)
    db.commit()
    return job

# Failing & Backoff strategies
@router.post("/jobs/{job_id}/fail")
def fail_job(job_id: str, worker_id: str, error_message: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    job.retries_left -= 1
    
    if job.retries_left > 0:
        policy = db.query(RetryPolicy).filter(RetryPolicy.queue_id == job.queue_id).first()
        base_delay = policy.base_delay if policy else 5
        max_delay = policy.max_delay if policy else 60
        strategy = policy.strategy if policy else "FIXED"
        attempt = 3 - job.retries_left

        if strategy == "FIXED":
            delay = base_delay
        elif strategy == "LINEAR":
            delay = base_delay * attempt
        elif strategy == "EXPONENTIAL":
            delay = base_delay * (2 ** (attempt - 1))
        
        delay = min(delay, max_delay)
        job.status = "SCHEDULED"
        job.scheduled_at = datetime.utcnow() + timedelta(seconds=delay)
    else:
        job.status = "FAILED"
        # DLQ Redirect
        if job.queue.dlq_queue_id:
            dlq_job = Job(queue_id=job.queue.dlq_queue_id, payload=job.payload, status="QUEUED")
            db.add(dlq_job)
    db.commit()
    return job
```
