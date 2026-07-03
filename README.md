# QueuePilot AI ✈️ - Distributed Job Scheduler

QueuePilot AI is a production-inspired, highly resilient Distributed Job Scheduling platform. It satisfies all core and advanced expectations of the system design assignment.

---

## 📂 Deliverables Directory Map

To review the specific deliverables requested in the assignment, navigate to:
1. **System Architecture**:
   - **[architecture_diagram.md](file:///C:/Users/HP/.gemini/antigravity/scratch/queuepilot_ai/docs/architecture_diagram.md)**: Diagrams documenting system flow and job lifecycle state machine transitions (`Queued` → `Scheduled` → `Claimed` → `Running` → `Completed/Failed`).
2. **Database Design & ERD**:
   - **[er_diagram.md](file:///C:/Users/HP/.gemini/antigravity/scratch/queuepilot_ai/docs/er_diagram.md)**: Mermaid entity relationship diagram.
   - **[design_decisions.md](file:///C:/Users/HP/.gemini/antigravity/scratch/queuepilot_ai/docs/design_decisions.md)**: In-depth technical write-up describing primary keys, foreign keys, row indexing strategy, cascade behaviors, and database normalization.
3. **Design Trade-offs Document**:
   - Covered comprehensively within **[design_decisions.md](file:///C:/Users/HP/.gemini/antigravity/scratch/queuepilot_ai/docs/design_decisions.md)** (covers SELECT FOR UPDATE SKIP LOCKED vs distributed locks, SQLite fallback constraints, WebSockets vs short polling, etc.).
4. **Automated Unit Tests**:
   - **[test_scheduler.py](file:///C:/Users/HP/.gemini/antigravity/scratch/queuepilot_ai/backend/tests/test_scheduler.py)**: Test suite covering registration, concurrency bounds, atomic claims, exponential backoffs, and Dead Letter Queue enqueues.
5. **API Documentation**:
   - Exposed dynamically via FastAPI Swagger: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

---

## 🚀 Execution & Quickstart

Follow these instructions to spin up the entire system.

### 1. Launch FastAPI Backend
Navigate to the `backend/` directory and run:
```powershell
.\run.bat
```
* **Engine URL**: [http://127.0.0.1:8000](http://127.0.0.1:8000)
* **API Docs**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
* *Note: Will auto-fallback to `queuepilot.db` (SQLite) if PostgreSQL is not active on default credentials.*

### 2. Launch Vite React Frontend
Navigate to the `frontend/` directory and run:
```powershell
.\run.bat
```
* **Dashboard URL**: [http://localhost:5173](http://localhost:5173)

### 3. Launch Simulated Background Workers
To spin up concurrent worker threads (Alpha, Beta, Gamma) that poll, start, complete, or fail tasks:
Navigate to the `backend/` directory and run:
```powershell
.\run_simulator.bat
```

### 4. Execute Automated Unit Tests
To run the automated pytest verification suite:
Navigate to the `backend/` directory and run:
```powershell
.\venv\Scripts\python -m pytest tests/
```

---

## 🧪 Interactive Verification Checklist
1. **Register**: Go to [http://localhost:5173](http://localhost:5173) and sign up.
2. **Workspace**: Go to **Settings** and create an Organization and Project.
3. **Pipeline Config**: Under **Queues**, create a queue named `data-stream`. Configure a **LINEAR** or **EXPONENTIAL** backoff retry policy, and set a **concurrency limit** of `1`.
4. **Pause/Resume**: Click the Pause button on `data-stream`. Enqueue a job. Verify it stays `QUEUED`. Click Resume; watch the simulator pick it up instantly.
5. **Concurrency Verification**: Submit a batch of 5 jobs. With worker threads running, check the dashboard logs. Confirm only `1` job runs at any single time, respecting your concurrency limit.
6. **Retry Backoff & DLQ Audit**:
   - Create a queue `dlq-pipeline`.
   - Edit `data-stream` and configure its **Dead Letter Queue** target to `dlq-pipeline` with max retries `2`.
   - Submit a job with **Simulate Processing Failure** checked.
   - Click the job inside the **Jobs Panel** list to open the **Inspector**. Watch the attempts increment with backoff delay spacing. Once retries run out, observe the job clone enqueued inside `dlq-pipeline` containing the permanent failure traceback logs!
