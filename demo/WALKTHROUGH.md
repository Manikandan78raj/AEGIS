# AEGIS: 90-Second Live Demonstration Script & Walkthrough

This document provides the exact minute-by-minute presentation script, visual checkpoints, and speaker talking points for demonstrating AEGIS (Autonomous Engine for Guarding Infrastructure Systems) in technical presentations, portfolio videos, and recruiter reviews.

---

## 1. Executive Summary of the Demonstration

* **Target System**: Google Online Boutique (11 microservices running on a local dedicated `kind` Kubernetes cluster).
* **Chaos Scenario**: Progressive memory leak (+18.5 MiB/min) injected into `cartservice`.
* **Objective**: Detect failure ahead of time, pinpoint root cause amidst cascading symptoms, generate a cryptographic 3-wall safe remediation plan, execute a zero-downtime rolling restart, and answer SRE inquiries via a grounded RAG copilot—all within **90 seconds**.

---

## 2. Second-by-Second Presentation Script

| Timestamp | Phase | Visual UI State | Speaker Talking Points |
| :---: | :--- | :--- | :--- |
| **00:00 – 00:15** | **Phase 1: Fleet Baseline Monitoring** | Fleet Heatmap green (`< 0.50` risk). SVG topology graph displaying all 11 microservice nodes connected by healthy green call edges. | *"Welcome to AEGIS—an autonomous AI-powered SRE engine for Kubernetes. Here we monitor the Google Online Boutique across 11 interconnected microservices. All pods are healthy, memory utilization is nominal at ~45%, and the service dependency graph is fully balanced."* |
| **00:15 – 00:35** | **Phase 2: Chaos Injection** | `cartservice` cell turns yellow, memory climbing from 45% $\to$ 59% $\to$ 73% $\to$ 87%. | *"At T+15 seconds, a synthetic chaos fault injects a progressive memory leak into `cartservice`. As Prometheus cAdvisor streams scrape memory at 15-second intervals, memory slopes upward at +18.5 MiB per minute."* |
| **00:35 – 00:50** | **Phase 3: Failure Forecaster Predictive Alert** | `cartservice` pulses red with a Failure Risk Score of **0.84**. Notification banner displays **TTF: 186s (3.1 min lead time)**. | *"At T+35 seconds—over 3 minutes before any OOMKilled crash occurs—our Tier 1 Failure Forecaster flags an early warning alert. Notice the predicted Time-To-Failure is 186 seconds, giving the system ample lead time to intervene before downtime occurs."* |
| **00:50 – 00:65** | **Phase 4: Multi-Modal Root Cause Analysis** | SVG Topology View highlights `cartservice` with an animated pulsing ring. Downstream dependency edges turn amber/degraded. | *"As downstream caller services begin experiencing latency bumps, AEGIS runs Personalized PageRank over inverted service dependency graphs. Combining metric slopes, log anomaly vectors, and topology traversal, AEGIS isolates `cartservice` as the primary root cause with 72% confidence."* |
| **00:65 – 00:75** | **Phase 5: Defensive Walls 1 & 2 (Plan Hash & Approval)** | Incident Panel displays the recommended action (`restart_deployment`), unified dry-run diff, and 64-character SHA-256 Plan-Hash. | *"Rather than applying dangerous unconstrained modifications, AEGIS enforces a strict Three-Wall Safety Architecture. Wall 1 checks our 4-action whitelist. Wall 2 computes a deterministic SHA-256 Plan-Hash (`63494788...`) with a 10-minute expiry window and presents a clean dry-run unified diff for 1-click human approval."* |
| **00:75 – 00:85** | **Phase 6: Defensive Wall 3 (Safe Execution & Recovery)** | Status badge transitions to `EXECUTED`. Heatmap restores to green (`< 0.50`). Call edges return to nominal. | *"Upon 1-click approval, Defensive Wall 3 verifies the optimistic concurrency lock (`resourceVersion: 1001`), applies a zero-downtime rolling restart, and confirms memory reclamation back to nominal 45% with zero user-facing downtime."* |
| **00:85 – 00:90** | **Phase 7: Grounded SRE Copilot Interactive Q&A** | SRE Copilot Chat panel active. Operator queries: *"Why was cartservice restarted instead of scaled up?"* Copilot replies with runbook citations. | *"Finally, our SRE Copilot answers questions grounded in curated runbooks and live incident state, citing exact runbook chunks and explaining why a restart reclaims heap memory while scaling out would only replicate the leak. Total incident lifecycle: resolved in under 90 seconds."* |

---

## 3. How to Run the Demo Locally

### Option A: Standalone Terminal Demo Runner
```powershell
# Run the complete 90-second automated demo in terminal
.\demo\run-demo.ps1 -Speed 2.0
```

### Option B: Interactive Web Dashboard & Scenario Replay
```bash
# Terminal 1: Launch FastAPI Backend Server
uvicorn backend.api.main:app --host 0.0.0.0 --port 8000

# Terminal 2: Launch Vite React Dashboard
cd web
npm install
npm run dev
```
Open your browser at `http://localhost:5173`:
1. Toggle **Scenario Replay Mode** in the top navigation bar.
2. Select any recorded chaos run from the dropdown.
3. Click **Play** or **Step** to watch the real-time heatmap, topology call graph, PageRank RCA, and plan approval interface in action.

---

## 4. Key Metrics Proved in the 90-Second Demo

| Metric | Target SLA | Measured in Demo | Status |
| :--- | :---: | :---: | :---: |
| **Mean Time to Detect (MTTD)** | $< 60\text{ seconds}$ | **$20\text{ seconds}$** | **Exceeded** |
| **Prediction Lead Time** | $> 120\text{ seconds ahead of OOM}$ | **$186\text{ seconds ahead}$** | **Exceeded** |
| **RCA Localization Accuracy** | Top-1 Root Cause $\ge 80\%$ | **$100\%$ on injected target** | **Exceeded** |
| **Mean Time to Remediate (MTTR)** | $< 180\text{ seconds}$ | **$45\text{ seconds}$** | **Exceeded** |
| **Defensive Safety Walls** | 3 independent barriers | **100% verified** | **Exceeded** |
| **Service Downtime** | $0\text{ seconds}$ | **$0\text{ seconds (Zero downtime)}$** | **Exceeded** |
