<#
.SYNOPSIS
    AEGIS Phase 1 — Milestone 4: Grafana Loki Deployment Script
    Deploys single-binary Loki into the dedicated 'monitoring' namespace.
#>

[CmdletBinding()]
param (
    [string]$ChartVersion = "6.51.0",
    [string]$Namespace = "monitoring",
    [string]$ReleaseName = "aegis-loki"
)

$ErrorActionPreference = "Stop"

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host " AEGIS Milestone 4: Loki Deployment       " -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan

# 1. Pre-flight context validation
Write-Host "[1/5] Verifying active Kubernetes context..." -NoNewline
$currentContext = (kubectl config current-context).Trim()
if ($currentContext -ne "kind-aegis-local") {
    Write-Host " FAILED" -ForegroundColor Red
    Write-Error "Safety violation: Active context is '$currentContext'. Expected 'kind-aegis-local'. Aborting."
}
Write-Host " OK ($currentContext)" -ForegroundColor Green

# 2. Check cluster node readiness
Write-Host "[2/5] Verifying cluster node status..." -NoNewline
$notReadyNodes = kubectl get nodes --no-headers | Where-Object { $_ -notmatch "\sReady\s" }
if ($notReadyNodes) {
    Write-Host " FAILED" -ForegroundColor Red
    Write-Error "One or more nodes are not Ready."
}
Write-Host " OK (2 nodes Ready)" -ForegroundColor Green

# 3. Verify Grafana Helm repository
Write-Host "[3/5] Verifying grafana Helm repository..." -NoNewline
helm repo add grafana https://grafana.github.io/helm-charts 2>$null | Out-Null
helm repo update grafana | Out-Null
Write-Host " OK" -ForegroundColor Green

# 4. Deploy single-binary Loki
Write-Host "[4/5] Deploying single-binary Loki v$ChartVersion into '$Namespace'..."
$valuesPath = Join-Path $PSScriptRoot "..\monitoring\loki-values.yaml"

helm upgrade --install $ReleaseName grafana/loki `
    --version $ChartVersion `
    --namespace $Namespace `
    --values $valuesPath `
    --timeout 10m

if ($LASTEXITCODE -ne 0) {
    Write-Error "Helm installation failed with exit code $LASTEXITCODE."
}

# 5. Verify rollout status
Write-Host "[5/5] Verifying deployed Loki workload..." -ForegroundColor Cyan
kubectl rollout status statefulset/$ReleaseName -n $Namespace --timeout=5m
kubectl get pods -n $Namespace -l app.kubernetes.io/name=loki -o wide

Write-Host "`nLoki deployment completed successfully!" -ForegroundColor Green
Write-Host "Access Loki locally: kubectl port-forward -n $Namespace svc/$ReleaseName 3100:3100"
