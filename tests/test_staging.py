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

from kernel_integration import KernelTreeManager


class KernelTests(IsolatedAsyncioTestCase):
    async def test_kernel_uses_application_interpreter(self):
        process = Mock(returncode=0, communicate=AsyncMock(return_value=(b"", b"")))
        with patch("asyncio.create_subprocess_exec", return_value=process) as launch:
            result = await KernelTreeManager().update_kernel_tree("stable")
        self.assertTrue(result["success"], result)
        self.assertEqual(launch.call_args.args[:2], (sys.executable, "./kernel.py"))
