from datetime import datetime
from types import SimpleNamespace
import sys
from pathlib import Path
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, Mock, mock_open, patch

# Load the example without requiring or reading a local deployment config.
example = Path("config/staging.toml.example").read_text()
with patch.object(Path, "exists", return_value=True), patch(
    "builtins.open", mock_open(read_data=example)
):
    import config
config.DATABASE_URL = "sqlite://"

import discord_webhook
from github_integration import GitHubWorkflowManager
from kernel_integration import KernelTreeManager
from models import StagingStepStatus

with patch("settings.get_setting", return_value=""):
    from orchestrator import StagingOrchestrator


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


class CheckoutTests(IsolatedAsyncioTestCase):
    async def test_wait_for_selected_branch(self):
        def checkout(branch):
            return {
                "submitter": "service:pipeline",
                "treeid": branch,
                "data": {"kernel_revision": {"tree": "kernelci", "branch": branch}},
            }

        with patch("orchestrator.get_setting", return_value=""):
            worker = StagingOrchestrator()
        run = SimpleNamespace(kernel_tree="stable", start_time=datetime.now())
        step = SimpleNamespace(status=StagingStepStatus.PENDING)
        db = Mock()
        with patch("aiohttp.ClientSession") as session:
            client = session.return_value.__aenter__.return_value
            client.get = MagicMock()
            response = client.get.return_value.__aenter__.return_value
            response.status = 200
            nodes = [checkout("staging-next")]
            response.json = AsyncMock(return_value={"items": nodes})
            await worker.process_checkout_wait_step(run, step, db)
            self.assertEqual(step.status, StagingStepStatus.RUNNING)
            nodes.append(checkout("staging-stable"))
            await worker.process_checkout_wait_step(run, step, db)
            self.assertEqual(step.status, StagingStepStatus.COMPLETED)
            self.assertEqual(run.treeid, "staging-stable")


class DiscordTests(IsolatedAsyncioTestCase):
    async def test_completion_uses_current_webhook(self):
        with patch("orchestrator.get_setting", return_value=""):
            worker = StagingOrchestrator()
        run = SimpleNamespace(
            id=1, start_time=None, user=SimpleNamespace(username="test")
        )
        with patch.object(discord_webhook, "client", None), patch.object(
            discord_webhook.DiscordWebhook, "_send_webhook", autospec=True
        ) as send:
            for url in ("first", "second", ""):
                discord_webhook.configure_discord_webhook(url)
                await worker.complete_staging_run(run, Mock(), success=True)
            self.assertEqual(
                [call.args[0].webhook_url for call in send.await_args_list],
                ["first", "second"],
            )


class SettingsTests(IsolatedAsyncioTestCase):
    async def test_skip_self_update_checkbox(self):
        import httpx

        with patch("database.init_db"), patch("settings.get_setting", return_value=""):
            import main

        async def admin():
            return SimpleNamespace(role=main.UserRole.ADMIN)

        overrides = {main.get_current_user_optional: admin}
        with patch.dict(main.app.dependency_overrides, overrides), patch(
            "main.set_setting"
        ) as save, patch("main.get_setting", return_value=""), patch.object(
            main.templates, "TemplateResponse", return_value={}
        ):
            async with httpx.AsyncClient(
                app=main.app, base_url="http://test"
            ) as client:
                for checked in (True, False):
                    data = {"github_token": ""}
                    if checked:
                        data["skip_self_update"] = "on"
                    response = await client.post("/settings", data=data)
                    self.assertEqual(response.status_code, 200)
                    save.assert_any_call(main.SKIP_SELF_UPDATE, str(checked).lower())
                    save.reset_mock()
