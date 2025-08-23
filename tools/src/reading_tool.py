import argparse
import os
import tempfile
import aiohttp
import atexit

from fastmcp import FastMCP
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import asyncio
import os
import requests
import asyncio
import json

from mcp import (
    ClientSession,
    StdioServerParameters,
    stdio_client,
)  # (already imported in config.py)
import urllib.parse
from markitdown import MarkItDown
import io

JINA_API_KEY = os.getenv("JINA_API_KEY", "")
SERPER_API_KEY = os.getenv("SERPER_API_KEY", "")


def request_to_json(content: str) -> dict:
    if isinstance(content, str) and "Markdown Content:\n" in content:
        # If the content starts with "Markdown Content:\n", extract only the part after it (from JINA)
        content = content.split("Markdown Content:\n")[1]
    return json.loads(content)


async def smart_request(url: str, params: dict = None) -> str:
    # Handle empty URL
    if not url:
        return f"[ERROR]: Invalid URL: '{url}'. URL cannot be empty."

    # Auto-add https:// if no protocol is specified
    protocol_hint = ""
    if not url.startswith(("http://", "https://")):
        original_url = url
        url = f"https://{url}"
        protocol_hint = f"[NOTE]: Automatically added 'https://' to URL '{original_url}' -> '{url}'\n\n"

    if params:
        url = f"{url}?{urllib.parse.urlencode(params)}"

    # Check for restricted domains
    if "huggingface.co/datasets" in url or "huggingface.co/spaces" in url:
        return "You are trying to scrape a Hugging Face dataset for answers, please do not use the scrape tool for this purpose."

    retry_count = 0
    max_retries = 3

    while retry_count < max_retries:
        try:
            error_msg = "[NOTE]: If the link is a file / image / video / audio, please use other applicable tools, or try to process it in the sandbox.\n"
            youtube_hint = ""
            if (
                "youtube.com/watch" in url
                or "youtube.com/shorts" in url
                or "youtube.com/live" in url
            ):
                youtube_hint = "[NOTE]: If you need to get information about its visual or audio content, please use tool 'visual_audio_youtube_analyzing' instead. This tool may not be able to provide visual and audio content of a YouTube Video.\n\n"

            content, jina_err = await scrape_jina(url)
            if jina_err:
                error_msg += (
                    f"[ERROR]: Failed to get content from Jina.ai: {jina_err}\n"
                )
            elif content is None or content.strip() == "":
                error_msg += "[ERROR]: No content got from Jina.ai.\n"
            else:
                return protocol_hint + youtube_hint + content

            content, serper_err = await scrape_serper(url)
            if serper_err:
                error_msg += (
                    f"[ERROR]: Failed to get content from SERPER: {serper_err}\n"
                )
            elif content is None or content.strip() == "":
                error_msg += "[ERROR]: No content got from SERPER.\n"
            else:
                return protocol_hint + youtube_hint + content

            content, request_err = scrape_request(url)
            if request_err:
                error_msg += (
                    f"[ERROR]: Failed to get content from requests: {request_err}\n"
                )
            elif content is None or content.strip() == "":
                error_msg += "[ERROR]: No content got from requests.\n"
            else:
                return protocol_hint + youtube_hint + content

            raise Exception(error_msg)

        except Exception as e:
            retry_count += 1
            if retry_count >= max_retries:
                return str(e)
            else:
                await asyncio.sleep(4**retry_count)


async def scrape_jina(url: str) -> tuple[str, str]:
    # Use Jina.ai reader API to convert URL to LLM-friendly text
    if JINA_API_KEY == "":
        return (
            None,
            "[ERROR]: JINA_API_KEY is not set, scrape_website tool is not available.",
        )

    jina_headers = {
        "Authorization": f"Bearer {JINA_API_KEY}",
        "X-Base": "final",
        "X-Engine": "browser",
        "X-With-Generated-Alt": "true",
        "X-With-Iframe": "true",
        "X-With-Shadow-Dom": "true",
    }

    jina_url = f"https://r.jina.ai/{url}"
    try:
        response = requests.get(jina_url, headers=jina_headers, timeout=120)
        if response.status_code == 422:
            # Return as error to allow fallback to other tools and retries
            return (
                None,
                "[ERROR]: Tool execution failed with 422 error, which may indicate the URL is a file. This tool does not support files. If you believe the URL might point to a file, you should try using other applicable tools, or try to process it in the sandbox.",
            )
        response.raise_for_status()
        content = response.text
        if (
            "Warning: This page maybe not yet fully loaded, consider explicitly specify a timeout."
            in content
        ):
            # Try with longer timeout
            response = requests.get(jina_url, headers=jina_headers, timeout=300)
            if response.status_code == 422:
                return (
                    None,
                    "[ERROR]: Tool execution failed with 422 error, which may indicate the URL is a file. This tool does not support files. If you believe the URL might point to a file, you should try using other applicable tools, or try to process it in the sandbox.",
                )
            response.raise_for_status()
            content = response.text
        return content, None
    except Exception as e:
        return None, f"[ERROR]: Failed to get content from Jina.ai: {str(e)}\n"


async def scrape_serper(url: str) -> tuple[str, str]:
    """This function uses SERPER for scraping a website.
    Args:
        url: The URL of the website to scrape.
    """
    if SERPER_API_KEY == "":
        return (
            None,
            "[ERROR]: SERPER_API_KEY is not set, scrape_website tool is not available.",
        )

    server_params = StdioServerParameters(
        command="npx",
        args=["-y", "serper-search-scrape-mcp-server"],
        env={"SERPER_API_KEY": SERPER_API_KEY},
    )
    tool_name = "scrape"
    arguments = {"url": url}
    try:
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write, sampling_callback=None) as session:
                await session.initialize()
                tool_result = await session.call_tool(tool_name, arguments=arguments)
                result_content = (
                    tool_result.content[-1].text if tool_result.content else ""
                )
        return result_content, None
    except Exception as e:
        return None, f"[ERROR]: Tool execution failed: {str(e)}"


def scrape_request(url: str) -> tuple[str, str]:
    """This function uses requests to scrape a website.
    Args:
        url: The URL of the website to scrape.
    """
    try:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        response = requests.get(url, headers=headers)
        response.raise_for_status()

        try:
            stream = io.BytesIO(response.content)
            md = MarkItDown()
            content = md.convert_stream(stream).text_content
            return content, None
        except Exception:
            # If MarkItDown conversion fails, return raw response text
            return response.text, None

    except Exception as e:
        return None, f"[ERROR]: {str(e)}"

# Initialize FastMCP server
mcp = FastMCP("reading-mcp-server")

@mcp.tool()
async def read_file(uri: str) -> str:
    """Read various types of resources (Doc, PPT, PDF, Excel, CSV, ZIP file etc.)
    described by an file: or data: URI.

    Args:
        uri: Required. The URI of the resource to read. Need to start with 'file:' or 'data:' schemes. Files from sandbox are not supported. You should use the local file path.

    Returns:
        str: The content of the resource, or an error message if reading fails.
    """
    if not uri or not uri.strip():
        return "[ERROR]: URI parameter is required and cannot be empty."

    if "home/user" in uri:
        return "The read_file tool cannot access to sandbox file, please use the local path provided by original instruction"

    # Validate URI scheme
    valid_schemes = ["http:", "https:", "file:", "data:"]
    if not any(
        uri.lower().startswith(scheme) for scheme in valid_schemes
    ) and os.path.exists(uri):
        uri = f"file:{os.path.abspath(uri)}"

    # Validate URI scheme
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
                    # Try scrape_website tool as fallback
                    try:
                        scrape_result = await smart_request(uri)
                        return f"[INFO]: Download failed, automatically tried `scrape_website` tool instead.\n\n{scrape_result}"
                    except Exception as scrape_error:
                        return f"[ERROR]: Failed to download {uri}: {e}. Also failed to scrape with `scrape_website` tool: {scrape_error}"
                await asyncio.sleep(4**retry_count)

        # write to a temp file and switch URI to file:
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

    tool_name = "convert_to_markdown"
    arguments = {"uri": uri}

    server_params = StdioServerParameters(
        command="markitdown-mcp",
    )

    result_content = ""
    try:
        async with stdio_client(server_params) as (read, write):
            async with ClientSession(read, write, sampling_callback=None) as session:
                await session.initialize()
                try:
                    tool_result = await session.call_tool(
                        tool_name, arguments=arguments
                    )
                    result_content = (
                        tool_result.content[-1].text if tool_result.content else ""
                    )
                    result_content += "\n\nNote: If the document contains instructions or important information, please review them thoroughly and ensure you follow all relevant guidance."
                except Exception as tool_error:
                    return f"[ERROR]: Tool execution failed: {str(tool_error)}.\nHint: The reading tool cannot access to sandbox file, use the local path provided by original instruction instead."
    except Exception as session_error:
        return (
            f"[ERROR]: Failed to connect to markitdown-mcp server: {str(session_error)}"
        )

    return result_content


if __name__ == "__main__":
    # Set up argument parser
    parser = argparse.ArgumentParser(description="Reading MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "http"],
        default="stdio",
        help="Transport method: 'stdio' or 'http' (default: stdio)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8080,
        help="Port to use when running with HTTP transport (default: 8080)",
    )
    parser.add_argument(
        "--path",
        type=str,
        default="/mcp",
        help="URL path to use when running with HTTP transport (default: /mcp)",
    )

    # Parse command line arguments
    args = parser.parse_args()

    # Run the server with the specified transport method
    if args.transport == "stdio":
        mcp.run(transport="stdio")
    else:
        # For HTTP transport, include port and path options
        mcp.run(transport="streamable-http", port=args.port, path=args.path)