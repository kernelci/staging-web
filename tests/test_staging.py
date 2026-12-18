import sys
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, mock_open, patch

# Load the example without requiring or reading a local deployment config.
example = Path("config/staging.toml.example").read_text()
with patch.object(Path, "exists", return_value=True), patch(
    "builtins.open", mock_open(read_data=example)
):
    import config

from github_integration import GitHubWorkflowManager
from kernel_integration import KernelTreeManager


class KernelTests(IsolatedAsyncioTestCase):
    async def test_kernel_uses_application_interpreter(self):
        process = Mock(returncode=0, communicate=AsyncMock(return_value=(b"", b"")))
        with patch("asyncio.create_subprocess_exec", return_value=process) as launch:
            result = await KernelTreeManager().update_kernel_tree("stable")
        self.assertTrue(result["success"], result)
        self.assertEqual(launch.call_args.args[:2], (sys.executable, "./kernel.py"))


class WorkflowTests(IsolatedAsyncioTestCase):
    async def test_track_only_dispatched_run(self):
        manager = GitHubWorkflowManager("token")
        manager.get_running_workflows = AsyncMock(return_value=[])
        with patch("httpx.AsyncClient") as factory:
            client = factory.return_value.__aenter__.return_value
            response = Mock(content=b"payload")
            response.json.return_value = {"workflow_run_id": 123}
            client.post.return_value = response
            self.assertEqual(await manager.trigger_workflow(), "123")
            self.assertTrue(client.post.call_args.kwargs["json"]["return_run_details"])
            response.content = b""
            self.assertIsNone(await manager.trigger_workflow())
            client.get.assert_not_called()
