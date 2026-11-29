# High CPU Throttling and Latency Saturation Runbook

## Symptoms
- `cpu_throttling_ratio` exceeding 40% (high proportion of throttled CFS runtime periods).
- Service `p95_latency_ms` degrading beyond 500ms under high request rates.
- Upstream callers experiencing HTTP 504 Gateway Timeouts or gRPC DeadlineExceeded errors.

## Root Causes
- Traffic surges or request bursts exceeding single-replica processing capacity.
- Inefficient algorithmic loops, synchronous blocking I/O, or serialization bottlenecks.
- Kubernetes CPU limits set too aggressively relative to concurrent workload requirements.

## Diagnostic Commands
```bash
kubectl top pods -n boutique -l app=<service>
kubectl describe deployment/<service> -n boutique | grep -A 5 "Limits:"
kubectl logs -n boutique -l app=<service> --tail=50
```

## Recommended Mitigation Steps
1. Horizontally scale the deployment by adding +1 or +2 replicas (bounded up to 5 replicas):
   `kubectl scale deployment/<service> -n boutique --replicas=<current + 1>`
2. Monitor service p95 latency and CPU throttling across all replicas for 2-3 minutes to verify recovery.
3. If throttling persists after scaling, inspect downstream dependency bottlenecks using Root Cause Analysis.
