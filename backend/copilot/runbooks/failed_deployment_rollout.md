# Faulty Deployment and CrashLoopBackOff Runbook

## Symptoms
- Incident onset occurring within 10 minutes of a deployment modification (`seconds_since_last_deploy <= 600s`).
- Immediate elevation of `error_rate` exceeding 5% or sudden pod crashes with `CrashLoopBackOff`.
- Novel log templates mining unhandled runtime exceptions (`NullPointerException`, `panic`, `FATAL`).

## Root Causes
- Bad container image tag or broken application binary pushed to registry.
- Missing or malformed environment variables, ConfigMaps, or gRPC endpoint addresses.
- Incompatible database schema or external API contract changes.

## Diagnostic Commands
```bash
kubectl rollout history deployment/<service> -n boutique
kubectl describe deployment/<service> -n boutique | grep -A 3 "Image:"
kubectl logs -n boutique -l app=<service> --tail=100
```

## Recommended Mitigation Steps
1. Immediately roll back the deployment to the previous known stable revision:
   `kubectl rollout undo deployment/<service> -n boutique`
2. Wait for the rollback rollout status to verify healthy pods are serving traffic:
   `kubectl rollout status deployment/<service> -n boutique --timeout=60s`
3. Audit recent Git commit logs and image tags in the deployment pipeline before attempting re-deployment.
