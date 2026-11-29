# Deploy and verify Kubernetes ValidatingAdmissionPolicy for AEGIS Wall 3
param(
    [string]$Context = "kind-aegis-local"
)

$ErrorActionPreference = "Stop"

Write-Host ">>> Verifying active Kubernetes context: $Context" -ForegroundColor Cyan
$currentCtx = kubectl config current-context
if ($currentCtx -ne $Context) {
    Write-Error "Safety Lock: Current context '$currentCtx' does not match required '$Context'."
}

Write-Host ">>> Applying ValidatingAdmissionPolicy and Binding..." -ForegroundColor Cyan
kubectl apply -f "$PSScriptRoot/../admission/validating-policy.yaml"

Write-Host ">>> Verifying ValidatingAdmissionPolicy status..." -ForegroundColor Cyan
kubectl get validatingadmissionpolicy aegis-remediation-guard
kubectl get validatingadmissionpolicybinding aegis-remediation-guard-binding

Write-Host ">>> Defensive Wall 3 admission policies successfully established." -ForegroundColor Green
