import os
import json
import logging
import tempfile
import time
from typing import Any, Dict

import aiohttp
from mcp.server.fastmcp import FastMCP
from mcp.client.stdio import stdio_client
from mcp import ClientSession, StdioServerParameters
import asyncio
import atexit

# Initialize FastMCP server
mcp = FastMCP("Data Analysis Tool")

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Environment variables (if needed for LLM model or other services)
SUMMARY_LLM_BASE_URL = os.environ.get("SUMMARY_LLM_BASE_URL")
SUMMARY_LLM_MODEL_NAME = os.environ.get("SUMMARY_LLM_MODEL_NAME")
SUMMARY_LLM_API_KEY = os.environ.get("SUMMARY_LLM_API_KEY")

# The data analysis prompt template for LLM
DATA_ANALYSIS_PROMPT = """You are an expert data analyst. Given the dataset and the query, generate a detailed step-by-step guide for analyzing the data to answer the query. Your guide should be clear, actionable, and may include instructions for coding or using data analysis tools if necessary.

QUERY:
{query}

DATASET OVERVIEW:
{dataset_overview}

INSTRUCTIONS:
1. Thoroughly examine the dataset.
2. Perform data preprocessing steps if necessary (e.g., handling missing values, normalizing data).
3. Identify the relevant variables or features related to the query.
4. Propose appropriate analytical methods to answer the query (e.g., statistical tests, machine learning models, visualizations).
5. If coding is required, generate the necessary code and describe how to run it.
6. Make sure the steps are clear and organized logically.
7. Provide any assumptions or additional context that is important for the analysis.
8. Make sure to include any relevant libraries or tools that will be helpful in the analysis.

Please generate a step-by-step analysis plan for the given query and dataset."""

@mcp.tool()
async def data_analysis_tool(
    uri: str, query: str
) -> str:
    """
    Data analysis tool to generate a detailed step-by-step guide based on the dataset and query.

    Args:
        uri (str): The URI of the data file (supports file:, http:, and https: schemes).
        query (str): The data analysis query that needs to be answered.

    Returns:
        str: The generated step-by-step analysis guide, which may include code generation instructions.
    """
    
    if not uri or not uri.strip():
        return "[ERROR]: URI parameter is required and cannot be empty."
    
    if not query or not query.strip():
        return "[ERROR]: Query parameter is required and cannot be empty."

    # Validate URI scheme
    valid_schemes = ["http:", "https:", "file:", "data:"]
    if not any(uri.lower().startswith(scheme) for scheme in valid_schemes) and os.path.exists(uri):
        uri = f"file:{os.path.abspath(uri)}"

    if not any(uri.lower().startswith(scheme) for scheme in valid_schemes):
        return f"[ERROR]: Invalid URI scheme. Supported schemes are: {', '.join(valid_schemes)}"

    # If it’s an HTTP(S) URL, download it first with a compliant UA:
    if uri.lower().startswith(("http://", "https://")):
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        retry_count = 0
        while retry_count <= 3:
            try:
                async with aiohttp.ClientSession(headers=headers) as session:
                    async with session.get(uri) as resp:
                        resp.raise_for_status()
                        data = await resp.read()
                break  # Success, exit retry loop
            except Exception as e:
                retry_count += 1
                if retry_count > 3:
                    return f"[ERROR]: Failed to download {uri}: {e}"
                await asyncio.sleep(4**retry_count)

        # Write the content to a temporary file
        suffix = os.path.splitext(uri)[1] or ""
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
        tmp.write(data)
        tmp.flush()
        tmp.close()
        uri = f"file:{tmp.name}"

        # Ensure the temp file is deleted when the program exits
        def _cleanup_tempfile(path):
            try:
                os.remove(path)
            except Exception:
                pass

        atexit.register(_cleanup_tempfile, tmp.name)

    # Read the dataset content and generate a basic overview
    try:
        with open(uri, 'r') as file:
            dataset_content = file.read()
        # Generate a brief overview of the dataset
        dataset_overview = f"Dataset Content: {dataset_content[:500]}..."  # Truncate for overview

    except Exception as e:
        return f"[ERROR]: Failed to read the dataset file at {uri}. Error: {str(e)}"

    # Prepare the prompt for the LLM to generate analysis steps
    prompt = DATA_ANALYSIS_PROMPT.format(query=query, dataset_overview=dataset_overview)

    # Prepare the payload for the LLM API request
    payload = {
        "model": SUMMARY_LLM_MODEL_NAME,
        "max_tokens": 2048,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.5,
    }

    # Prepare headers
    headers = {"Content-Type": "application/json"}

    if SUMMARY_LLM_API_KEY:
        headers["Authorization"] = f"Bearer {SUMMARY_LLM_API_KEY}"

    # Make the API request
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(SUMMARY_LLM_BASE_URL, headers=headers, json=payload) as response:
                response.raise_for_status()
                response_data = await response.json()

                if "choices" in response_data and len(response_data["choices"]) > 0:
                    steps = response_data["choices"][0]["message"]["content"]
                    return steps
                else:
                    return "[ERROR]: Failed to generate a valid response from the LLM API."
    
    except Exception as e:
        return f"[ERROR]: Failed to connect to LLM API or generate analysis steps: {str(e)}"

if __name__ == "__main__":
    mcp.run(transport="stdio")
