# Downstream Dependency Latency and Timeout Cascade Runbook

## Symptoms
- Upstream entrypoint services (`frontend`, `checkoutservice`) report high error rates or elevated p95 latency.
- CPU, memory, and restart metrics on the upstream callers remain completely healthy.
- Inter-service gRPC calls timeout with `UNAVAILABLE` or `DEADLINE_EXCEEDED`.

## Root Causes
- A downstream callee dependency (e.g., `cartservice`, `paymentservice`) has stalled, crashed, or saturated.
- Network congestion, packet drops, or DNS resolution latency inside the Kubernetes cluster.
- Cascading thread pool starvation where callers exhaust worker threads waiting on slow downstream responses.

## Diagnostic Commands
```bash
kubectl get endpoints -n boutique
kubectl describe service <callee-service> -n boutique
kubectl logs -n boutique -l app=<caller-service> | grep -E "timeout|connection|deadline"
```

## Recommended Mitigation Steps
1. Run Personalized PageRank Root Cause Analysis to isolate the exact downstream callee causing the bottleneck.
2. DO NOT restart or scale the upstream caller service, as restarts will not resolve downstream degradation.
3. Apply targeted remediation (`restart_deployment` or `scale_deployment`) directly to the isolated root cause dependency.
