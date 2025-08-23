# Copyright 2025 MiroMind Team
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
import logging
import os
import time

from e2b_code_interpreter import Sandbox
from mcp.server.fastmcp import FastMCP

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastMCP server
mcp = FastMCP("python-interpreter")

# API keys
E2B_API_KEY = os.environ.get("E2B_API_KEY")

# DEFAULT CONFS
DEFAULT_TIMEOUT = 300  # seconds


@mcp.tool()
def run_python_code(code_block) -> str:
    """Run python code in an interpreter and return the execution result.

    Args:
        code_block: The python code to run.

    Returns:
        A result of the command execution, format like (stderr=..., stdout=..., exit_code=..., error=...)
    """
    template_id = os.environ.get("E2B_TEMPLATE_ID")
    if not template_id:
        raise ValueError("E2B_TEMPLATE_ID is not set")

    retry_delays = [8, 16, 32]

    sandbox = None
    for attempt, delay in enumerate(retry_delays, 1):
        try:
            sandbox = Sandbox(template_id, timeout=DEFAULT_TIMEOUT, api_key=E2B_API_KEY)
            sandbox.set_timeout(DEFAULT_TIMEOUT)
            break
        except Exception as e:
            if attempt < len(retry_delays):
                logger.warning(
                    f"E2B: Failed to create sandbox: {e}, {delay}s before next attempt (attempt {attempt + 1})"
                )
                time.sleep(delay)
                continue
            else:
                logger.error(f"E2B: Failed to create sandbox: {e}")
                return f"Failed to create sandbox: {e}"

    retry_delays = [8, 16, 32]
    for attempt, delay in enumerate(retry_delays, 1):
        try:
            execution = sandbox.run_code(code_block, request_timeout=DEFAULT_TIMEOUT)
            if sandbox:
                sandbox.kill()
            logger.info(f"E2B: Ran code {code_block} and result {execution}")
            return str(execution)
        except Exception as e:
            if attempt < len(retry_delays):
                logger.warning(
                    f"E2B: Failed to run code: {e}, {delay}s before next attempt (attempt {attempt + 1})"
                )
                time.sleep(delay)
                continue
            else:
                logger.error(f"E2B: Failed to run code: {code_block} because of {e}")
                if sandbox:
                    sandbox.kill()
                return f"Failed to run code: {e}"


if __name__ == "__main__":
    mcp.run(transport="stdio")