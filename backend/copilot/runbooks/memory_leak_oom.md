# Memory Leak and Pod OOMKilled Runbook

## Symptoms
- Monotonically increasing `memory_working_set_bytes` over sliding 5-10 minute windows.
- `memory_percent` exceeding 85% of configured limit.
- Memory slope rate exceeding 100 KiB/s (or > 15 MiB/min).
- Kubernetes pod terminations with exit code 137 (`OOMKilled`) and increasing restart counts.

## Root Causes
- Unbounded in-memory caching or session storage without TTL or eviction policies.
- Connection leaks in gRPC or database client connection pools.
- Heap fragmentation or circular reference leaks in long-running container runtimes.

## Diagnostic Commands
```bash
kubectl top pods -n boutique -l app=<service>
kubectl describe pod -n boutique -l app=<service> | grep -E "Exit Code|Last State|OOMKilled"
kubectl logs -n boutique -l app=<service> --previous --tail=100
```

## Recommended Mitigation Steps
1. Execute a zero-downtime rolling restart of the deployment to clear working set memory:
   `kubectl rollout restart deployment/<service> -n boutique`
2. Verify rollout status until new replacement pods report Ready:
   `kubectl rollout status deployment/<service> -n boutique --timeout=60s`
3. If memory saturation recurs immediately after restart under normal traffic, scale replicas by +1 to distribute load.
