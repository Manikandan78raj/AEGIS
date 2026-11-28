"""Unit tests for fault injection modules and telemetry clients."""

from unittest.mock import MagicMock, patch

from backend.data_factory.clients.loki import LokiClient
from backend.data_factory.clients.prometheus import PrometheusClient
from backend.data_factory.faults import (
    BenignDeployFaultInjector,
    CpuStressFaultInjector,
    CrashLoopFaultInjector,
    LatencyFaultInjector,
    MemoryLeakFaultInjector,
)


class TestFaultInjectors:
    """Tests for fault injectors lifecycle and Kubernetes interaction."""

    def test_benign_deploy_lifecycle(self):
        mock_k8s = MagicMock()
        injector = BenignDeployFaultInjector(
            target_service="frontend",
            k8s_client=mock_k8s,
        )

        with injector:
            assert injector.is_active is True
            assert injector.inject_timestamp is not None
            mock_k8s.patch_deployment.assert_called_once()
            mock_k8s.wait_for_rollout.assert_called_once()

        assert injector.is_active is False
        assert injector.recover_timestamp is not None

    def test_cpu_stress_patch_and_recover(self):
        mock_k8s = MagicMock()
        injector = CpuStressFaultInjector(
            target_service="productcatalogservice",
            throttled_cpu_limit="25m",
            original_cpu_limit="200m",
            k8s_client=mock_k8s,
        )

        with injector:
            assert injector.is_active is True
            # Verify throttled CPU patch applied
            call_args = mock_k8s.patch_deployment.call_args[0]
            assert call_args[0] == "productcatalogservice"
            assert (
                call_args[1]["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"][
                    "cpu"
                ]
                == "25m"
            )

        # Verify restored CPU patch applied
        assert mock_k8s.patch_deployment.call_count == 2
        recover_call_args = mock_k8s.patch_deployment.call_args[0]
        assert (
            recover_call_args[1]["spec"]["template"]["spec"]["containers"][0]["resources"][
                "limits"
            ]["cpu"]
            == "200m"
        )
        assert injector.is_active is False

    def test_crash_loop_patch_and_recover(self):
        mock_k8s = MagicMock()
        injector = CrashLoopFaultInjector(
            target_service="cartservice",
            k8s_client=mock_k8s,
        )

        with injector:
            assert injector.is_active is True
            mock_k8s.patch_deployment.assert_called_once()

        mock_k8s.rollout_undo.assert_called_once_with("cartservice", namespace="boutique")
        mock_k8s.wait_for_rollout.assert_called_once_with(
            "cartservice", namespace="boutique", timeout=60
        )
        assert injector.is_active is False

    @patch("subprocess.Popen")
    def test_memleak_injection_and_recovery(self, mock_popen):
        mock_k8s = MagicMock()
        mock_k8s.get_pod_names_for_service.return_value = ["recommendationservice-abc12"]

        mock_proc = MagicMock()
        mock_popen.return_value = mock_proc

        injector = MemoryLeakFaultInjector(
            target_service="recommendationservice",
            rate_mib_per_sec=2.0,
            target_total_mib=100,
            k8s_client=mock_k8s,
        )

        with injector:
            assert injector.is_active is True
            mock_popen.assert_called_once()

        mock_proc.terminate.assert_called_once()
        mock_k8s.rollout_restart.assert_called_once_with(
            "recommendationservice", namespace="boutique"
        )
        assert injector.is_active is False

    def test_latency_injector_attributes(self):
        mock_k8s = MagicMock()
        injector = LatencyFaultInjector(
            target_service="paymentservice",
            delay_ms=300,
            jitter_ms=50,
            k8s_client=mock_k8s,
        )
        assert injector.delay_ms == 300
        assert injector.jitter_ms == 50
        assert injector.target_service == "paymentservice"


class TestTelemetryClients:
    """Tests for Prometheus and Loki mock querying."""

    @patch("requests.get")
    def test_prometheus_instant_query(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "status": "success",
            "data": {
                "resultType": "vector",
                "result": [
                    {
                        "metric": {"pod": "frontend-xyz"},
                        "value": [1000.0, "50000000"],
                    }
                ],
            },
        }
        mock_get.return_value = mock_resp

        client = PrometheusClient()
        res = client.query_instant("up")
        assert len(res) == 1
        assert res[0]["metric"]["pod"] == "frontend-xyz"

    @patch("requests.get")
    def test_loki_query_parsing(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "status": "success",
            "data": {
                "resultType": "streams",
                "result": [
                    {
                        "stream": {"app": "cartservice"},
                        "values": [
                            [
                                "1000000000000",
                                '{"message":"Cart item added","severity":"info"}',
                            ],
                            [
                                "1005000000000",
                                '{"message":"Failed to reach db","severity":"error"}',
                            ],
                        ],
                    }
                ],
            },
        }
        mock_get.return_value = mock_resp

        client = LokiClient()
        logs = client.fetch_service_logs_range(
            services=["cartservice"],
            start=1000.0,
            end=1010.0,
        )

        assert "cartservice" in logs
        assert len(logs["cartservice"]) == 2
        assert logs["cartservice"][0].severity == "INFO"
        assert logs["cartservice"][1].severity == "ERROR"
