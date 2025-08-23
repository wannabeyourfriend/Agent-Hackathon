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
from typing import Any, Dict
from mcp.server.fastmcp import FastMCP
import json
import logging
import os
import time
import concurrent.futures
from typing import Any, Dict, List, Tuple, Optional
import requests
import tiktoken
from tqdm import tqdm

# Configure logging
log_level = os.getenv("VERL_LOGGING_LEVEL", "WARNING")
logger = logging.getLogger(__name__)
logger.setLevel(log_level)

# Initialize FastMCP server
mcp = FastMCP("Web Scrape with LLM Hierarchical Summary", log_level=log_level)

SUMMARY_LLM_BASE_URL = os.environ.get("SUMMARY_LLM_BASE_URL")
SUMMARY_LLM_MODEL_NAME = os.environ.get("SUMMARY_LLM_MODEL_NAME")
SUMMARY_LLM_API_KEY = os.environ.get("SUMMARY_LLM_API_KEY")

@mcp.tool()
def scrape_and_extract_info(url: str, info_to_extract: str, custom_headers: Dict[str, str] = None) -> Dict[str, Any]:
    """
    Scrape content from a URL and extract specific information using hierarchical LLM processing.
    
    Args:
        url (str): The URL to scrape content from
        info_to_extract (str): The specific types of information to extract
        custom_headers (Dict[str, str]): Additional headers to include in the scraping request
        
    Returns:
        Dict[str, Any]: A dictionary containing:
            - success (bool): Whether the operation was successful
            - url (str): The original URL
            - extracted_info (str): The extracted information
            - error (str): Error message if the operation failed
            - scrape_stats (Dict): Statistics about the scraped content
            - model_used (str): The model used for summarization
            - tokens_used (int): Number of tokens used
    """
    if _is_huggingface_dataset_or_space_url(url):
        return {
            "success": False,
            "url": url,
            "extracted_info": "",
            "error": "You are trying to scrape a Hugging Face dataset for answers, please do not use the scrape tool for this purpose.",
            "scrape_stats": {},
            "model_used": "",
            "tokens_used": 0
        }
    
    scrape_result = scrape_url_with_jina(url, custom_headers)
    
    if not scrape_result["success"]:
        logger.error(f"Hierarchical Scrape: Scraping failed: {scrape_result['error']}")
        return {
            "success": False,
            "url": url,
            "extracted_info": "",
            "error": f"Scraping failed: {scrape_result['error']}",
            "scrape_stats": {},
            "model_used": "",
            "tokens_used": 0
        }
    
    extraction_result = hierarchical_summarize(
        content=scrape_result["content"],
        info_to_extract=info_to_extract,
        model=SUMMARY_LLM_MODEL_NAME,
        chunk_size=16000,
        chunk_delimiter=".",
        max_workers=100
    )
    
    return {
        "success": extraction_result["success"],
        "url": url,
        "extracted_info": extraction_result["extracted_info"],
        "error": extraction_result["error"],
        "scrape_stats": {
            "line_count": scrape_result["line_count"],
            "char_count": scrape_result["char_count"],
            "last_char_line": scrape_result["last_char_line"],
            "all_content_displayed": scrape_result["all_content_displayed"],
            "chunk_count": extraction_result.get("chunk_count", 0)
        },
        "model_used": extraction_result["model_used"],
        "tokens_used": extraction_result["tokens_used"]
    }

def _is_huggingface_dataset_or_space_url(url: str) -> bool:
    """
    Check if the URL is a Hugging Face dataset or space URL.
    :param url: The URL to check
    :return: True if it's a HuggingFace dataset or space URL, False otherwise
    """
    if not url:
        return False
    return "huggingface.co/datasets" in url or "huggingface.co/spaces" in url

def scrape_url_with_jina(
    url: str, custom_headers: Dict[str, str] = None, max_chars: int = 102400 * 4
) -> Dict[str, Any]:
    """
    Scrape content from a URL and save to a temporary file. Need to read the content from the temporary file.


    Args:
        url (str): The URL to scrape content from
        custom_headers (Dict[str, str]): Additional headers to include in the request
        max_chars (int): Maximum number of characters to reserve for the scraped content

    Returns:
        Dict[str, Any]: A dictionary containing:
            - success (bool): Whether the operation was successful
            - filename (str): Absolute path to the temporary file containing the scraped content
            - content (str): The scraped content of the first 40k characters
            - error (str): Error message if the operation failed
            - line_count (int): Number of lines in the scraped content
            - char_count (int): Number of characters in the scraped content
            - last_char_line (int): Line number where the last displayed character is located
            - all_content_displayed (bool): Signal indicating if all content was displayed (True if content <= 40k chars)


    """

    # Validate input
    if not url or not url.strip():
        return {
            "success": False,
            "filename": "",
            "content": "",
            "error": "URL cannot be empty",
            "line_count": 0,
            "char_count": 0,
            "last_char_line": 0,
            "all_content_displayed": False,
        }

    # Get API key from environment
    jina_api_key = os.getenv("JINA_API_KEY")
    if not jina_api_key:
        return {
            "success": False,
            "filename": "",
            "content": "",
            "error": "JINA_API_KEY environment variable is not set",
            "line_count": 0,
            "char_count": 0,
            "last_char_line": 0,
            "all_content_displayed": False,
        }

    # Construct the Jina.ai API URL
    jina_url = f"https://r.jina.ai/{url}"

    try:
        # Prepare headers
        headers = {"Authorization": f"Bearer {jina_api_key}"}

        # Add custom headers if provided
        if custom_headers:
            headers.update(custom_headers)

        # Retry configuration
        retry_delays = [1, 2, 4, 8]

        for attempt, delay in enumerate(retry_delays, 1):
            try:
                # Make the request using requests library
                response = requests.get(
                    jina_url,
                    headers=headers,
                    timeout=(20, 60),  # (connect timeout, read timeout)
                    allow_redirects=True,  # Follow redirects (equivalent to curl -L)
                )

                # Check if request was successful
                response.raise_for_status()
                break  # Success, exit retry loop

            except requests.exceptions.ConnectTimeout as e:
                # connection timeout, retry
                if attempt < len(retry_delays):
                    delay = retry_delays[attempt]
                    logger.warning(
                        f"Jina Scrape: Connection timeout, {delay}s before next attempt (attempt {attempt + 1})"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error(
                        f"Jina Scrape: Connection retry attempts exhausted, url: {url}"
                    )
                    raise e
            except requests.exceptions.ConnectionError as e:
                # connection error, retry
                if attempt < len(retry_delays):
                    delay = retry_delays[attempt]
                    logger.warning(
                        f"Jina Scrape: Connection error: {e}, {delay}s before next attempt"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error(
                        f"Jina Scrape: Connection retry attempts exhausted, url: {url}"
                    )
                    raise e

            except requests.exceptions.ReadTimeout as e:
                # read timeout, retry
                if attempt < len(retry_delays):
                    delay = retry_delays[attempt]
                    logger.warning(
                        f"Jina Scrape: Read timeout, {delay}s before next attempt (attempt {attempt + 1})"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error(
                        f"Jina Scrape: Read timeout retry attempts exhausted, url: {url}"
                    )
                    raise e

            except requests.exceptions.HTTPError as e:
                if attempt < len(retry_delays):
                    logger.warning(
                        f"Jina Scrape: HTTP error: {e}, response.text: {response.text}, url: {url}, {delay}s before next attempt (attempt {attempt + 1})"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error(
                        f"Jina Scrape: HTTP error retry attempts exhausted, url: {url}"
                    )
                    raise e

            except requests.exceptions.RequestException as e:
                if attempt < len(retry_delays):
                    logger.warning(
                        f"Jina Scrape: Unknown request exception: {e}, url: {url}, {delay}s before next attempt (attempt {attempt + 1})"
                    )
                    time.sleep(delay)
                    continue
                else:
                    logger.error(
                        f"Jina Scrape: Unknown request exception retry attempts exhausted, url: {url}"
                    )
                    raise e

    except Exception as e:
        error_msg = f"Jina Scrape: Unexpected error occurred: {str(e)}"
        logger.error(error_msg)
        return {
            "success": False,
            "filename": "",
            "content": "",
            "error": error_msg,
            "line_count": 0,
            "char_count": 0,
            "last_char_line": 0,
            "all_content_displayed": False,
        }

    # Get the scraped content
    content = response.text

    if not content:
        return {
            "success": False,
            "filename": "",
            "content": "",
            "error": "No content returned from Jina.ai API",
            "line_count": 0,
            "char_count": 0,
            "last_char_line": 0,
            "all_content_displayed": False,
        }

    # handle insufficient balance error
    try:
        content_dict = json.loads(content)
    except json.JSONDecodeError:
        content_dict = None
    if (
        isinstance(content_dict, dict)
        and content_dict.get("name") == "InsufficientBalanceError"
    ):
        return {
            "success": False,
            "filename": "",
            "content": "",
            "error": "Insufficient balance",
            "line_count": 0,
            "char_count": 0,
            "last_char_line": 0,
            "all_content_displayed": False,
        }

    # Get content statistics
    total_char_count = len(content)
    total_line_count = content.count("\n") + 1 if content else 0

    # Extract first max_chars characters
    displayed_content = content[:max_chars]
    all_content_displayed = total_char_count <= max_chars

    # Calculate the line number of the last character displayed
    if displayed_content:
        # Count newlines up to the last displayed character
        last_char_line = displayed_content.count("\n") + 1
    else:
        last_char_line = 0

    return {
        "success": True,
        "content": displayed_content,
        "error": "",
        "line_count": total_line_count,
        "char_count": total_char_count,
        "last_char_line": last_char_line,
        "all_content_displayed": all_content_displayed,
    }


def tokenize(text: str) -> List[str]:
    encoding = tiktoken.encoding_for_model('gpt-4-turbo')
    return encoding.encode(text)

def chunk_on_delimiter(input_string: str, max_tokens: int, delimiter: str) -> List[str]:
    chunks = input_string.split(delimiter)
    combined_chunks, _, dropped_chunk_count = combine_chunks_with_no_minimum(
        chunks, max_tokens, chunk_delimiter=delimiter, add_ellipsis_for_overflow=True
    )
    if dropped_chunk_count > 0:
        logger.warning(f"{dropped_chunk_count} chunks were dropped due to overflow")
    combined_chunks = [f"{chunk}{delimiter}" for chunk in combined_chunks]
    return combined_chunks

def combine_chunks_with_no_minimum(
        chunks: List[str],
        max_tokens: int,
        chunk_delimiter="\n\n",
        header: Optional[str] = None,
        add_ellipsis_for_overflow=False,
) -> Tuple[List[str], List[int], int]:
    dropped_chunk_count = 0
    output = []
    output_indices = []
    candidate = [] if header is None else [header]
    candidate_indices = []
    
    for chunk_i, chunk in enumerate(chunks):
        chunk_with_header = [chunk] if header is None else [header, chunk]
        if len(tokenize(chunk_delimiter.join(chunk_with_header))) > max_tokens:
            logger.warning("chunk overflow")
            if (
                    add_ellipsis_for_overflow
                    and len(tokenize(chunk_delimiter.join(candidate + ["..."]))) <= max_tokens
            ):
                candidate.append("...")
                dropped_chunk_count += 1
            continue
        
        extended_candidate_token_count = len(tokenize(chunk_delimiter.join(candidate + [chunk])))
        if extended_candidate_token_count > max_tokens:
            output.append(chunk_delimiter.join(candidate))
            output_indices.append(candidate_indices)
            candidate = chunk_with_header
            candidate_indices = [chunk_i]
        else:
            candidate.append(chunk)
            candidate_indices.append(chunk_i)
    
    if (header is not None and len(candidate) > 1) or (header is None and len(candidate) > 0):
        output.append(chunk_delimiter.join(candidate))
        output_indices.append(candidate_indices)
    
    return output, output_indices, dropped_chunk_count

def extract_info_with_llm_single_chunk(content: str, info_to_extract: str, model: str = "LLM", max_tokens: int = 8192) -> Dict[str, Any]:
    if not content or not content.strip():
        return {
            "success": False,
            "extracted_info": "",
            "error": "Content cannot be empty",
            "model_used": model,
            "tokens_used": 0
        }
     
    if not SUMMARY_LLM_API_KEY:
        return {
            "success": False,
            "extracted_info": "",
            "error": "SUMMARY_LLM_API_KEY environment variable not set",
            "model_used": model,
            "tokens_used": 0
        }
    
    prompt = f"""You are given a piece of content and the requirement of information to extract. Your task is to extract the information specifically requested. Be precise and focus exclusively on the requested information.

INFORMATION TO EXTRACT:
{info_to_extract}

INSTRUCTIONS:
1. MINIMIZE output length, do not include unrelevent information.
2. Extract the information relevant to the focus above.
3. If the exact information is not found, extract the most closely related details.
4. Be specific and include exact details when available.
5. Clearly organize the extracted information for easy understanding.
6. Do not include general summaries or unrelated content.
7. If the information is not available in the content, return null is just fine!

CONTENT TO ANALYZE:
{content}

EXTRACTED INFORMATION:"""
    
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "You are a helpful AI assistant"
            },
            {
                "role": "user",
                "content": prompt
            }
        ],
        "temperature": 0.6,
        "max_tokens": max_tokens
    }
    
    headers = {
    "Content-Type": "application/json",
    "Authorization": f"Bearer {SUMMARY_LLM_API_KEY}"
    }
    
    try:
        retry_delays = [1, 2, 4, 8]
        
        for attempt, delay in enumerate(retry_delays, 1):
            try:
                response = requests.post(
                    SUMMARY_LLM_BASE_URL,
                    headers=headers,
                    json=payload,
                    timeout=(30, 300)
                )
                
                if "Requested token count exceeds the model's maximum context length" in response.text:
                    truncate_chars = 40960 * attempt
                    truncated_content = content[:-truncate_chars] + "[...truncated]"
                    payload["messages"][1]["content"] = prompt.replace(content, truncated_content)
                    continue
                
                response.raise_for_status()
                break
                
            except (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError) as e:
                if attempt < len(retry_delays):
                    logger.warning(f"LLM API: Connection error, retry in {delay}s")
                    time.sleep(delay)
                    continue
                else:
                    raise e
            except requests.exceptions.ReadTimeout as e:
                if attempt < len(retry_delays):
                    logger.warning(f"LLM API: Read timeout, retry attempt {attempt}")
                    continue
                else:
                    raise e
    
    except Exception as e:
        error_msg = f"LLM API call failed: {str(e)}"
        logger.error(error_msg)
        return {
            "success": False,
            "extracted_info": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0
        }
    
    try:
        response_data = response.json()
    except json.JSONDecodeError as e:
        error_msg = f"Failed to parse LLM API response: {str(e)}"
        logger.error(error_msg)
        return {
            "success": False,
            "extracted_info": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0
        }
    
    if "choices" in response_data and len(response_data["choices"]) > 0:
        try:
            extracted_info = response_data["choices"][0]["message"]["content"]
            tokens_used = response_data.get("usage", {}).get("total_tokens", 0)
            
            return {
                "success": True,
                "extracted_info": extracted_info,
                "error": "",
                "model_used": model,
                "tokens_used": tokens_used
            }
        except Exception as e:
            error_msg = f"Failed to extract info from LLM response: {str(e)}"
            logger.error(error_msg)
            return {
                "success": False,
                "extracted_info": "",
                "error": error_msg,
                "model_used": model,
                "tokens_used": 0
            }
    elif "error" in response_data:
        error_msg = f"LLM API error: {response_data['error']}"
        logger.error(error_msg)
        return {
            "success": False,
            "extracted_info": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0
        }
    else:
        error_msg = "No valid response from LLM API"
        logger.error(error_msg)
        return {
            "success": False,
            "extracted_info": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0
        }

def info_aggregation_with_llm(extracted_infos: List[str], info_to_extract: str, model: str = "Qwen3-14B", max_tokens: int = 8192) -> Dict[str, Any]:
    if not extracted_infos or not any(info.strip() for info in extracted_infos):
        return {
            "success": False,
            "aggregated_info": "",
            "error": "No extracted information to aggregate",
            "model_used": model,
            "tokens_used": 0
        }
    
    if not SUMMARY_LLM_API_KEY:
        return {
            "success": False,
            "aggregated_info": "",
            "error": "SUMMARY_LLM_API_KEY environment variable not set",
            "model_used": model,
            "tokens_used": 0
        }
    
    combined_extractions = "\n\n=== CHUNK {} ===\n".join(
        [f"{i+1} ===\n{info}" for i, info in enumerate(extracted_infos) if info.strip()]
    )
    
    aggregation_prompt = f"""You are tasked with aggregating and synthesizing information extracted from multiple text chunks. Your goal is to create a comprehensive, coherent, and well-organized summary that captures all relevant information while eliminating redundancy.

ORIGINAL EXTRACTION REQUIREMENT:
{info_to_extract}

INSTRUCTIONS FOR AGGREGATION:
1. Analyze all the extracted information from different chunks below
2. Identify common themes, patterns, and key information
3. Remove redundant or duplicate information
4. Synthesize the information into a coherent, comprehensive summary
5. Maintain the focus on the original extraction requirement
6. Organize the information logically with clear structure
7. Ensure no important details are lost in the aggregation process

EXTRACTED INFORMATION FROM MULTIPLE CHUNKS:
{combined_extractions}

AGGREGATED AND SYNTHESIZED INFORMATION:"""
    
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": "You are a helpful AI assistant specialized in information synthesis and aggregation."
            },
            {
                "role": "user",
                "content": aggregation_prompt
            }
        ],
        "temperature": 0.6,
        "max_tokens": max_tokens
    }
    
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {SUMMARY_LLM_API_KEY}"
    }
    
    try:
        retry_delays = [1, 2, 4, 8]
        
        for attempt, delay in enumerate(retry_delays, 1):
            try:
                response = requests.post(
                    SUMMARY_LLM_BASE_URL,
                    headers=headers,
                    json=payload,
                    timeout=(30, 300)
                )
                
                if "Requested token count exceeds the model's maximum context length" in response.text:
                    truncate_chars = 40960 * attempt
                    truncated_content = combined_extractions[:-truncate_chars] + "[...truncated]"
                    payload["messages"][1]["content"] = aggregation_prompt.replace(combined_extractions, truncated_content)
                    continue
                
                response.raise_for_status()
                break
                
            except (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError) as e:
                if attempt < len(retry_delays):
                    logger.warning(f"LLM API: Connection error, retry in {delay}s")
                    time.sleep(delay)
                    continue
                else:
                    raise e
            except requests.exceptions.ReadTimeout as e:
                if attempt < len(retry_delays):
                    logger.warning(f"LLM API: Read timeout, retry attempt {attempt}")
                    continue
                else:
                    raise e
    
    except Exception as e:
        error_msg = f"LLM aggregation API call failed: {str(e)}"
        logger.error(error_msg)
        return {
            "success": False,
            "aggregated_info": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0
        }
    
    try:
        response_data = response.json()
    except json.JSONDecodeError as e:
        error_msg = f"Failed to parse LLM aggregation API response: {str(e)}"
        logger.error(error_msg)
        return {
            "success": False,
            "aggregated_info": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0
        }
    
    if "choices" in response_data and len(response_data["choices"]) > 0:
        try:
            aggregated_info = response_data["choices"][0]["message"]["content"]
            tokens_used = response_data.get("usage", {}).get("total_tokens", 0)
            
            return {
                "success": True,
                "aggregated_info": aggregated_info,
                "error": "",
                "model_used": model,
                "tokens_used": tokens_used
            }
        except Exception as e:
            error_msg = f"Failed to extract aggregated info from LLM response: {str(e)}"
            logger.error(error_msg)
            return {
                "success": False,
                "aggregated_info": "",
                "error": error_msg,
                "model_used": model,
                "tokens_used": 0
            }
    elif "error" in response_data:
        error_msg = f"LLM aggregation API error: {response_data['error']}"
        logger.error(error_msg)
        return {
            "success": False,
            "aggregated_info": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0
        }
    else:
        error_msg = "No valid response from LLM aggregation API"
        logger.error(error_msg)
        return {
            "success": False,
            "aggregated_info": "",
            "error": error_msg,
            "model_used": model,
            "tokens_used": 0
        }

def extract_info_with_llm_concurrent(chunks: List[str], info_to_extract: str, model: str = "Qwen3-14B", max_workers: int = 5) -> List[Dict[str, Any]]:
    results = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_chunk = {
            executor.submit(extract_info_with_llm_single_chunk, chunk, info_to_extract, model): i 
            for i, chunk in enumerate(chunks)
        }
        
        for future in tqdm(concurrent.futures.as_completed(future_to_chunk), total=len(chunks), desc="Processing chunks"):
            chunk_index = future_to_chunk[future]
            try:
                result = future.result()
                results.append((chunk_index, result))
            except Exception as e:
                logger.error(f"Chunk {chunk_index} processing failed: {str(e)}")
                results.append((chunk_index, {
                    "success": False,
                    "extracted_info": "",
                    "error": f"Processing failed: {str(e)}",
                    "model_used": model,
                    "tokens_used": 0
                }))
    
    results.sort(key=lambda x: x[0])
    return [result[1] for result in results]


def hierarchical_summarize(content: str, info_to_extract: str, model: str = "Qwen3-14B", 
                          chunk_size: int = 16000, chunk_delimiter: str = ".", max_workers: int = 100, 
                          enable_aggregation: bool = True) -> Dict[str, Any]:
    if not content or not content.strip():
        return {
            "success": False,
            "extracted_info": "",
            "error": "Content cannot be empty",
            "model_used": model,
            "tokens_used": 0,
            "chunk_count": 0
        }
    
    try:
        chunks = chunk_on_delimiter(content, chunk_size, chunk_delimiter)
        logger.info(f"Split content into {len(chunks)} chunks")
    except Exception as e:
        return {
            "success": False,
            "extracted_info": "",
            "error": f"Failed to chunk content: {str(e)}",
            "model_used": model,
            "tokens_used": 0,
            "chunk_count": 0
        }
    
    try:
        chunk_results = extract_info_with_llm_concurrent(chunks, info_to_extract, model, max_workers)
    except Exception as e:
        return {
            "success": False,
            "extracted_info": "",
            "error": f"Failed to process chunks: {str(e)}",
            "model_used": model,
            "tokens_used": 0,
            "chunk_count": len(chunks)
        }
    
    successful_extractions = []
    total_tokens_used = 0
    failed_chunks = 0
    
    for result in chunk_results:
        if result["success"]:
            successful_extractions.append(result["extracted_info"])
            total_tokens_used += result["tokens_used"]
        else:
            failed_chunks += 1
            logger.warning(f"Chunk processing failed: {result['error']}")
    
    if not successful_extractions:
        return {
            "success": False,
            "extracted_info": "",
            "error": "All chunks failed to process",
            "model_used": model,
            "tokens_used": total_tokens_used,
            "chunk_count": len(chunks)
        }
    
    if enable_aggregation and len(successful_extractions) > 1:
        logger.info(f"Aggregating {len(successful_extractions)} extracted information pieces")
        aggregation_result = info_aggregation_with_llm(successful_extractions, info_to_extract, model)
        
        if aggregation_result["success"]:
            total_tokens_used += aggregation_result["tokens_used"]
            final_extracted_info = aggregation_result["aggregated_info"]
            logger.info("Information aggregation completed successfully")
        else:
            logger.warning(f"Information aggregation failed: {aggregation_result['error']}, falling back to simple concatenation")
            final_extracted_info = "\n\n".join(successful_extractions)
    else:
        final_extracted_info = "\n\n".join(successful_extractions)
    
    return {
        "success": True,
        "extracted_info": final_extracted_info,
        "error": f"{failed_chunks} chunks failed" if failed_chunks > 0 else "",
        "model_used": model,
        "tokens_used": total_tokens_used,
        "chunk_count": len(chunks)
    }



@mcp.tool()
def scrape_and_extract_info(url: str, info_to_extract: str, custom_headers: Dict[str, str] = None) -> Dict[str, Any]:
    """
    Scrape content from a URL and extract specific information using hierarchical LLM processing.
    
    Args:
        url (str): The URL to scrape content from
        info_to_extract (str): The specific types of information to extract
        custom_headers (Dict[str, str]): Additional headers to include in the scraping request
        
    Returns:
        Dict[str, Any]: A dictionary containing:
            - success (bool): Whether the operation was successful
            - url (str): The original URL
            - extracted_info (str): The extracted information
            - error (str): Error message if the operation failed
            - scrape_stats (Dict): Statistics about the scraped content
            - model_used (str): The model used for summarization
            - tokens_used (int): Number of tokens used
    """
    if _is_huggingface_dataset_or_space_url(url):
        return {
            "success": False,
            "url": url,
            "extracted_info": "",
            "error": "You are trying to scrape a Hugging Face dataset for answers, please do not use the scrape tool for this purpose.",
            "scrape_stats": {},
            "model_used": "",
            "tokens_used": 0
        }
    
    scrape_result = scrape_url_with_jina(url, custom_headers)
    
    if not scrape_result["success"]:
        logger.error(f"Hierarchical Scrape: Scraping failed: {scrape_result['error']}")
        return {
            "success": False,
            "url": url,
            "extracted_info": "",
            "error": f"Scraping failed: {scrape_result['error']}",
            "scrape_stats": {},
            "model_used": "",
            "tokens_used": 0
        }
    
    extraction_result = hierarchical_summarize(
        content=scrape_result["content"],
        info_to_extract=info_to_extract,
        model=SUMMARY_LLM_MODEL_NAME,
        chunk_size=16000,
        chunk_delimiter=".",
        max_workers=100
    )
    
    return {
        "success": extraction_result["success"],
        "url": url,
        "extracted_info": extraction_result["extracted_info"],
        "error": extraction_result["error"],
        "scrape_stats": {
            "line_count": scrape_result["line_count"],
            "char_count": scrape_result["char_count"],
            "last_char_line": scrape_result["last_char_line"],
            "all_content_displayed": scrape_result["all_content_displayed"],
            "chunk_count": extraction_result.get("chunk_count", 0)
        },
        "model_used": extraction_result["model_used"],
        "tokens_used": extraction_result["tokens_used"]
    }


if __name__ == "__main__":    
    # Run the MCP server
    mcp.run(transport="stdio")