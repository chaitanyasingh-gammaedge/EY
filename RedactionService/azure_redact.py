import os
import ssl
import time
import httpx
from azure.ai.textanalytics import TextAnalyticsClient
from azure.core.credentials import TokenCredential
from azure.identity import ClientSecretCredential
from azure.core.pipeline.policies import ProxyPolicy, BearerTokenCredentialPolicy
from azure.core.pipeline import PipelineRequest, PipelineContext
from dotenv import load_dotenv
load_dotenv()
import re
import logging
import requests
from typing import Dict, List, Tuple, Optional, Any, Union
from logging.handlers import RotatingFileHandler
# Set up logging

def setup_logging():
    """Configure production-ready logging with file rotation"""
    # Create logs directory if it doesn't exist
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(log_dir, exist_ok=True)
    
    # Configure the root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    
    # Clear any existing handlers to avoid duplication
    if root_logger.handlers:
        root_logger.handlers.clear()
    
    # Create formatter for detailed logs
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    # Add rotating file handler (10MB max size, keep 10 backup files)
    log_file = os.path.join(log_dir, "redaction.log")
    file_handler = RotatingFileHandler(
        log_file, 
        maxBytes=10*1024*1024,  # 10MB
        backupCount=10,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(logging.INFO)
    root_logger.addHandler(file_handler)
    
    # Optionally add console handler for development
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    console_handler.setLevel(logging.WARNING)  # Only warnings and errors to console
    root_logger.addHandler(console_handler)
    
    return logging.getLogger("redaction")

# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
# logger = logging.getLogger("payslip_redaction")
logger = setup_logging()
logger.info("Redaction service initialized")


def get_azure_token(tenant_id, client_id, client_secret, ssl_cert_path, scope="https://cognitiveservices.azure.com/.default"):
    """Get an Azure AD token using client credentials (Azure Identity)."""
    # Use Azure Identity library for token acquisition (like plain_text.py)
    client_credential = ClientSecretCredential(
        tenant_id=tenant_id,
        client_id=client_id,
        client_secret=client_secret
    )
    token = client_credential.get_token(scope)
    return token.token


def redact_pii_with_requests_working(text, endpoint, token=None, ssl_cert_path=None, proxy_url=None,
                            max_retries=3, return_entities=False,return_mapping=False, verify_ssl=True,
                            pii_categories=None, domain_filter=None):
    """
    Call Azure Text Analytics PII endpoint with enhanced layout preservation.
    """
    import requests
    import time
    import re
    mapping = {}
    if not endpoint:
        raise RuntimeError("Azure endpoint required")
    
    # Configure SSL settings directly
    if ssl_cert_path and os.path.exists(ssl_cert_path):
        os.environ["REQUESTS_CA_BUNDLE"] = ssl_cert_path
        os.environ["SSL_CERT_FILE"] = ssl_cert_path
    
    # Prepare headers with token
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    
    # Set up proxy configuration
    proxies = None
    if proxy_url:
        proxies = {"http": proxy_url, "https": proxy_url}
    
    # Default domain filter if none specified (optimize for document preservation)
    if domain_filter is None:
        domain_filter = "phi,protected_health_information,eu_gdpr,australia,canada"
    
    # Prepare request body with advanced options
    body = {
        "documents": [
            {
                "id": "1", 
                "text": text, 
                "language": "en"
            }
        ],
        "domain": domain_filter,
        "piiCategories": pii_categories,
        # These options help preserve document structure
        "modelVersion": "latest",
        "statisticsIncluded": True,
        "disableServiceLogs": True,
        # Add parameters to improve redaction formatting
        "redactionCharacter": "X",  # Using X instead of * can be more readable
        "stringIndexType": "TextElements_v8"  # Better Unicode handling
    }
    
   # Make the request with retries
    url = f"{endpoint}/text/analytics/v3.1/entities/recognition/pii"
    
    for attempt in range(1, max_retries + 1):
        try:
            resp = requests.post(
                url,
                headers=headers,
                json=body,
                proxies=proxies,
                verify=False  # CAUTION: Disables SSL verification
            )
            resp.raise_for_status()
            data = resp.json()
            if "documents" in data and data["documents"]:
                doc = data["documents"][0]
                redacted_text = doc.get("redactedText", "")
                
                # Get entities to improve redaction formatting
                entities = []
                for ent in doc.get("entities", []):
                    offset = ent.get("offset")
                    length = ent.get("length")
                    entity_info = {
                        "text": ent.get("text"),
                        "start": offset,
                        "end": (offset + length) if offset is not None and length is not None else None,
                        "category": ent.get("category"),
                        "subcategory": ent.get("subcategory"),
                        "confidence": ent.get("confidenceScore"),
                        "length": length
                    }
                    entities.append(entity_info)
                
                # Improve redaction format by replacing default redaction with better formatting
                improved_text = redacted_text
                if entities:
                    # Sort entities by position to process them in reverse order
                    sorted_entities = sorted(entities, key=lambda e: e.get("start", 0) or 0, reverse=True)
                    
                    # Determine what redaction character Azure actually used (usually * or X)
                    # Check the first entity's position in the redacted text to determine the character
                    redaction_char = "*"  # Default assumption
                    if entities and "start" in entities[0] and entities[0]["start"] is not None:
                        start_pos = entities[0]["start"]
                        length = entities[0]["length"] if "length" in entities[0] else 1
                        if start_pos < len(redacted_text):
                            # Check what character is at the redacted position
                            sample_char = redacted_text[start_pos]
                            if sample_char in ["*", "X", "#"]:  # Common redaction characters
                                redaction_char = sample_char
                    
                    # Now process each entity
                    for entity in sorted_entities:
                        entity_text = entity.get("text", "")
                        entity_cat = entity.get("category", "PII")
                        
                        if entity_text and entity.get("start") is not None:
                            # Create a properly formatted replacement that maintains spacing
                            redaction_placeholder = f"[{entity_cat}:{'-' * len(entity_text)}]"
                            # Store original text in mapping for unredaction
                            mapping[redaction_placeholder] = entity_text
                            
                           # Find runs of redaction characters matching the entity length
                        if redaction_char in ['*', '+', '.', '?', '^', '$', '(', ')', '[', ']', '{', '}', '|', '\\']: 
                            # Escape special regex characters
                            pattern = f"\\{redaction_char}{{{len(entity_text)}}}"
                        else:
                            pattern = f"{redaction_char}{{{len(entity_text)}}}"

                        # Use regex to find the pattern, but only replace once
                        improved_text = re.sub(pattern, redaction_placeholder, improved_text, count=1)
                
                if return_entities and return_mapping:
                    return improved_text, entities, mapping
                if return_mapping:
                    return improved_text, mapping
                if return_entities:
                    return improved_text, entities
                return improved_text
            # no documents
            raise RuntimeError(f"No documents in response: {data}")
        except Exception as e:
            if attempt == max_retries:
                raise
            time.sleep(2 ** (attempt - 1))
    
    return "Failed after all retry attempts"

def unredact_text_working(redacted_text, mapping):
    """
    Replace redaction placeholders with original values.
    
    Args:
        redacted_text: Text containing redaction placeholders
        mapping: Dictionary mapping placeholders to original values
    
    Returns:
        Text with placeholders replaced by original values
    """
    if not mapping:
        return redacted_text
        
    result = redacted_text
    # Sort keys by length (descending) to avoid partial replacements
    for placeholder in sorted(mapping.keys(), key=len, reverse=True):
        result = result.replace(placeholder, mapping[placeholder])
    
    return result

def redact_pii_with_requests(
    text: str, 
    endpoint: str, 
    token: Optional[str] = None, 
    ssl_cert_path: Optional[str] = None, 
    proxy_url: Optional[str] = None,
    max_retries: int = 3, 
    return_entities: bool = False,
    return_mapping: bool = True, 
    verify_ssl: bool = False,
    pii_categories: Optional[List[str]] = None, 
    domain_filter: Optional[str] = None
):
    """
    Call Azure Text Analytics PII endpoint with enhanced layout preservation.
    Handles large documents by splitting them into smaller chunks.
    """
    import requests
    import time
    import re
    
    if not endpoint:
        raise RuntimeError("Azure endpoint required")
    
    # Configure SSL settings
    if ssl_cert_path and os.path.exists(ssl_cert_path):
        os.environ["REQUESTS_CA_BUNDLE"] = ssl_cert_path
        os.environ["SSL_CERT_FILE"] = ssl_cert_path
    else:
        print("**********CERT NOT THERE**********")
    # Set up proxies
    proxies = None
    if proxy_url:
        proxies = {"http": proxy_url, "https": proxy_url}
    
    # Set default domain filter if none specified
    if domain_filter is None:
        domain_filter = "phi"
    
    # Set up authentication headers
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    
    # Check if text needs to be chunked (approximate check)
    MAX_CHUNK_SIZE = 5000  # Characters per chunk (conservative estimate)
    
    # Initialize combined results
    combined_redacted_text = ""
    combined_entities = []
    combined_mapping = {}
    
    # Split text into manageable chunks if needed
    if len(text) > MAX_CHUNK_SIZE:
        logger.info(f"Text length ({len(text)} chars) exceeds chunk size. Splitting into chunks.")
        
        # Split by paragraphs to maintain context
        paragraphs = text.split('\n')
        chunks = []
        current_chunk = ""
        
        for paragraph in paragraphs:
            # If adding this paragraph would exceed the chunk size, start a new chunk
            if len(current_chunk) + len(paragraph) > MAX_CHUNK_SIZE and current_chunk:
                chunks.append(current_chunk)
                current_chunk = paragraph + "\n"
            else:
                current_chunk += paragraph + "\n"
        
        # Add the last chunk if it's not empty
        if current_chunk:
            chunks.append(current_chunk)
        
        logger.info(f"Split text into {len(chunks)} chunks")
        
        # Process each chunk
        for i, chunk in enumerate(chunks):
            logger.info(f"Processing chunk {i+1}/{len(chunks)}")
            
            # Process this chunk and get results
            chunk_result = process_text_chunk(
                chunk, endpoint, headers, proxies, max_retries, 
                pii_categories, domain_filter, verify_ssl
            )
            
            if not chunk_result:
                logger.error(f"Failed to process chunk {i+1}")
                continue
                
            chunk_redacted_text = chunk_result.get("redacted_text", "")
            chunk_entities = chunk_result.get("entities", [])
            chunk_mapping = chunk_result.get("mapping", {})
            
            # Adjust entity positions for combined text
            offset = len(combined_redacted_text)
            for entity in chunk_entities:
                if "start" in entity and entity["start"] is not None:
                    entity["start"] += offset
                if "end" in entity and entity["end"] is not None:
                    entity["end"] += offset
            
            # Combine results
            combined_redacted_text += chunk_redacted_text
            combined_entities.extend(chunk_entities)
            combined_mapping.update(chunk_mapping)
    else:
        # Text is small enough to process in one go
        result = process_text_chunk(
            text, endpoint, headers, proxies, max_retries, 
            pii_categories, domain_filter, verify_ssl
        )
        
        if not result:
            raise RuntimeError("Failed to process text")
            
        combined_redacted_text = result.get("redacted_text", "")
        combined_entities = result.get("entities", [])
        combined_mapping = result.get("mapping", {})
    
    # Return based on requested return values
    if return_entities and return_mapping:
        print("RETURNING 1")
        return combined_redacted_text, combined_entities, combined_mapping
    if return_mapping:
        print("RETURNING 2")
        return combined_redacted_text, combined_mapping
    if return_entities:
        print("RETURNING 3")
        return combined_redacted_text, combined_entities
    
    return combined_redacted_text


def process_text_chunk(
    text, endpoint, headers, proxies, max_retries, 
    pii_categories, domain_filter, verify_ssl
):
    """Process a single chunk of text with Azure PII detection"""
    import requests
    import time
    import re
    
    url = f"{endpoint}/text/analytics/v3.1/entities/recognition/pii"
    print("**********HERE 6**********", url)
    
    # Prepare request body
    body = {
        "documents": [
            {
                "id": "1", 
                "text": text, 
                "language": "en"
            }
        ],
        "domain": domain_filter,
        "piiCategories": pii_categories,
        "modelVersion": "latest",
        "statisticsIncluded": True,
        "disableServiceLogs": True,
        "redactionCharacter": "X",
        "stringIndexType": "TextElements_v8"
    }
    
    for attempt in range(1, max_retries + 1):
        try:
            # Make the request
            resp = requests.post(
                url,
                headers=headers,
                json=body,
                proxies=proxies,
                verify=verify_ssl,
                timeout=(10, 30)  # Connection timeout, read timeout
            )
            resp.raise_for_status()
            data = resp.json()
            print("**********HERE 7**********")
            # Check for errors in the response
            if "errors" in data and data["errors"]:
                error = data["errors"][0]["error"]
                logger.error(f"API error: {error.get('code')} - {error.get('message')}")
                
                # If document too large, return special error
                if "InvalidDocument" in str(error) and "too large" in str(error):
                    raise ValueError(f"Document too large: {error.get('message')}")
                    
                # For other errors, retry
                if attempt == max_retries:
                    raise RuntimeError(f"API error after {max_retries} attempts: {error}")
                time.sleep(2 ** (attempt - 1))
                continue
            
            # Process successful response
            if "documents" in data and data["documents"]:
                doc = data["documents"][0]
                redacted_text = doc.get("redactedText", "")
                entities = []
                mapping = {}
                
                # Extract entity information
                for ent in doc.get("entities", []):
                    offset = ent.get("offset")
                    length = ent.get("length")
                    text_value = ent.get("text", "")
                    category = ent.get("category", "")
                    confidence = ent.get("confidenceScore", 0)
                    
                    entity_info = {
                        "text": text_value,
                        "start": offset,
                        "end": (offset + length) if offset is not None and length is not None else None,
                        "category": category,
                        "subcategory": ent.get("subcategory"),
                        "confidence": confidence,
                        "length": length
                    }
                    entities.append(entity_info)
                
                # Create mapping with improved placeholders
                if entities:
                    sorted_entities = sorted(entities, key=lambda e: e.get("start", 0) or 0, reverse=True)
                    
                    # Determine redaction character
                    redaction_char = "X"
                    if entities and "start" in entities[0] and entities[0]["start"] is not None:
                        start_pos = entities[0]["start"]
                        if start_pos < len(redacted_text):
                            sample_char = redacted_text[start_pos]
                            if sample_char in ["*", "X", "#"]:
                                redaction_char = sample_char
                    
                    # Create placeholders and mapping
                    for entity in sorted_entities:
                        entity_text = entity.get("text", "")
                        entity_cat = entity.get("category", "PII")
                        
                        if entity_text and entity.get("start") is not None:
                            # Create placeholder with category
                            redaction_placeholder = f"[{entity_cat}:{'-' * len(entity_text)}]"
                            
                            # Store mapping with confidence
                            mapping[redaction_placeholder] = {
                                "text": entity_text,
                                "confidence": entity.get("confidence", 0),
                                "category": entity_cat
                            }
                
                return {
                    "redacted_text": redacted_text,
                    "entities": entities,
                    "mapping": mapping
                }
            
            # No documents in response
            logger.error(f"No documents in response: {data}")
            if attempt == max_retries:
                raise RuntimeError(f"No documents in response after {max_retries} attempts")
            time.sleep(2 ** (attempt - 1))
            
        except Exception as e:
            logger.error(f"Error processing chunk (attempt {attempt}/{max_retries}): {str(e)}")
            if attempt == max_retries:
                raise
            time.sleep(2 ** (attempt - 1))
    
    return None


def process_text_chunk_1(
    text, endpoint, headers, proxies, max_retries, 
    pii_categories, domain_filter, verify_ssl
):
    """
    Process a single chunk of text with Azure PII detection using the SDK.
    """
    from azure.ai.textanalytics import TextAnalyticsClient
    from azure.core.credentials import AzureKeyCredential
    from azure.identity import ClientSecretCredential

    # Extract credentials from environment or headers
    tenant_id = os.environ.get("TENANT_ID")
    client_id = os.environ.get("REDACT_CLIENT_ID")
    client_secret = os.environ.get("REDACT_CLIENT_SECRET")
    azure_endpoint = endpoint
    print("**********HERE 6A**********", client_id)

    # Use Azure Identity for authentication
    credential = ClientSecretCredential(
        tenant_id=tenant_id,
        client_id=client_id,
        client_secret=client_secret
    )
    print("**********HERE 7**********")
    # Create the Text Analytics client
    client = TextAnalyticsClient(endpoint=azure_endpoint, credential=credential)
    print("**********HERE 8**********", client)

    # Prepare the document
    documents = [{
        "id": "1",
        "language": "en",
        "text": text
    }]

    # Call the SDK method for PII recognition
    try:
        print("**********HERE 9**********")

        response = client.recognize_pii_entities(
            documents,
            categories_filter=pii_categories,
            # domain_filter=domain_filter,
            model_version="latest",
            string_index_type="TextElements_v8"
        )
        print("**********HERE 10**********", response)

    except Exception as e:
        logger.error(f"SDK call failed 1234: {str(e)}")
        return None

    # Parse the SDK response
    for doc in response:
        if doc.is_error:
            logger.error(f"SDK error: {doc.error.code} - {doc.error.message}")
            return None

        redacted_text = doc.redacted_text
        entities = []
        mapping = {}

        for ent in doc.entities:
            entity_info = {
                "text": ent.text,
                "start": ent.offset,
                "end": ent.offset + ent.length if ent.offset is not None and ent.length is not None else None,
                "category": ent.category,
                "subcategory": getattr(ent, "subcategory", None),
                "confidence": ent.confidence_score,
                "length": ent.length
            }
            entities.append(entity_info)

        # Create mapping with improved placeholders
        if entities:
            sorted_entities = sorted(entities, key=lambda e: e.get("start", 0) or 0, reverse=True)
            for entity in sorted_entities:
                entity_text = entity.get("text", "")
                entity_cat = entity.get("category", "PII")
                if entity_text and entity.get("start") is not None:
                    redaction_placeholder = f"[{entity_cat}:{'-' * len(entity_text)}]"
                    mapping[redaction_placeholder] = {
                        "text": entity_text,
                        "confidence": entity.get("confidence", 0),
                        "category": entity_cat
                    }

        return {
            "redacted_text": redacted_text,
            "entities": entities,
            "mapping": mapping
        }

    return None

def unredact_text(redacted_text: str, mapping: Dict[str, Any], 
                 preserve_formatting: bool = True,
                 partial_match: bool = False) -> str:
    """
    Replace redaction placeholders with original values, prioritizing highest confidence mappings.
    
    Args:
        redacted_text: Text containing redaction placeholders like [Category:------]
        mapping: Dictionary mapping placeholders to original values with confidence scores
        preserve_formatting: Whether to maintain whitespace/formatting during replacement
        partial_match: Whether to attempt partial placeholder matches when exact match fails
    
    Returns:
        Text with placeholders replaced by original sensitive values
    """
    if not mapping:
        logger.info("No mapping provided for unredaction, returning text as-is")
        return redacted_text
    
    if not redacted_text:
        logger.warning("Empty text provided for unredaction")
        return ""
    
    try:
        result = redacted_text
        placeholder_count = 0
        
        # Handle both old and new mapping formats
        is_enhanced_mapping = isinstance(next(iter(mapping.values())), dict) if mapping else False
        #print("is_enhanced_mapping", is_enhanced_mapping)
        # Create a priority queue of replacements based on confidence
        replacements = []
        
        # Process all mappings and sort by confidence
        for value, placeholder in mapping.items():
            if is_enhanced_mapping:
                # New format with confidence scores
                original_text = value["text"]
                confidence = value["confidence"]
                category = value.get("category", "")
            else:
                # Legacy format (backward compatibility)
                original_text = value
                confidence = 0.5  # Default confidence
                category = ""
                
            # Add to our replacement list with confidence
            replacements.append({
                "placeholder": placeholder,
                "original": original_text,
                "confidence": confidence,
                "category": category,
                "length": len(placeholder)  # For prioritizing longer matches
            })
        #print("Replacements before sorting:", replacements)
        # Sort replacements by confidence (high to low) and length (long to short)
        replacements.sort(key=lambda x: (x["confidence"], x["length"]), reverse=True)
        
        # Track which parts of the text have been replaced to avoid overlaps
        replaced_spans = []
        
        # First pass: Make replacements in order of confidence
        for replacement in replacements:
            placeholder = replacement["placeholder"]
            original = replacement["original"]
            
            # Find all occurrences of this placeholder
            for match in re.finditer(re.escape(placeholder), result):
                start, end = match.span()
                
                # Check if this span overlaps with any already replaced span
                overlap = False
                for span_start, span_end in replaced_spans:
                    if start < span_end and end > span_start:
                        overlap = True
                        break
                
                if not overlap:
                    # Apply special formatting based on category if needed
                    formatted_value = original
                    if "[Employee:" in placeholder or "[Person:" in placeholder:
                        # Capitalize names properly
                        formatted_value = ' '.join(word.capitalize() for word in original.split())
                    
                    # Replace just this occurrence
                    before = result[:start]
                    after = result[end:]
                    result = before + formatted_value + after
                    #print("Result after replacement:", result)
                    # Track the replacement
                    replaced_spans.append((start, start + len(formatted_value)))
                    placeholder_count += 1
                    
                    # Adjust positions of all subsequent spans
                    span_shift = len(formatted_value) - (end - start)
                    if span_shift != 0:
                        replaced_spans = [(s, e + span_shift if s >= end else e) 
                                         for s, e in replaced_spans]
        
        # Only do partial matching if enabled and needed
        if partial_match and placeholder_count == 0:
            # Similar logic for partial matching but with confidence priority
            # Create pattern mappings sorted by confidence
            pattern_mappings = []
            
            for placeholder, value in mapping.items():
                if '[' in placeholder and ']' in placeholder and ':' in placeholder:
                    # Extract category and length
                    category_match = re.match(r'\[(.*?):([-]+)\]', placeholder)
                    if category_match:
                        category, dashes = category_match.groups()
                        dash_length = len(dashes)
                        pattern = re.compile(rf'\[{re.escape(category)}:[-]{{{dash_length-2},{dash_length+2}}}\]')
                        
                        # Get original text and confidence
                        if is_enhanced_mapping:
                            original = value["text"]
                            confidence = value["confidence"]
                        else:
                            original = value
                            confidence = 0.5
                            
                        pattern_mappings.append({
                            "pattern": pattern,
                            "original": original,
                            "confidence": confidence
                        })
            
            # Sort by confidence
            pattern_mappings.sort(key=lambda x: x["confidence"], reverse=True)
            
            # Apply pattern-based replacements in confidence order
            for mapping_item in pattern_mappings:
                pattern = mapping_item["pattern"]
                original = mapping_item["original"]
                matches = pattern.findall(result)
                for match in matches:
                    print("\nPartial match found:", match)
                    result = result.replace(match, original)
                    placeholder_count += 1
        
        # Preserve document formatting if requested
        if preserve_formatting:
            # Fix any double spaces created during replacement
            result = re.sub(r'  +', ' ', result)
            # Preserve table alignment in payslips by maintaining tab structure
            result = re.sub(r'\t +', '\t', result)
        
        logger.info(f"Unredacted {placeholder_count} placeholders in text with confidence prioritization")
        return result
        
    except Exception as e:
        logger.error(f"Error during unredaction: {str(e)}")
        # Fail gracefully in production by returning original text
        return redacted_text
    

def getTokenForRedaction():
    tenant_id = os.environ.get("TENANT_ID")
    client_id = os.environ.get("REDACT_CLIENT_ID")
    client_secret = os.environ.get("REDACT_CLIENT_SECRET")
    ssl_cert_path = os.environ.get("SSL_CERT_PATH")
    
    # # Proxy configuration (if needed)
    # proxy_url = os.environ.get("PROXY_URL")
    # proxy_user = os.environ.get("PROXY_USERNAME")
    # proxy_pass = os.environ.get("PROXY_PASSWORD")
    
    # Get Azure token
    token = get_azure_token(tenant_id, client_id, client_secret, ssl_cert_path)
    return token
    

# Example usage
if __name__ == "__main__":
    # Load variables from environment
    tenant_id = os.environ.get("TENANT_ID")
    client_id = os.environ.get("REDACT_CLIENT_ID")
    client_secret = os.environ.get("REDACT_CLIENT_SECRET")
    ssl_cert_path = os.environ.get("SSL_CERT_PATH")
    azure_endpoint = os.environ.get("AZURE_ENDPOINT", "https://lang-rpa-blueprism-weu-nonprod.cognitiveservices.azure.com/")
    
    # Proxy configuration (if needed)
    proxy_url = os.environ.get("PROXY_URL_FULL")
    
    # Get Azure token
    token = get_azure_token(tenant_id, client_id, client_secret, ssl_cert_path)
    
    # Sample text to redact
    sample_text = "Hello, my name is John Smith. My email is john.smith@example.com and my phone is (555) 123-4567."
    
    # Call redaction
   # Call direct requests implementation instead
    redacted_text = redact_pii_with_requests(
        sample_text,
        azure_endpoint,
        token,
        ssl_cert_path,
        proxy_url,
    )
    # redacted_text()
    print("Original:", sample_text)
    print("Redacted:", redacted_text)

