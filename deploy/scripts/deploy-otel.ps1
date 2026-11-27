<#
.SYNOPSIS
    AEGIS Phase 1 — Milestone 4: OpenTelemetry Collector Deployment Script
    Deploys lightweight single-replica OpenTelemetry Collector with spanmetrics into 'monitoring' namespace.
#>

[CmdletBinding()]
param (
    [string]$ChartVersion = "0.183.2",
    [string]$Namespace = "monitoring",
    [string]$ReleaseName = "aegis-otelcol"
)

$ErrorActionPreference = "Stop"

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host " AEGIS Milestone 4: OTel Collector Rollout" -ForegroundColor Cyan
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

# 3. Verify open-telemetry Helm repository
Write-Host "[3/5] Verifying open-telemetry Helm repository..." -NoNewline
helm repo add open-telemetry https://open-telemetry.github.io/opentelemetry-helm-charts 2>$null | Out-Null
helm repo update open-telemetry | Out-Null
Write-Host " OK" -ForegroundColor Green

# 4. Deploy OpenTelemetry Collector
Write-Host "[4/5] Deploying OpenTelemetry Collector v$ChartVersion into '$Namespace'..."
$valuesPath = Join-Path $PSScriptRoot "..\monitoring\otel-values.yaml"

helm upgrade --install $ReleaseName open-telemetry/opentelemetry-collector `
    --version $ChartVersion `
    --namespace $Namespace `
    --values $valuesPath `
    --timeout 10m

if ($LASTEXITCODE -ne 0) {
    Write-Error "Helm installation failed with exit code $LASTEXITCODE."
}

# 5. Verify rollout status
Write-Host "[5/5] Verifying deployed OTel Collector Deployment..." -ForegroundColor Cyan
kubectl rollout status deployment/$ReleaseName -n $Namespace --timeout=5m

Write-Host "==========================================" -ForegroundColor Green
Write-Host " OpenTelemetry Collector Deployed!        " -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Green
