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

import json
import logging
import os
import time
from typing import Any, Dict

import requests
from mcp.server.fastmcp import FastMCP

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastMCP server
mcp = FastMCP("Think Tool")

# Environment variables
THINK_LLM_BASE_URL = os.environ.get("THINK_LLM_BASE_URL")
THINK_LLM_MODEL_NAME = os.environ.get("THINK_LLM_MODEL_NAME")
THINK_LLM_API_KEY = os.environ.get("THINK_LLM_API_KEY")

# Think prompt template
THINK_PROMPT = """You are a deterministic step-by-step solver for math, science, logic, and text analysis.

PROBLEM:
{}

INSTRUCTIONS:
1. Break down the problem into clear, logical steps
2. Show all calculations and reasoning explicitly
3. Make minimal assumptions (list them if needed)
4. Provide a clear final answer
5. Be thorough but concise

Please provide a detailed step-by-step analysis and solution."""


def think_with_llm(
    problem: str, model: str = THINK_LLM_MODEL_NAME, max_tokens: int = 8192
) -> Dict[str, Any]:
    """
    Use LLM to think through and solve a problem step by step.

    Args:
        problem (str): The problem to analyze
        model (str): The model to use for reasoning
        max_tokens (int): Maximum tokens for the response

    Returns:
        Dict[str, Any]: A dictionary containing:
            - success (bool): Whether the operation was successful
            - solution (str): The step-by-step solution
            - error (str): Error message if the operation failed
            - model_used (str): The model used for reasoning
            - tokens_used (int): Number of tokens used (if available)
    """

    # Validate input
    if not problem or not problem.strip():
        return {
            "success": False,
            "solution": "",
            "error": "Problem cannot be empty",
            "model_used": model,
            "tokens_used": 0,
        }

    # Prepare the prompt
    prompt = THINK_PROMPT.format(problem)

    # Prepare the payload
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }

    # Prepare headers
    headers = {"Content-Type": "application/json"}
    
    # Add API key if available
    if THINK_LLM_API_KEY:
        headers["Authorization"] = f"Bearer {THINK_LLM_API_KEY}"

    try:
        # Retry configuration
        connect_retry_delays = [1, 2, 4, 8]

        for attempt, delay in enumerate(connect_retry_delays, 1):
            try:
                # Make the API request using requests
                response = requests.post(
                    THINK_LLM_BASE_URL,
                    headers=headers,
                    json=payload,
                    timeout=(30, 300),  # (connect timeout, read timeout)
                )

                # Check if the request was successful
                if (
                    "Requested token count exceeds the model's maximum context length"
                    in response.text
                    or "longer than the model's context length" in response.text
                ):
                    # For think tool, we'll return an error instead of truncating
                    error_msg = "Problem is too long for the model's context length. Please provide a shorter problem."
                    logger.error(f"Think Tool: {error_msg}")
                    return {
                        "success": False,
                        "solution": "",
                        "error": error_msg,
                        "model_used": model,
                        "tokens_used": 0,
                    }

                response.raise_for_status()
                break  # Success, exit retry loop

            except requests.exceptions.ConnectTimeout as e:
                # connection timeout, retry
                if attempt < len(connect_retry_delays):
                    delay = connect_retry_delays[attempt]
                    logger.warning(
                        f"Think Tool: Connection timeout, {delay}s before next attempt (attempt {attempt + 1})"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error("Think Tool: Connection retry attempts exhausted")
                    raise e

            except requests.exceptions.ConnectionError as e:
                # connection error, retry
                if attempt < len(connect_retry_delays):
                    delay = connect_retry_delays[attempt]
                    logger.warning(
                        f"Think Tool: Connection error: {e}, {delay}s before next attempt"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error("Think Tool: Connection retry attempts exhausted")
                    raise e

            except requests.exceptions.ReadTimeout as e:
                # read timeout, LLM API is too slow, retry with fewer attempts
                if attempt < len(connect_retry_delays):
                    logger.warning(
                        f"Think Tool: LLM API attempt {attempt} read timeout"
                    )
                    continue
                else:
                    logger.error(
                        f"Think Tool: LLM API read timeout retry attempts exhausted, problem length: {len(problem)}"
                    )
                    raise e

            except requests.exceptions.HTTPError as e:
                logger.error(
                    f"Think Tool: HTTP error for LLM API: {e}, response.text: {response.text}"
                )
                raise requests.exceptions.HTTPError(
                    f"response.text: {response.text}"
                ) from e

            except requests.exceptions.RequestException as e:
                logger.error(f"Think Tool: Unknown request exception: {e}")
                raise e

    except Exception as e:
        error_msg = f"Think Tool: Unexpected error during LLM API call: {str(e)}"
        logger.error(error_msg)
        return {
            "success": False,
            "solution": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0,
        }

    # Parse the response
    try:
        response_data = response.json()

    except json.JSONDecodeError as e:
        error_msg = f"Think Tool: Failed to parse LLM API response: {str(e)}"
        logger.error(error_msg)
        logger.error(f"Raw response: {response.text}")
        return {
            "success": False,
            "solution": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0,
        }

    logger.info(f"Think Tool: Problem: {problem[:100]}..., LLM Response received")

    # Extract solution from response
    if "choices" in response_data and len(response_data["choices"]) > 0:
        try:
            solution = response_data["choices"][0]["message"]["content"]
        except Exception as e:
            error_msg = (
                f"Think Tool: Failed to get solution from LLM API response: {str(e)}"
            )
            logger.error(error_msg)
            return {
                "success": False,
                "solution": "",
                "error": error_msg,
                "model_used": model,
                "tokens_used": 0,
            }

        # Extract token usage if available
        tokens_used = 0
        if "usage" in response_data:
            tokens_used = response_data["usage"].get("total_tokens", 0)

        return {
            "success": True,
            "solution": solution,
            "error": "",
            "model_used": model,
            "tokens_used": tokens_used,
        }
    elif "error" in response_data:
        error_msg = f"Think Tool: LLM API error: {response_data['error']}"
        logger.error(error_msg)
        return {
            "success": False,
            "solution": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0,
        }
    else:
        error_msg = "Think Tool: No valid response from LLM API"
        logger.error(error_msg)
        return {
            "success": False,
            "solution": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0,
        }


@mcp.tool()
def think(problem: str) -> str:
    """
    Deterministic step-by-step solver for math, science, logic, and text analysis.

    When to CALL:
    - Multi-step reasoning: derivations, proofs, algorithm/planning, structured analysis.
    - Need auditable steps + a concise final answer.
    Do NOT call for trivial one-step facts.

    The tool excels at:
    - Complex mathematical calculations and scientific reasoning
    - Multi-step technical problem analysis
    - Clear technical documentation and explanations
    - Accurate understanding and execution of complex instructions
    - In-depth text analysis and reasoning

    Ideal for complex problem-solving scenarios that require deep thinking and step-by-step analysis.

    Args:
        problem: Provide the complete task and all constraints in plain text. If the task is underspecified,
            the tool will list minimal assumptions before solving.

    Returns:
        A detailed step-by-step analysis and solution
    """
    # Call the LLM to solve the problem
    result = think_with_llm(problem)

    if result["success"]:
        return result["solution"]
    else:
        # Return error message if LLM call failed
        return f"Error: {result['error']}"


if __name__ == "__main__":
    mcp.run(transport="stdio")