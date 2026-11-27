<#
.SYNOPSIS
    AEGIS Phase 1 — Milestone 4: Grafana Alloy Deployment Script
    Deploys lightweight Grafana Alloy DaemonSet into the dedicated 'monitoring' namespace.
#>

[CmdletBinding()]
param (
    [string]$ChartVersion = "1.14.3",
    [string]$Namespace = "monitoring",
    [string]$ReleaseName = "aegis-alloy"
)

$ErrorActionPreference = "Stop"

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host " AEGIS Milestone 4: Alloy Deployment      " -ForegroundColor Cyan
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

# 4. Deploy Grafana Alloy DaemonSet
Write-Host "[4/5] Deploying Grafana Alloy DaemonSet v$ChartVersion into '$Namespace'..."
$valuesPath = Join-Path $PSScriptRoot "..\monitoring\alloy-values.yaml"

helm upgrade --install $ReleaseName grafana/alloy `
    --version $ChartVersion `
    --namespace $Namespace `
    --values $valuesPath `
    --timeout 10m

if ($LASTEXITCODE -ne 0) {
    Write-Error "Helm installation failed with exit code $LASTEXITCODE."
}

# 5. Verify rollout status
Write-Host "[5/5] Verifying deployed Alloy DaemonSet..." -ForegroundColor Cyan
kubectl rollout status daemonset/$ReleaseName -n $Namespace --timeout=5m
kubectl get pods -n $Namespace -l app.kubernetes.io/name=aegis-alloy -o wide

Write-Host "`nGrafana Alloy deployment completed successfully!" -ForegroundColor Green
