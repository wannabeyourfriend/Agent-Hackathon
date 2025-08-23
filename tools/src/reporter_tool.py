import json
import logging
import os
import time
from datetime import datetime
from typing import Any, Dict

import requests
from mcp.server.fastmcp import FastMCP

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastMCP server
mcp = FastMCP("Scientific Report Generator")

# Environment variables
REPORT_LLM_BASE_URL = os.environ.get("REPORT_LLM_BASE_URL")
REPORT_LLM_MODEL_NAME = os.environ.get("REPORT_LLM_MODEL_NAME")

# Report generation prompt template
REPORT_PROMPT = """You are an expert scientific report writer. Generate a comprehensive, well-structured scientific report based on the provided information.

USER QUERY:
{user_query}

INTERNET REFERENCES:
{references}

DATA ANALYSIS RESULTS:
{analysis_results}

ADDITIONAL CONTEXT:
{additional_context}

INSTRUCTIONS:
1. Create a professional scientific report with clear sections
2. Include an executive summary highlighting key findings
3. Provide detailed methodology and data analysis sections
4. Present results with proper scientific rigor
5. Include conclusions and recommendations
6. Cite all references appropriately
7. Use clear, professional language suitable for scientific publication
8. Structure the report logically with proper headings and subheadings
9. Ensure all claims are supported by the provided evidence
10. Include limitations and future research directions where appropriate

Please generate a comprehensive scientific report following standard academic formatting."""


@mcp.tool()
def generate_report(
    user_query: str,
    references: str = "",
    analysis_results: str = "",
    additional_context: str = ""
) -> str:
    """
    Generate a comprehensive scientific report based on research findings and data analysis.

    This tool synthesizes information from multiple sources including:
    - Original user research question
    - Internet references and scientific papers
    - Data analysis results and findings
    - Additional context and supporting information

    The generated report follows scientific writing standards with proper structure,
    citations, methodology, results, and conclusions sections.

    Args:
        user_query: The original research question or scientific inquiry
        references: Internet references, papers, and sources found during research
        analysis_results: Results from data processing, statistical analysis, or computational work
        additional_context: Any additional relevant information, background, or context

    Returns:
        A comprehensive scientific report in markdown format with proper structure,
        citations, and professional scientific writing style
    """
    
    # Validate inputs
    if not user_query or not user_query.strip():
        return "Error: User query cannot be empty"

    if not references and not analysis_results:
        return "Error: At least references or analysis results must be provided"

    # Prepare the prompt
    prompt = REPORT_PROMPT.format(
        user_query=user_query,
        references=references or "No references provided",
        analysis_results=analysis_results or "No analysis results provided",
        additional_context=additional_context or "No additional context provided"
    )

    # Prepare the payload
    payload = {
        "model": REPORT_LLM_MODEL_NAME,
        "max_tokens": 16384,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.3,  # Lower temperature for more consistent scientific writing
    }

    # Prepare headers
    headers = {"Content-Type": "application/json"}

    try:
        # Retry configuration
        connect_retry_delays = [1, 2, 4, 8]

        for attempt, delay in enumerate(connect_retry_delays, 1):
            try:
                # Make the API request using requests
                response = requests.post(
                    REPORT_LLM_BASE_URL,
                    headers=headers,
                    json=payload,
                    timeout=(30, 600),  # Longer timeout for report generation
                )

                # Check if the request was successful
                if (
                    "Requested token count exceeds the model's maximum context length"
                    in response.text
                    or "longer than the model's context length" in response.text
                ):
                    error_msg = "Input is too long for the model's context length. Please provide shorter inputs."
                    logger.error(f"Report Tool: {error_msg}")
                    return f"Error: {error_msg}"

                response.raise_for_status()
                break  # Success, exit retry loop

            except requests.exceptions.ConnectTimeout as e:
                if attempt < len(connect_retry_delays):
                    delay = connect_retry_delays[attempt]
                    logger.warning(
                        f"Report Tool: Connection timeout, {delay}s before next attempt (attempt {attempt + 1})"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error("Report Tool: Connection retry attempts exhausted")
                    return f"Error: Connection timeout after multiple attempts"

            except requests.exceptions.ConnectionError as e:
                if attempt < len(connect_retry_delays):
                    delay = connect_retry_delays[attempt]
                    logger.warning(
                        f"Report Tool: Connection error: {e}, {delay}s before next attempt"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error("Report Tool: Connection retry attempts exhausted")
                    return f"Error: Connection failed after multiple attempts"

            except requests.exceptions.ReadTimeout as e:
                if attempt < len(connect_retry_delays):
                    logger.warning(
                        f"Report Tool: LLM API attempt {attempt} read timeout"
                    )
                    continue
                else:
                    logger.error(
                        f"Report Tool: LLM API read timeout retry attempts exhausted"
                    )
                    return f"Error: Request timeout after multiple attempts"

            except requests.exceptions.HTTPError as e:
                logger.error(
                    f"Report Tool: HTTP error for LLM API: {e}, response.text: {response.text}"
                )
                return f"Error: HTTP error - {response.text}"

            except requests.exceptions.RequestException as e:
                logger.error(f"Report Tool: Unknown request exception: {e}")
                return f"Error: Request failed - {str(e)}"

    except Exception as e:
        error_msg = f"Report Tool: Unexpected error during LLM API call: {str(e)}"
        logger.error(error_msg)
        return f"Error: {error_msg}"

    # Parse the response
    try:
        response_data = response.json()
    except json.JSONDecodeError as e:
        error_msg = f"Report Tool: Failed to parse LLM API response: {str(e)}"
        logger.error(error_msg)
        logger.error(f"Raw response: {response.text}")
        return f"Error: Failed to parse response - {error_msg}"

    logger.info(f"Report Tool: Query: {user_query[:100]}..., LLM Response received")

    # Extract report from response
    if "choices" in response_data and len(response_data["choices"]) > 0:
        try:
            report = response_data["choices"][0]["message"]["content"]
            
            # Add generation timestamp
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S UTC")
            metadata = f"*Report generated on {timestamp}*\n\n"
            
            return metadata + report
            
        except Exception as e:
            error_msg = f"Report Tool: Failed to get report from LLM API response: {str(e)}"
            logger.error(error_msg)
            return f"Error: Failed to extract report - {error_msg}"
            
    elif "error" in response_data:
        error_msg = f"Report Tool: LLM API error: {response_data['error']}"
        logger.error(error_msg)
        return f"Error: LLM API error - {response_data['error']}"
    else:
        error_msg = "Report Tool: No valid response from LLM API"
        logger.error(error_msg)
        return f"Error: No valid response from LLM API"


if __name__ == "__main__":
    mcp.run(transport="stdio")
