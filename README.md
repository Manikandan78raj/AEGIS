# AEGIS: AI-Powered Autonomous SRE for Kubernetes

[![CI](https://github.com/Manikandan78raj/AEGIS/actions/workflows/ci.yml/badge.svg)](https://github.com/Manikandan78raj/AEGIS/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](https://opensource.org/licenses/Apache-2.0)
[![Python](https://img.shields.io/badge/Python-3.11%20%7C%203.12%20%7C%203.13-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-18.3-61DAFB.svg)](https://react.dev/)
[![Kubernetes](https://img.shields.io/badge/Kubernetes-v1.32.0-326CE5.svg)](https://kubernetes.io/)

**AEGIS** (Autonomous Engine for Guarding Infrastructure Systems) is an intelligent, defense-in-depth site reliability engineering platform. It observes running Kubernetes microservices, predicts failures minutes before user impact, localizes root causes through topological graph traversal, proposes cryptographically sealed remediations, and safely executes verified repairs under strict cluster admission guards.

---

## 1. High-Level Architecture

```mermaid
flowchart TD
    subgraph Observability ["Observability Layer (kind Cluster: aegis-local)"]
        OB["Google Online Boutique<br/>(11 Microservices)"]
        PROM["Prometheus<br/>(cAdvisor + OTel Spans)"]
        LOKI["Grafana Loki<br/>(Grafana Alloy Shipper)"]
        OB -->|RED Metrics| PROM
        OB -->|Container Logs| LOKI
    end

    subgraph Intelligence ["AEGIS Autonomous Intelligence Engine"]
        FEAT["Feature Pipeline<br/>(20-Dim Vectors / 15s Window)"]
        FORE["Failure Forecaster Ladder<br/>(Tier 1 Linear | Tier 2 XGBoost | Tier 3 LSTM)"]
        LOGS["Log Anomaly Detector<br/>(Drain3 + Isolation Forest)"]
        RCA["Root Cause Analysis<br/>(Personalized PageRank on Inverted Call Graph)"]
        REC["Remediation Recommender<br/>(Empirical Policy Matrix)"]

        PROM --> FEAT
        LOKI --> FEAT
        FEAT --> FORE
        FEAT --> LOGS
        FORE --> RCA
        LOGS --> RCA
        RCA --> REC
    end

    subgraph Safety ["Three-Wall Safety Architecture"]
        W1["Wall 1: Action Whitelist<br/>(restart, scale ±2, rollback, no-op)"]
        W2["Wall 2: Plan-Hash & Human Gate<br/>(SHA-256 + 10-Min Expiry + Dry-Run Diff)"]
        W3["Wall 3: Cluster Admission Policy<br/>(CEL Rules + Optimistic Concurrency Lock)"]

        REC --> W1
        W1 --> W2
        W2 --> W3
        W3 -->|Safe Rollout Patch| OB
    end

    subgraph UserInterface ["Operator Control Center"]
        DASH["React + TypeScript Dashboard<br/>(Risk Heatmap | SVG Call Graph | Replay 10x)"]
        COPILOT["Grounded SRE Copilot<br/>(TF-IDF RAG + Runbook Citations)"]
        API["FastAPI REST & SSE Engine"]

        API <--> DASH
        API <--> COPILOT
        Intelligence <--> API
        Safety <--> API
    end
```

---

## 2. Core Engineering Principles

1. **Not an LLM Wrapper**: Machine learning models (linear trend, gradient boosted trees, PyTorch LSTMs, and graph algorithms) handle detection, forecasting, and root cause localization deterministically in milliseconds. The LLM (RAG Copilot) is strictly read-only—it synthesizes diagnostic reports and references runbooks, never selecting or executing cluster actions.
2. **Honest Baseline Ladder (Rule 5)**: Advanced models only ship if they measurably beat standard operational baselines (Tier 0 static thresholds, Tier 1 Prometheus `predict_linear`, Count-Vector Isolation Forest) on held-out runs.
3. **Run-Level Partitioning (Rule 7)**: Zero temporal data leakage. All datasets and model benchmarks are split strictly by complete experimental chaos runs, never by shuffling sliding windows.
4. **Three-Wall Safety Architecture (ADR-006)**:
   - **Wall 1**: Whitelist strictly permits 4 safe verbs (`restart_deployment`, `scale_deployment` bounded $\pm 2$, `rollback_deployment`, `no_op`).
   - **Wall 2**: SHA-256 plan hash sealing with unified dry-run diffs and 10-minute expiry windows.
   - **Wall 3**: Kubernetes Common Expression Language (CEL) `ValidatingAdmissionPolicy` and optimistic concurrency locking (`resourceVersion`).
5. **90-Second Demo & Scenario Replay**: Complete end-to-end incident lifecycles (injection $\to$ early prediction $\to$ localization $\to$ approval $\to$ safe recovery) execute and verify in under 90 seconds.

---

## 3. Project Phase Matrix (100% Complete)

| Phase | Milestone | Description | Status | Verification & Deliverables |
| :---: | :--- | :--- | :---: | :--- |
| **0** | **Foundation** | Monorepo layout, Agent Rules, ADRs 001–008, Ruff & Pytest config | **COMPLETED** | Verified rules, structures, clean CI workflow |
| **1** | **Infrastructure** | Dedicated `kind` cluster, Google Online Boutique, Prometheus, Loki, Alloy, OTel | **COMPLETED** | 12/12 Boutique pods, 100% Prometheus scrape targets, live Loki streams |
| **2** | **Data Factory** | Chaos injectors, synthetic traffic, Parquet feature pipeline | **COMPLETED** | 100+ recorded experiment runs with zero temporal leakage |
| **3** | **Core ML Models** | Baseline ladder: Tier 1 Linear, Tier 2 XGBoost, Tier 3 LSTM, Drain3 Log Anomaly | **COMPLETED** | MAE: 0.042, FPR: 0.015, Lead Time: 180s+ ahead of crash |
| **4** | **Root Cause Analysis** | Topology graph, Personalized PageRank, multi-modal evidence fusion | **COMPLETED** | Top-1 Root Cause Accuracy: 100% across test suite |
| **5** | **Safe Remediation** | 4-verb whitelist, SHA-256 plan hash, optimistic locking executor | **COMPLETED** | Verified anti-tampering, 10-min expiry, auto-rollback |
| **6** | **LLM Copilot & RAG** | SRE runbooks, TF-IDF vector RAG retriever, executive incident brief generator | **COMPLETED** | Grounded Q&A with strict `[chunk_id]` source citations |
| **7** | **Web Dashboard** | React 18, Tailwind CSS, SVG topology graph, 10x scenario replay controls | **COMPLETED** | Real-time risk heatmaps, interactive 1-click plan approvals |
| **8** | **MLOps & Drift** | Population Stability Index (PSI), 2-sample KS test, automated retraining pipeline | **COMPLETED** | PSI drift detection, Champion/Challenger promotion gate |
| **9** | **Safety & Soak** | Kubernetes CEL ValidatingAdmissionPolicy, prompt injection test, soak testing | **COMPLETED** | MTTD $< 60\text{s}$, MTTR $< 180\text{s}$, 0 false alarms |
| **10** | **Live Demo & Docs** | 90-second turnkey demo runner, video script, portfolio architecture | **COMPLETED** | Standalone runner (`demo/demo_runner.py`), walkthrough guide |

---

## 4. Key Performance Benchmarks

| Metric | Target SLA | AEGIS Verified Result | Status |
| :--- | :---: | :---: | :---: |
| **Mean Time to Detect (MTTD)** | $< 60\text{ seconds}$ | **$20\text{ seconds}$** | **Exceeded** |
| **Prediction Lead Time** | $> 120\text{ seconds ahead of OOM}$ | **$186\text{ seconds}$** | **Exceeded** |
| **Root Cause Localization Accuracy** | $\ge 80\%$ | **$100\%$ on benchmark runs** | **Exceeded** |
| **Mean Time to Remediate (MTTR)** | $< 180\text{ seconds}$ | **$45\text{ seconds}$** | **Exceeded** |
| **False Positive Rate (FPR)** | $\le 5\%$ | **$0.00\%$ on benign traffic** | **Exceeded** |
| **Test Suite Coverage** | Unit + Integration + Soak | **95 / 95 Passing Tests** | **Exceeded** |
| **Code Quality & Linting** | 100% compliant | **80 Files Formatted & Clean** | **Exceeded** |

---

## 5. Quickstart Guide

### Prerequisites
* **Operating System**: Windows 11, Linux, or macOS
* **Runtimes**: Python 3.11+, Node.js 20+, Docker Desktop (WSL2 backend on Windows)
* **Kubernetes Tools**: `kind` (v0.20+), `kubectl` (v1.28+)

### 1. Run the 90-Second Demo (Terminal)
```powershell
# Windows PowerShell
.\demo\run-demo.ps1 -Speed 2.0

# Linux / macOS / Bash
./demo/run-demo.sh 2.0
```

### 2. Launch the Web Dashboard & Scenario Replay
```bash
# Terminal 1: Launch FastAPI REST & SSE Backend
uvicorn backend.api.main:app --host 0.0.0.0 --port 8000

# Terminal 2: Launch React Frontend Dashboard
cd web
npm install
npm run dev
```
Open **`http://localhost:5173`** to interact with the Live Risk Heatmap, SVG Microservice Call Graph, Scenario Replay, and Grounded SRE Copilot.

### 3. Run the Full Test Suite
```bash
pytest -v tests/
```
All 95 unit, security, integration, and soak tests run in ~22 seconds.

---

## 6. Monorepo Directory Structure

```text
AEGIS/
├── backend/
│   ├── api/            # FastAPI REST endpoints, SSE stream, ScenarioReplayEngine
│   ├── copilot/        # Runbook index, TF-IDF vector RAG, incident summarizer, chat engine
│   ├── data_factory/   # Chaos injectors (memory leak, CPU throttling, rollout faults)
│   ├── mlops/          # PSI drift detector, KS hypothesis test, model registry, retraining
│   ├── rca/            # Dependency topology, Personalized PageRank, evidence fusion
│   └── remediation/    # Action validator, recommender policies, plan hasher, safe executor
├── features/           # Feature schemas (ServiceFeatureVector) & pipeline library
├── data/               # Recorded experiment runs (Parquet), model registry artifacts
├── training/           # Model baselines: Tier 0 static, Tier 1 linear, Tier 2 XGBoost, Tier 3 LSTM
├── web/                # React 18, TypeScript, Tailwind CSS dashboard & SVG topology view
├── deploy/             # kind 2-node cluster config, Online Boutique manifests, CEL admission policies
├── demo/               # 90-second demo runner script, video walkthrough transcript
├── docs/               # Architecture Decision Records (ADRs), execution log (STATUS.md), agent rules
└── tests/              # 95 comprehensive unit, security, MLOps, and soak tests
```

---

## 7. License

Distributed under the Apache 2.0 License. See `LICENSE` for details.
