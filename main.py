import asyncio
import json
import re
import os
import base64
import time
from typing import Dict, List, Optional, Any, TypedDict
from pathlib import Path
import logging
import certifi
from dataclasses import dataclass, field
import warnings

import traceback
from urllib3.exceptions import InsecureRequestWarning
warnings.filterwarnings("ignore", category=InsecureRequestWarning)

_ssl_cert = os.getenv("SSL_CERT_PATH") or certifi.where()
os.environ.setdefault("SSL_CERT_FILE", _ssl_cert)
os.environ.setdefault("REQUESTS_CA_BUNDLE", _ssl_cert)

from langgraph.graph import StateGraph, END
from pydantic import BaseModel,Field
import uvicorn
from fastapi import FastAPI, UploadFile, File, HTTPException, Form
from fastapi.responses import JSONResponse
import docx
import PyPDF2
import openpyxl
import aiofiles
import pdfplumber
from pdf2image import convert_from_path
import pytesseract
import httpx
from azure.identity import ClientSecretCredential
from azure.ai.textanalytics import PiiEntityCategory
from enum import Enum
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from RedactionService.azure_redact import redact_pii_with_requests, unredact_text, getTokenForRedaction
from RedactionService.extract_pdf_redact import extract_and_redact_pdf_text
from document_processor import MultiFileTextExtractor  
from azure_client import AzureOpenaiClient
from token_chunker import build_prompt_chunks,merge_chunked_final_responses
from config import AppConfig
from logging_config import get_logger

import datetime


from dotenv import load_dotenv
load_dotenv()

logger = get_logger(__name__)


class DocumentProcessingState(TypedDict):
    documents: List[Dict[str, Any]]
    extracted_text: Dict[str, str]
    redacted_text: Dict[str, str]
    azure_redacted_text: Dict[str, str]
    azure_redaction_mappings: Dict[str, Dict[str, Any]]
    processing_results: Dict[str, Dict[str, Any]]  # New: cleaner per-document organization
    openai_response: Optional[str]
    unredacted_response: Optional[str]
    final_result: Optional[Dict[str, Any]]
    error: Optional[str]
    fields_needed: List[str]
    gridlist: Optional[List[Dict[str, Any]]]
    field_details: Dict[str, Dict[str, Any]]
    custom_prompt: Optional[str]
    use_azure_redaction: bool
    doc_info: Optional[List[Dict[str,Any]]] 
    processing_metadata: Dict[str, Any]

    
class ProcessingRequest(BaseModel):
    fields_needed: List[str]
    openai_prompt: str
    use_azure_redaction: bool = Field(default=True)
    custom_prompt: Optional[str] = Field(None, max_length=10000)
    
class ProcessingStatus(str, Enum):
    """Processing status enumeration"""
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success" 
    FAILED = "failed"
    IN_PROGRESS = "in_progress"

processor = MultiFileTextExtractor()
# client=AzureOpenaiClient()
# print("azure openai client in main",client.get_azure_openai_client())
# print("client.azure_openai_client",client.azure_openai_client)
@dataclass
class ProcessingResult:
    """Structured processing result"""
    status: ProcessingStatus
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)
    processing_time: float = 0.0
    
    
async def extract_text_node(state: DocumentProcessingState) -> DocumentProcessingState:
    start_time=time.time()
    current_time = datetime.datetime.now().strftime("%H:%M:%S")
    print("extraction node starttime",current_time) 
    logger.info("Extracting text from documents...")
    # print("Extracting text from documents...", state["documents"])
    results = []
    errors = {}
    documents = state.get("documents", [])
    
    try:
        documents = state.get("documents", [])
        print("documents",documents)
        if not documents:
            raise ValueError("No documents provided for text extraction")
            
        # Process all documents concurrently using the existing extract_text_from_files method
        file_info = [(doc["file_path"], doc["file_type"]) for doc in documents]
        file_path=''
        file_type=''
        for path,type in file_info:
            file_path=path
            file_type=type
        
        # logger.info(f"Starting concurrent text extraction for {len(file_info)} documents")
        start_time=time.time()
        current_time = datetime.datetime.now().strftime("%H:%M:%S")
        print("extraction node starttime1",current_time) 
        extraction_results = await processor.extract_text_from_files(file_info)
        # extraction_results = await processor.extract_text_from_file(file_path,file_type)
       
        
        print("extraction time node:",time.time()-start_time)
        
        # Process results and match with original document info
        for idx, doc in enumerate(documents):
            result = extraction_results[idx] if idx < len(extraction_results) else None
            file_name = doc.get("name") or os.path.basename(doc.get("file_path", ""))
            documen_id= doc.get("doc_id", f"doc_{idx+1}")
        
            print("docccID",documen_id)
            if result is None:
                logger.error(f"No extraction result for {file_name}")
                results.append({
                    "file_name": file_name,
                    "document_id":documen_id,
                    "extracted_text": "",
                    "s3_object": "",
                    "error": "No extraction result"
                })
                errors[file_name] = "No extraction result"
            else:
                error_msg = ""
                if not result.get("extracted_text"):
                    error_msg = "No text extracted"
                    errors[file_name] = error_msg
                    
                result_dict = {
                    "file_name": file_name,
                    "document_id":documen_id,
                    "extracted_text": result.get("extracted_text", ""),
                    "s3_object": result.get("s3_object", "")
                }
                if error_msg:
                    result_dict["error"] = error_msg
                results.append(result_dict)

        # print("extracted result_________@",results)
        state["extracted_text"] = results
        logger.info(f"Extracted text for {len(results)} documents concurrently.")
        print(f"processing_time for extract NODE, doc({file_name}):=",time.time()-start_time)
        return state
    
    except Exception as e:
        logger.error(f"Error in extract_text_node: {str(e)}")
        state["error"] = f"Text extraction failed: {str(e)}"
        return state
# async def redact_text_node(state: DocumentProcessingState) -> DocumentProcessingState:
#     start_time=time.time()
#     current_time = datetime.datetime.now().strftime("%H:%M:%S")
#     print("redaction node starttime",current_time) 
#     logger.info("Redacting sensitive information from documents...")
    
#     try:
#         extracted_texts = state["extracted_text"]
        
#         if not extracted_texts:
#                 raise ValueError("No extracted text available for redaction")
            
#         use_azure_redaction = state.get("use_azure_redaction", True)
#         language_code = state.get("language_code", "en")
#         # Process each document's redaction concurrently
#         async def redact_single_document(doc_data):
#             #try:
#             file_name = doc_data.get("file_name", "unknown")
#             text = doc_data.get("extracted_text", "")
            
#             if not text.strip():
#                 logger.warning(f"No text to redact for {file_name}")
#                 return {
#                     "file_name": file_name,
#                     "redacted_text": "",
#                     "entity_map": {},
#                     "redaction_skipped": True
#                 }
            
#             # Go back to using DocumentRedactionService (but create fresh instance per document)
#             logger.info(f"Applying redaction to {file_name}")
            
#             # Try multiple approaches to handle token expiration issues
#             logger.info(f"Attempting redaction for {file_name}")
            
#             # Use DocumentRedactionService with security validation
#             try:
#                 if not use_azure_redaction:
#                         logger.info(f"Skipping redaction for {file_name} (disabled)")
#                         return {
#                             "file_name": file_name,
#                             "redacted_text": text,
#                             "entity_map": {},
#                             "redaction_skipped": True
#                         }
                    
#                 logger.info(f"Applying redaction to {file_name} with language: {language_code}")
                
#                 from RedactionService.redaction_service import DocumentRedactionService
#                 print("started service redactionservic d------")
#                 redaction_service = DocumentRedactionService()
#                 # Log original text before redaction
#                 logger.info(f"BEFORE REDACTION - {file_name}: Text length={len(text)}, Sample: {text[:200]}...")
                
#                 redacted_text, entity_map = redaction_service.redact_text(text, language_code)
                                
#                 # Log redacted text after redaction
#                 logger.info(f"AFTER REDACTION - {file_name}: Redacted length={len(redacted_text)}, Sample: {redacted_text[:200]}...")
#                 logger.info(f"ENTITY MAP - {file_name}: {len(entity_map)} entities found: {list(entity_map.keys())[:5]}...")
                
#                 # SECURITY VALIDATION: Ensure redaction actually occurred
#                 if redacted_text == text and len(entity_map) == 0:
#                     logger.warning(f"SECURITY WARNING: No redaction occurred for {file_name} - text unchanged and no entities found")
#                     # This might be acceptable if document truly has no PII
#                 elif len(entity_map) > 0:
#                     logger.info(f"SECURITY VALIDATED: Redaction successful for {file_name}: {len(entity_map)} entities found")
                
#                 logger.info(f"DocumentRedactionService successful for {file_name}: {len(entity_map)} entities found")
                
#             except Exception as e:
#                 logger.error(f"SECURITY CRITICAL: Redaction failed for {file_name}: {str(e)}")
#                 # SECURITY: Do not proceed without redaction - this prevents data leaks
#                 raise Exception(f"SECURITY ERROR: Redaction failed for {file_name}. Cannot proceed without PII protection. Error: {str(e)}")
            
#             return {
#                 "file_name": file_name,
#                 "redacted_text": redacted_text,
#                 "entity_map": entity_map
#             }
            
#         # Process documents CONCURRENTLY for redaction (async processing)
#         logger.info(f"Starting concurrent redaction for {len(extracted_texts)} documents")
        
#         # Create concurrent tasks for redaction
#         redaction_tasks = [
#             redact_single_document(doc) for doc in extracted_texts
#         ]
        
#         # Execute all redaction tasks concurrently
#         redaction_results = await asyncio.gather(*redaction_tasks, return_exceptions=True)
        
#         # Organize results with cleaner document-centric structure
#         processing_results = {}
#         all_chunks = {}
#         entity_map_all = {}
        
#         for i, result in enumerate(redaction_results, 1):
#             # Handle exceptions from concurrent processing
#             if isinstance(result, Exception):
#                 file_name = extracted_texts[i-1].get("file_name", f"document_{i}")
#                 logger.error(f"Redaction failed for {file_name}: {str(result)}")
#                 # Create error result for failed document
#                 result = {
#                     "file_name": file_name,
#                     "redacted_text": extracted_texts[i-1].get("extracted_text", ""),
#                     "entity_map": {},
#                     "error": str(result)
#                 }
            
#             file_name = result["file_name"]
            
#             # Store per-document results for better organization and debugging
#             processing_results[file_name] = {
#                 "redacted_text": result["redacted_text"],
#                 "entity_map": result["entity_map"],
#                 "error": result.get("error")
#             }
            
#             # Maintain backward compatibility with existing pipeline structure
#             all_chunks[file_name] = result["redacted_text"]
            
#             # Merge entity maps from all documents for global unredaction
#             for key, value in result["entity_map"].items():
#                 if key in entity_map_all:
#                     if isinstance(entity_map_all[key], list):
#                         entity_map_all[key].append(value)
#                     else:
#                         entity_map_all[key] = [entity_map_all[key], value]
#                 else:
#                     entity_map_all[key] = value
        
#         # Store both structures for flexibility
#         state["processing_results"] = processing_results  # New: cleaner per-document organization
#         state["azure_redacted_text"] = all_chunks  # Existing: pipeline compatibility
#         state["azure_redaction_mappings"] = entity_map_all  # Existing: global entity mapping
        
#         logger.info(f"Completed concurrent redaction for {len(redaction_results)} documents")
#         print(f"processing_time for redact NODE {file_name}:=",time.time()-start_time)
#         return state
        
#     except Exception as e:
#         logger.error(f"Error in redact_text_node: {str(e)}")
#         state["error"] = f"Redaction failed: {str(e)}"
#         return state
      

async def redact_text_node(state: DocumentProcessingState) -> DocumentProcessingState:
    start_time=time.time()
    current_time = datetime.datetime.now().strftime("%H:%M:%S")
    print("redaction node starttime",current_time) 
    logger.info("Redacting sensitive information from documents...")
    
    try:
        extracted_texts = state["extracted_text"]
        print("extracted_texts_type",type(extracted_texts))
        if not extracted_texts:
                raise ValueError("No extracted text available for redaction")
            
        use_azure_redaction = state.get("use_azure_redaction", True)
        language_code = state.get("language_code", "en")
        # Process each document's redaction concurrently
        async def redact_single_document(doc_data):
            #try:
            # print("doc_data_type",type(doc_data),doc_data)
            for doc in doc_data:
                # print(("doccc",doc))
                file_name = doc.get("file_name", "unknown")
                extracted_json_str = doc.get("extracted_text", "")
            
            if not extracted_json_str.strip():
                logger.warning(f"No text to redact for {file_name}")
                return {
                    "file_name": file_name,
                    "redacted_text": "",
                    "entity_map": {},
                    "redaction_skipped": True
                }
            
            # Go back to using DocumentRedactionService (but create fresh instance per document)
            logger.info(f"Applying redaction to {file_name}")
            
            # Try multiple approaches to handle token expiration issues
            logger.info(f"Attempting redaction for {file_name}")
            
            # Use DocumentRedactionService with security validation
            try:
                if not use_azure_redaction:
                        logger.info(f"Skipping redaction for {file_name} (disabled)")
                        return {
                            "file_name": file_name,
                            "redacted_text": extracted_json_str,
                            "entity_map": {},
                            "redaction_skipped": True
                        }
                    
                logger.info(f"Applying redaction to {file_name} with language: {language_code}")
                
                # from RedactionService.redaction_service import DocumentRedactionService
                # print("started service redactionservic d------")
                # redaction_service = DocumentRedactionService()
                # # Log original text before redaction
                # logger.info(f"BEFORE REDACTION - {file_name}: Text length={len(text)}, Sample: {text[:200]}...")
                
                # redacted_text, entity_map = redaction_service.redact_text(text, language_code)
                from language_service import AzureLanguageService
                from azure_ta_utils import azure_ta_json_chunker,Azure2AWSMapper
                from utils.redaction import RAGCustomRedactor
               
                redactor = RAGCustomRedactor(
                redaction_config={
                    "mask_character": "X",
                    "confidence_threshold": 0.5,  # todo: make param
                    }
                )
               
                redaction_engine = AzureLanguageService(
                    #client=ta_client,
                chunker=azure_ta_json_chunker,
                entity_mapper=Azure2AWSMapper,
                logger=logger,
                )
                

                
                try:
                    # redacted_text, entity_map = redaction_engine.redact_text(
                    #     text=extracted_json_str,
                    #     custom_redactor=redactor,
                    #     language=language_code
                    # )
                    task=[]
                    redacted_text, entity_map = await (redaction_engine.redact_text_async(
                        text=extracted_json_str,
                        custom_redactor=redactor,
                        language=language_code
                    ))
                    # print("entity_map--------",entity_map)   
                except Exception as e:
                    logger.error(f"SECURITY CRITICAL: Redaction failed for {file_name}: {str(e)}")
                    traceback.print_exc()
                    # raise Exception(f"SECURITY ERROR: Redaction failed for {file_name}. Cannot proceed without PII protection. Error: {str(e)}")   
                # Log redacted text after redaction
                logger.info(f"AFTER REDACTION - {file_name}: Redacted length={len(redacted_text)}, Sample: {redacted_text[:200]}...")
                logger.info(f"ENTITY MAP - {file_name}: {len(entity_map)} entities found: {list(entity_map.keys())[:5]}...")
                
                # SECURITY VALIDATION: Ensure redaction actually occurred
                if redacted_text == extracted_json_str and len(entity_map) == 0:
                    logger.warning(f"SECURITY WARNING: No redaction occurred for {file_name} - text unchanged and no entities found")
                    # This might be acceptable if document truly has no PII
                elif len(entity_map) > 0:
                    logger.info(f"SECURITY VALIDATED: Redaction successful for {file_name}: {len(entity_map)} entities found")
                
                logger.info(f"DocumentRedactionService successful for {file_name}: {len(entity_map)} entities found")
            
                
            except Exception as e:
                logger.error(f"SECURITY CRITICAL: Redaction failed for {file_name}: {str(e)}")
                # SECURITY: Do not proceed without redaction - this prevents data leaks
                raise Exception(f"SECURITY ERROR: Redaction failed for {file_name}. Cannot proceed without PII protection. Error: {str(e)}")
            
            return {
                "file_name": file_name,
                "redacted_text": redacted_text,
                "entity_map": entity_map
            }
            
        # Process documents CONCURRENTLY for redaction (async processing)
        logger.info(f"Starting concurrent redaction for {len(extracted_texts)} documents")
        
        # Create concurrent tasks for redaction
        redaction_results = [await redact_single_document(extracted_texts)]

        # print("redaction_results",redaction_results)
        # Execute all redaction tasks concurrently
        # redaction_results = await asyncio.gather(*redaction_tasks, return_exceptions=True)
        
        # Organize results with cleaner document-centric structure
        processing_results = {}
        all_chunks = {}
        entity_map_all = {}
        
        for i, result in enumerate(redaction_results, 1):
            # Handle exceptions from concurrent processing
            if isinstance(result, Exception):
                file_name = extracted_texts[i-1].get("file_name", f"document_{i}")
                logger.error(f"Redaction failed for {file_name}: {str(result)}")
                # Create error result for failed document
                result = {
                    "file_name": file_name,
                    "redacted_text": extracted_texts[i-1].get("extracted_text", ""),
                    "entity_map": {},
                    "error": str(result)
                }
            
            file_name = result["file_name"]
            
            # Store per-document results for better organization and debugging
            processing_results[file_name] = {
                "redacted_text": result["redacted_text"],
                "entity_map": result["entity_map"],
                "error": result.get("error")
            }
            
            # Maintain backward compatibility with existing pipeline structure
            all_chunks[file_name] = result["redacted_text"]
            
            # Merge entity maps from all documents for global unredaction
            for key, value in result["entity_map"].items():
                if key in entity_map_all:
                    if isinstance(entity_map_all[key], list):
                        entity_map_all[key].append(value)
                    else:
                        entity_map_all[key] = [entity_map_all[key], value]
                else:
                    entity_map_all[key] = value
        
        # Store both structures for flexibility
        state["processing_results"] = processing_results  # New: cleaner per-document organization
        state["azure_redacted_text"] = all_chunks  # Existing: pipeline compatibility
        state["azure_redaction_mappings"] = entity_map_all  # Existing: global entity mapping
        
        logger.info(f"Completed concurrent redaction for {len(redaction_results)} documents")
        print(f"processing_time for redact NODE {file_name}:=",time.time()-start_time)
        return state
        
    except Exception as e:
        logger.error(f"Error in redact_text_node: {str(e)}")
        state["error"] = f"Redaction failed: {str(e)}"
        traceback.print_exc
        return state


@retry(stop=stop_after_attempt(3),wait=wait_exponential(multiplier=2,min=2,max=10))
async def openai_processing_node(state: DocumentProcessingState) -> DocumentProcessingState:
    current_time = datetime.datetime.now().strftime("%H:%M:%S")
    print("openai node starttime",current_time) 
    logger.info("Processing text with OpenAI...")
    
    try:
        # Combine all redacted texts from concurrent processing
        processing_results = state.get("processing_results", {})
        azure_redacted_text = state["azure_redacted_text"]
        extracted_text = state["extracted_text"]
        language_code = state.get("language_code", "fr")
        gridlist=state.get("gridlist",[])
        
        if not azure_redacted_text:
            raise ValueError("No redacted text available for OpenAI processing")
        print("azure_redacted_text",azure_redacted_text.keys())
        
        # Create document-name mapping for better context
        # doc_name_mapping = {i+1: doc["file_name"] for i, doc in enumerate(extracted_text)}
        # print("doc_name_mapping",doc_name_mapping)
        
        # Combine texts with proper document identification
        # doc_name=""
        # combined_text=""
        # for doc_id,text in azure_redacted_text.items():
        #     doc_name=doc_name_mapping.get(doc_id, f"Document_{doc_id}")
        #     combined_text += f"Document {doc_id} ({doc_name}):\n{text}\n"
        #                 # Add tables if present

        #     # tables=[]
        #     # if doc_name in processing_results:
        #     #     tables = processing_results[doc_name].get("redacted_tables", [])
        #     # if tables:
        #     #     for table in tables:
        #     #         combined_text += f"\nTable on page {table.get('page', '')}:\n"
        #     #         for row in table.get("table", []):
        #     #             combined_text += " | ".join(str(cell) for cell in row) + "\n"
        #     combined_text += "\n--- Document Separator ---\n\n"
            
            
        doc_name = [doc["file_name"] for doc in extracted_text]
        documenID= [doc["document_id"] for doc in extracted_text]
        print("doc_name_mapping",documenID)
        # Combine texts with proper document identification
        combined_text = "\n\n--- Document Separator ---\n\n".join([
                f"Document: {doc_name} DocumentID:{documenID} [Language: {language_code}]:\n{text}"
                for doc_name, text in azure_redacted_text.items()
            ])
        
        start_time=time.time()
        print("starttime",start_time)
        # print("combined_text",combined_text[:500])
        print("combined_textln",len(combined_text))
        print("endtime",time.time())

        if state.get("custom_prompt"):
            prompt = state["custom_prompt"].replace("{documents}", combined_text)
        else:
            field_instructions = []
            fields_needed = state.get("fields_needed",[])
            field_details = state.get("field_details", {})
            
            for field_key in fields_needed:
                field_info = field_details.get(field_key, {})
                fields_list = ", ".join(state.get("fields_needed"))
                instruction = f"""
                    Field: "{field_key}"
                    - Name: {field_info.get('name', field_key)}
                    - Type: {field_info.get('type', 'text')}
                    - Description: {field_info.get('help_text', 'Extract this field from the document')}"""


                if field_info.get('additional_prompt'):
                    instruction += f"\n- Search Instructions: {field_info['additional_prompt']}"

                if field_info.get('additional_context'):
                    instruction += f"\n- Context: {field_info['additional_context']}"

                context_list = field_info.get('context_list', [])
                if context_list:
                    instruction += "\n- Additional Context:"
                    for ctx in sorted(context_list, key=lambda x: x.get('order', 0)):
                        instruction += f"\n  - {ctx.get('context', '')}"

                field_instructions.append(instruction)
                
            
            """
            Format the gridList into a structured string for the OpenAI prompt.
            """
            gridlist=state.get("gridlist",[])
            
            formatted_grids = []
            for grid in gridlist:
                grid_key = grid.get("gridKey", "N/A")
                grid_name = grid.get("gridName", "N/A")
                field_list = grid.get("fieldList", [])
                grid_context_list = grid.get("gridContextList", [])
                # Format fieldList
                formatted_fields = "\n".join([
                    f"  - Field Key: {field.get('fieldKey', 'N/A')}\n"
                    f"    Field Name: {field.get('fieldName', 'N/A')}\n"
                    f"    Field Type: {field.get('fieldType', 'N/A')}\n"
                    f"    Help Text: {field.get('fieldHelpText', 'N/A')}\n"
                    f"    Additional Prompt: {field.get('additionalPrompt', '')}\n"
                    f"    Additional Context: {field.get('additionalContext', '')}"
                    for field in field_list
                ])
                # Format gridContextList
                formatted_contexts = "\n".join([
                    f"    Order: {context.get('order', 'N/A')}"
                    f"  - Context Key: {context.get('contextKey', 'N/A')}\n"
                    f"    Context Name: {context.get('contextName', 'N/A')}\n"
                    for context in grid_context_list
                ])
                # Combine grid details
                formatted_grid = (
                    f"Grid Key: {grid_key}\n"
                    f"Grid Name: {grid_name}\n"
                    f"Fields:\n{formatted_fields}\n"
                    f"Contexts:\n{formatted_contexts}"
                )
                # print("formatted_grid", formatted_grid)
                formatted_grids.append(formatted_grid)
            # print("formatted_grids", formatted_grids)
                
            prompt_template = f"""
                    Document language: {language_code}\n\n"
                    You are an expert document analyzer. Please analyze the following {len(azure_redacted_text)} documents and extract ONLY the following fields {fields_list} from the provided documents with high accuracy.
                    
                    
                    
                    GRID EXTRACTION INSTRUCTIONS:
                    For each grid, determine the value of the fields as 'YES' or 'NO' using the following rules:
                    1. Set the value to "YES" only if the complete label, text, or value for the field is fully present in the document.
                        - If only a partial match or incomplete value is found, set the value to "NO".
                        - Do NOT infer or guess; only return "YES" if the entire field value is found exactly as required.
                    4. Use the `fieldHelpText`, `additionalPrompt`, and `additionalContext` to help locate the fields, but only set 'YES' if the field is explicitly found.
                    5. If you are unsure or the field is ambiguous, set the value to 'NO'.
                    6. For every extracted field and grid value:
                        - If a value is found, include the correct "pageNumber" where it appears in the document.
                        - If a value is not found, leave "pageNumber" empty.
                        - Do not guess page numbers.
                        - **Always include the correct "documentId" for each value.**

                    
                    GRID EXTRACTION REQUIRMENTS:
                    {chr(10).join(formatted_grids)}\n\n

                    FIELD EXTRACTION INSTRUCTIONS:
                    1. La Société: Extract the company name as it appears in the document.
                    2. La Société --- Client Name: Extract the client name associated with 'La Société'.
                    3. Siège Social - 5 digits: Extract the 5-digit postal code for the company's headquarters.
                    4. Ville -- Siège Social - after the 5 digits: Extract the city name that appears after the 5-digit postal code for the headquarters.
                    5. Effectif CONTRAT--Number of employees: Extract the number of employees mentioned in the contract.
                    6. Nombre de sociétés--number of societies/companies: Extract the number of companies; if not directly mentioned, infer from the list of companies.
                    7. Nombre d'établissements---number of establishments; if the number is not mentioned, count the listed establishments.
                    8. Nombre de conventions collectives suivies par le modèle--collective agreements followed by ADP: Extract the number of collective agreements followed by ADP.
                    9. Nombre de conventions collectives non suivies par le modèle---collective agreements not followed by ADP: Extract the number of collective agreements not followed by ADP.
                    10. Modèle de service PAIE---1.3 Périmètre de Services -> Domaine -PAIE ->Service - Administration du personnel, paie et déclaratif -> Prestation retenue if Managed Services - MS; Coproduction avancée - CPA; Coproduction - PROC.
                    11. Modèle de service RH---Essentiel/ Premium: Extract the “modele de service rh” from the contract; if not present, default to “premium”.
                    12. Date signature du contrat---Contrat signature date: Extract the contract signature date.
                    13. N° de Contrat---Contract number: Extract the contract number, specifically the info after "Contrat N°".

                    FIELD EXTRACTION REQUIREMENTS:
                    {chr(10).join(field_instructions)}\n\n
                    
                    IMPORTANT RULES:
                    1. For any field not found, return "NA" (do not use 'Not specified', '', 'null', or any other value)
                    2. Extract exact values as they appear in the document
                    3. Pay attention to the field type and format requirements
                    4. Use the search instructions and context to locate the correct information
                    5. If multiple values are found for a field, return the most relevant one
                    6. Be precise with numeric values (currency, numbers) - no extra text
                    7. For every extracted field and grid value, you MUST include the correct "documentId" (as provided above) in your response. 
                        Use the documentId shown in each document section below.
                    
                                                

                    RESPONSE FORMAT:
                        Return your response as a single JSON object, where each key is the document name and the value is a dictionary of the extracted fields for that document. For example:
                        RESPONSE FORMAT:
                        Return your response as a single JSON object, where each key is the document name and the value is a dictionary of the extracted fields for that document. For example:
                        {{
                          "fieldValuesList": [
                            {{
                              "fieldKey": "field_name",
                              "fieldValues": [
                                {{
                                  "documentId": "document_id",
                                  "retrievedValue": "value",
                                  "pageNumber": "page_number",
                                  "sectionName": "section_name"
                                }}
                              ]
                            }}
                            // ...repeat for all requested fields
                          ],
                          "gridValuesList": [
                            {{
                              "gridKey": "grid_name",
                              "documentId": "document_id",
                              "rowList": [
                                {{
                                  "order": "row_order",
                                    "documentId": "",
                                    "pageNumber": "page_number",
                                    "sectionName": "section_name",
                                    "fieldValuesList": [
                                    {{
                                      "fieldKey": "grid_field_name",
                                      "retrievedValue": "value",
                                      "documentId": "",
                                      "pageNumber": "page_number",
                                      "sectionName": "section_name"
                                    }}
                                    // ...repeat for all grid fields in this row
                                  ]
                                }}
                                // ...repeat for all rows in this grid
                              ]
                            }}
                            // ...repeat for all grids
                          ]
                        }}

                        Please provide a structured analysis in JSON format with the requested fields.
                        Ensure the response is valid JSON that can be parsed.
                        """
        client=AzureOpenaiClient()
        print("Processing text with OpenAI...", client.get_azure_openai_client())

        if client.get_azure_openai_client():
            print('True')
            logger.info("Using Azure OpenAI client")
            prompt_chunks= build_prompt_chunks(combined_text=combined_text, 
                                                prompt_template=prompt_template,
                                                doc_name=doc_name, 
                                                model="gpt-4o-2024-05-13",
                                                max_tokens=128000,
                                                overlap=500,
                                                )
            print("prompt_chunks",len(prompt_chunks))
            responses=[]
            start_time=time.time()

            for prompt in prompt_chunks:
                try:
                    start_time=time.time()
                    print("openAI start_time",start_time)
                    response = client.get_azure_openai_client().chat.completions.create(
                        model=os.getenv("AZURE_OPENAI_MODEL", "gpt-4"),
                        messages=[{"role": "user", "content": prompt}],
                        temperature=0.1,
                   )
                    end_time=time.time()-start_time
                    print("openai node runtime",end_time)
                    response_text = response.choices[0].message.content
                    cleaned_response = re.sub(r"```(?:json)?\s*", "", response_text, flags=re.IGNORECASE)
                    # print("response_text",cleaned_response)
                    
                    if not response_text.strip():
                        logger.warning("OpenAI returned an empty response.")
                        response_dict = {}
                    else:
                        try:
                            response_dict = json.loads(cleaned_response)
                            print("response1", type(response_dict))
                            # print("response1", response_dict)
                        except Exception as e:
                            logger.warning(f"Failed to parse OpenAI response as JSON: {e}")
                            response_dict = {"raw_response": cleaned_response}
                except Exception as e:
                    logger.warning(f"OpenAI API call failed: {e}")
                    if response_text is not None:
                        response_dict = {"error": str(e), "raw_response": response_text}
                    else:
                        response_dict = {"error": str(e)}
                    print("response2", type(response_dict))
                responses.append(response_dict)
                # print("res----------",responses)
                
            final_response = merge_chunked_final_responses(responses)
            # print("finalres----------",responses)
            

            state["openai_response"] = final_response
            # print('OPEINAI RESPONSE',state["openai_response"])
            logger.info(f"Received OpenAI response for {len(azure_redacted_text)} documents")
        else:
            raise ValueError("No Azure OpenAI client available; ensure AZURE_OPENAI_ENDPOINT and credentials are configured")
        print(f"processing_time for openai NODE {doc_name}:=",time.time()-start_time)
        return state
        
    except Exception as e:
        logger.error(f"Error in openai_processing_node: {str(e)}")
        state["error"] = f"OpenAI processing failed: {str(e)}"
        return state
    

async def unredact_response_node(state: DocumentProcessingState) -> DocumentProcessingState:
        
        """
        Unredact PII in JSON output data.
        
        Args:
            json_data: JSON data (string, dict, or list) containing redacted PII
            entity_map: Optional entity map (uses stored map if not provided)
            
        Returns:
            JSON data with PII restored
            
        Example:
            >>> service = DocumentRedactionService()
            >>> data = {"name": "REDACTED_NAME_1a2b3", "email": "j***@c******.com"}
            >>> original = service.unredact_json_output(data)
            >>> print(original)
            {"name": "John Smith", "email": "john@company.com"}
        """
        start_time=time.time()
        json_data=state["openai_response"]
        entity_map = state["azure_redaction_mappings"]   
        processing_results = state.get("processing_results", {})
        
        
        # print("entity_map",entity_map)
        try:
            # Convert to string if needed
            if isinstance(json_data, (dict, list)):
                json_string = json.dumps(json_data, ensure_ascii=False, indent=2)
                # print("json_string",json_string)
            else:
                json_string = str(json_data) if json_data else ""
                # print("json_string",json_string)
            
            # Check if we have any entity mappings at all
            if not entity_map and processing_results:
                logger.info("No global entity map, combining per-document maps")
                combined_entity_map = {}
                for doc_name, result in processing_results.items():
                    doc_entity_map = result.get("entity_map", {})
                    combined_entity_map.update(doc_entity_map)
                entity_map = combined_entity_map
            
            # Use the standard unredact_text function (this was working before!)
            if entity_map and json_string:
                logger.info(f"BEFORE UNREDACTION: Entity map has {len(entity_map)} entities")
                logger.info(f"BEFORE UNREDACTION: JSON string length={len(json_string)}, Sample: {json_string[:300]}...")
                logger.info(f"ENTITY MAP SAMPLE: {dict(list(entity_map.items())[:3])}")
                
                try:
                    unredacted_string = unredact_text(json_string, entity_map)
                    
                    logger.info(f"AFTER UNREDACTION: Unredacted length={len(unredacted_string)}, Sample: {unredacted_string[:300]}...")
                    logger.info(f"Unredaction successful with {len(entity_map)} entities")
                    
                except Exception as unredact_error:
                    logger.error(f"UNREDACTION FAILED: {unredact_error}")
                    logger.warning(f"Standard unredaction failed: {unredact_error}, using original response")
                    unredacted_string = json_string
            else:
                logger.warning("No entity map or JSON data available for unredaction")
                logger.info(f"Entity map exists: {bool(entity_map)}, JSON string exists: {bool(json_string)}")
                if entity_map:
                    logger.info(f"Entity map keys: {list(entity_map.keys())[:5]}")
                unredacted_string = json_string
            
            # Clean up and parse back to JSON
            import re
            import ast
            
            if unredacted_string:
                # Remove markdown formatting if present
                logger.info(f"BEFORE CLEANING: Unredacted string sample: {unredacted_string[:200]}...")
                cleaned = re.sub(r"```(?:json)?\s*", "", unredacted_string, flags=re.IGNORECASE)
                cleaned = cleaned.strip()
                # print("cleaned",cleaned)
                logger.info(f"AFTER CLEANING: Cleaned string sample: {cleaned[:200]}...")
                
                # Parse back to JSON with multiple fallback strategies
                try:
                    parsed_output = json.loads(cleaned)
                    logger.info(f"JSON PARSING SUCCESS: Parsed as JSON successfully")
                    state["unredacted_response"] = parsed_output
                except json.JSONDecodeError as json_error:
                    logger.warning(f"JSON PARSING FAILED: {json_error}")
                    try:
                        parsed_output = ast.literal_eval(cleaned)
                        # print("parsed_output",parsed_output)
                        if isinstance(parsed_output, (dict, list)):
                            logger.info(f"AST PARSING SUCCESS: Parsed with ast.literal_eval")
                            state["unredacted_response"] = parsed_output
                        else:
                            logger.info(f"AST PARSING: Non-dict/list result, using as string")
                            state["unredacted_response"] = cleaned
                    except (ValueError, SyntaxError) as ast_error:
                        logger.warning(f"AST PARSING FAILED: {ast_error}")
                        logger.warning("Could not parse unredacted response as JSON, using as string")
                        state["unredacted_response"] = cleaned
            else:
                logger.warning("FINAL RESULT: No unredacted string available")
                state["unredacted_response"] = None
                
            print("processing_time for unredact NODE:=",time.time()-start_time)
            return state
        except Exception as e:
            logger.error(f"Error during unredaction: {str(e)}")
            # Fallback to original response
            state["unredacted_response"] = state.get("openai_response")
            return state



async def format_final_result_node(state: DocumentProcessingState) -> DocumentProcessingState:
    current_time = datetime.datetime.now().strftime("%H:%M:%S")
    print("format node starttime",current_time) 
    start_time=time.time()
    logger.info("Formatting final result...")
    try:
        # Use processing_results for better metadata if available
        extracted_texts = state.get("extracted_text", [])
        documents = state.get("documents", [])
        fields_needed = state.get("fields_needed", [])
        processing_results = state.get("processing_results", {})
        openai_response = state.get("openai_response")
        final_response = state.get("unredacted_response")
        
        processed_documents = [doc.get("file_name") for doc in extracted_texts if doc.get("file_name")]
        metadata = {
            "documents_processed": len(documents),
            "total_characters_extracted": sum(len(doc.get("extracted_text", "")) for doc in extracted_texts),
            "total_entities_redacted": sum(
                len(result.get("entity_map", {})) for result in processing_results.values()
            ) if processing_results else 0,
            "per_document_status": {
                doc_name: {
                    "entities_redacted": len(result.get("entity_map", {})),
                    "has_error": bool(result.get("error"))
                } for doc_name, result in processing_results.items()
            } if processing_results else {}
        }
        structured_data = None
        raw_response = None
        if final_response is None:
            structured_data = None
            raw_response = None
        elif isinstance(final_response, str):
            try:
                structured_data = json.loads(final_response)
            except Exception:
                structured_data = None
                raw_response = final_response
        else:
            structured_data = final_response

        final_result = {
            "status": "success",
            "processed_documents": processed_documents,
            "fields_requested": fields_needed,
            "original_response": openai_response,
            "final_response": final_response,
            "structured_data": structured_data,
            "raw_response": raw_response,
            "processing_metadata": metadata
        }
        # Handle both dict and string responses
        state["final_result"] = final_result
        logger.info("Final result formatted successfully")
        print("processing_time for format_final_result NODE:=",time.time()-start_time)
        return state

    except Exception as e:
        logger.error(f"Error in format_final_result_node: {str(e)}")
        state["error"] = f"Result formatting failed: {str(e)}"
        return state

def create_document_processing_graph():
    workflow = StateGraph(DocumentProcessingState)
    workflow.add_node("extract_text", extract_text_node)
    workflow.add_node("redact_text", redact_text_node)
    workflow.add_node("openai_processing", openai_processing_node)
    workflow.add_node("unredact_response", unredact_response_node)
    workflow.add_node("format_result", format_final_result_node)
    workflow.set_entry_point("extract_text")
    workflow.add_edge("extract_text", "redact_text")
    workflow.add_edge("redact_text", "openai_processing")
    workflow.add_edge("openai_processing", "unredact_response")
    workflow.add_edge("unredact_response", "format_result")
    workflow.add_edge("format_result", END)
    return workflow.compile()

document_graph = create_document_processing_graph()



async def _run_langgraph_for_single_document(document: Dict[str, Any], 
                                            fields_needed: List[str],
                                            field_details: Dict[str, Dict[str, Any]] = None,
                                            gridlist: Optional[List[Dict[str, Any]]] = None,
                                            document_info:Optional[List[Dict[str,Any]]]=[],
                                            custom_prompt: Optional[str] = None,
                                            use_azure_redaction: bool = True,
                                            language_code: str = 'en'                                           
                                           ) -> ProcessingResult:
    """
    Run LangGraph workflow for a single document.
    
    Args:
        document: Document info dict with name, file_path, file_type
        fields_needed: List of fields to extract
        custom_prompt: Optional custom prompt
        use_azure_redaction: Whether to use Azure redaction
        
    Returns:
        Processing result for the single document
    """
    start_time = time.time()
    
    # Create initial state for single document
    initial_state: DocumentProcessingState = {
        "documents": [document],
        "extracted_text": {},
        "redacted_text": {},
        "azure_redacted_text": {},
        "azure_redaction_mappings": {},
        "processing_results": {},  # New: cleaner per-document organization
        "openai_response": None,
        "unredacted_response": None,
        "final_result": None,
        "error": None,
        "fields_needed": fields_needed,
        "gridlist":gridlist,
        "custom_prompt": custom_prompt,
        "use_azure_redaction": use_azure_redaction,
        "doc_info": document_info
    }

    # Run the LangGraph workflow
    try:
        result = await document_graph.ainvoke(initial_state)
        processing_time = time.time() - start_time
        
        # print("results1",result.get("final_result"))
        # print("results1",result.keys())
        # Check for errors
        if result.get("error"):
            return ProcessingResult(
                status=ProcessingStatus.FAILED,
                error=result["error"],
                processing_time=processing_time
            )
        
        # Return successful result
        return ProcessingResult(
            status=ProcessingStatus.SUCCESS,
            # data=result,
            data=result.get("final_result"),
            metadata=result.get("processing_metadata", {}),
            processing_time=processing_time
        )
        
        
    except Exception as e:
        logger.error(f"LangGraph processing failed for {document.get('name', 'unknown')}: {str(e)}")
        return ProcessingResult(
            status=ProcessingStatus.FAILED,
            error=f"LangGraph processing failed: {str(e)}",
            processing_time=processing_time
        )

async def _run_processing_for_files_concurrent(file_paths: List[str],
                                               documents:List[str], 
                                                fields_needed: Optional[List[str]] = None,
                                                field_details: Dict[str, Dict[str, Any]] = None,
                                                gridlist: Optional[List[Dict[str, Any]]] = None,
                                                custom_prompt: Optional[str] = None,
                                                language_code: str = 'en',
                                                use_azure_redaction: bool = True
                                             ) -> ProcessingResult:
    """
    Process multiple files with concurrent LangGraph workflows - each document goes through
    the complete LangGraph pipeline (extract -> redact -> openai -> unredact -> format) concurrently.
    
    Args:
        file_paths: List of file paths to process
        fields_needed: Optional list of specific fields to extract
        custom_prompt: Optional custom prompt for OpenAI processing
        use_azure_redaction: Whether to use Azure redaction service
        
    Returns:
        Dictionary containing processing results for all documents
    """
    start_time = time.time()
    logger.info(f"Starting concurrent LangGraph processing for {len(file_paths)} files")

    try:
        if not file_paths:
                raise ValueError("No file paths provided")

        # Prepare document info
        if documents is None:
            docs = []
            for path in file_paths:
                p_path = Path(path)
                docs.append({
                    "name": p_path.name,
                    "file_path": str(p_path),
                    "file_type": p_path.suffix.lstrip('.') if p_path.suffix else 'pdf',
                    "doc_id":p_path.name,
                    "language_code": language_code,

                })
        else:
            docs=[]
            for doc in documents:
              # print(doc)
              docs.append({
              'name':doc.get("name"),
              'file_path':doc.get("file_path"),
              'file_type':doc.get("file_type"),
              'doc_id':doc.get("document_id"),
              "language_code": language_code,

              })

        # fields = fields_needed or ["Raison Sociale","Date de mise à jour","Code Postal","Ville","Effectif CONTRAT","Nombre de sociétés","Nombre d'établissements","Nombre de conventions collectives suivies par le modèle","Nombre de conventions collectives non suivies par le modèle","Ingénieur commercial","Offre cible","Contexte","Si migration, préciser 'TOTAL' ou 'PARTIEL'","PAC Source","Modèle de service PAIE","Modèle de service RH","Date signature du contrat","N° de Contrat","Monsieur/Madame (à préciser)","Nom Prénom du signataire","Téléphone ","Email ","Contrat & annexes remises au client ","Matrice UNICO ","Bon de commande formation","(Composantes du contrat)","Paie","IJ service","Epargne salariale","Gestion des engagements","Tickets restaurant","Logo","ACE COMPLET (Assistant Contrôle Expert)","Ligne sociale","IDD (indemnité de départ)","Interface PAIE sortante compta, intéressement, PEE, ...","Dérogation Multipériode Emploi pour DPME","Rétroactivité","Bulletins affranchis (si refus dématérialisation)","GTA EXTERNE : interface GTA en entrée","Processus Coll admin seul DPME ONE ","Processus Coll admin seul DPME WEB ","Processus coll admin + absence + Arbre contexte T1","Reprise signalétique avec historiques(données dossier salariés  sur thèmes validés ADP(spécifique DGE*)","Onboarding (prérequis Processus coll admin et absence si DPMEW)","Création requête(s) spécifique(s) BO","Processus contrat sans E Signature","Processus contrat avec E Signature","Interface GAP entrante (embauche, mise à jour dossier …)","Interface GAP sortante : GTA, RH","ADPC (ADP Connection)","SFTP (Service de transfert de fichiers sécurisé par SSH)","SSO (Service d'authentification de session)","GT ADP sans gestion des activités (T3)","GT ADP avec gestion des activités (option 4 du descriptif GTA)","Processus coll admin + absence + Arbre contexte T3","Badgeuses","Coffre fort employeur","Coffre fort employeur : reprise de l'historique BVRH","Coffre fort salarié","Espace Gestion de Documents (GED)","Base de Données Economiques et Sociales seul (sans Pilotage RH)","E-signature","Pilotage RH sans BDESE","Pilotage RH avec BDESE","Entretiens","Formation","Revue des talents","Pilotage Masse Salariale","Revue des Rémunérations","Bilan Social Individualisé","Baromètre RH","ADP Compensation Benchmark"]
        fields = fields_needed or ["La Société","Nombre de salariés traités mensuellement en paie","NOMBRE D'ENTITE(S) JURIDIQUE(S)","Nombre d'Etablissement(s)","Contrat signature date","Contrat N°",]
        
        grid_list=gridlist or[
                        {
                            "gridKey": "PAIE",
                            "gridName": "PAIE",
                            "fieldList": [
                                {"fieldKey": "Paie", "fieldName": "Paie", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "IJ service", "fieldName": "IJ service", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Epargne salariale", "fieldName": "Epargne salariale", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Gestion des engagements", "fieldName": "Gestion des engagements", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Tickets restaurant", "fieldName": "Tickets restaurant", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Logo", "fieldName": "Logo", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "ACE COMPLET (Assistant Contrôle Expert)", "fieldName": "ACE COMPLET (Assistant Contrôle Expert)", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Ligne sociale", "fieldName": "Ligne sociale", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "IDD (indemnité de départ)", "fieldName": "IDD (indemnité de départ)", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Interface PAIE sortante compta, intéressement, PEE, ...", "fieldName": "Interface PAIE sortante compta, intéressement, PEE, ...", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Dérogation Multipériode Emploi pour DPME", "fieldName": "Dérogation Multipériode Emploi pour DPME", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Rétroactivité", "fieldName": "Rétroactivité", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "Bulletins affranchis (si refus dématérialisation)", "fieldName": "Bulletins affranchis (si refus dématérialisation)", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""},
                                {"fieldKey": "GTA EXTERNE : interface GTA en entrée", "fieldName": "GTA EXTERNE : interface GTA en entrée", "fieldType": "string", "fieldHelpText": "", "additionalPrompt": "", "additionalContext": ""}
                            ],
                            "gridContextList": []
                        }

                    ]
        # print("griddd@@@",grid_list)
        # print("field@@@",fields)
        # Run LangGraph workflow for each document concurrently
        logger.info(f"Creating {len(docs)} concurrent LangGraph processing tasks")
        processing_tasks = [
                    _run_langgraph_for_single_document(
                        doc,
                        fields,
                        field_details=field_details,
                        gridlist=grid_list,
                        document_info=[],
                        custom_prompt=custom_prompt,
                        use_azure_redaction=use_azure_redaction,
                        language_code=language_code
                    ) for doc in docs
                ]

        logger.info("Executing concurrent LangGraph workflows...")

        results = await asyncio.gather(*processing_tasks)
        
        print("length result",type(results),len(results))

        # Format combined final result
        processing_results = {}
        processed_documents = []
        total_characters = 0
        combined_responses = {}
        errors = []

        for i, result in enumerate(results):
            doc_name = docs[i]["name"]
            processed_documents.append(doc_name)

            if isinstance(result, Exception):
                    error_msg = f"{doc_name}: {str(result)}"
                    errors.append(error_msg)
                    combined_responses[f"Document_{i}_{doc_name}"] = {"error": str(result)}
                    logger.error(f"Concurrent processing failed for {doc_name}: {str(result)}")
                    continue
                
            if result.status == ProcessingStatus.SUCCESS and result.data:
                final_result = result.data
                # print("final_result",final_result)
                
                metadata = final_result.get("processing_metadata", {})
                total_characters += metadata.get("total_characters_extracted", 0)
                
                response_data = final_result.get("structured_data") or final_result.get("final_response")
                # print("responsedata",response_data)
                combined_responses[f"Document_{i}_{doc_name}"] = response_data
                
                logger.info(f"Successfully processed {doc_name} concurrently")
               
                if final_result.get("processing_metadata"):
                    processing_results[doc_name] = final_result.get("processing_metadata")
            else:
                error_msg = result.error or "No result data"
                errors.append(f"{doc_name}: {error_msg}")
                combined_responses[f"Document_{i}_{doc_name}"] = {"error": error_msg}

        

        
        
        if not any(isinstance(r, Exception) or r.status != ProcessingStatus.SUCCESS for r in results):
            status = ProcessingStatus.SUCCESS
        elif len(errors) == len(results):
            status = ProcessingStatus.FAILED
        else:
            status = ProcessingStatus.PARTIAL_SUCCESS
            
        
        final_result = {
            "status": status.value,
            "processed_documents": processed_documents,
            "fields_requested": fields,
            "final_response": json.dumps(combined_responses, ensure_ascii=False, indent=2),
            "processing_metadata": {
                "documents_processed": len(file_paths),
                "total_characters_extracted": total_characters,
                "processing_method": "concurrent_langgraph",
                "concurrent_tasks": len(processing_tasks),
                "processing_time": time.time() - start_time,
                "errors": errors if errors else None
            }
        }
        

        # formatted_state = await format_final_result_node(combined_state)
        processing_time = time.time() - start_time
        logger.info(f"Completed concurrent LangGraph processing for {len(file_paths)} files")
        return ProcessingResult(
            status=status,  
            # data=final_result,
            data=final_result["final_response"],
            metadata=final_result["processing_metadata"],
            processing_time=processing_time
        )
    except Exception as e:
        processing_time = time.time() - start_time
        logger.error(f"Concurrent processing failed: {str(e)}", exc_info=True)
        return ProcessingResult(
            status=ProcessingStatus.FAILED,
            error=f"Concurrent processing failed: {str(e)}",
            processing_time=processing_time
        )
async def _run_processing_for_files(
                                    file_paths: List[str], 
                                    documents:List[str],
                                    fields_needed: Optional[List[str]] = None,
                                    field_details: Dict[str, Dict[str, Any]] = None,
                                    gridlist: Optional[List[Dict[str, Any]]] = None,
                                    custom_prompt: Optional[str] = None,
                                    language_code: str = 'en',  
                                    use_azure_redaction: bool = True
                                ) -> Dict[str, Any]:
    """
    Process multiple files concurrently through the document processing pipeline using LangGraph.
    
    Args:
        file_paths: List of file paths to process
        fields_needed: Optional list of specific fields to extract
        custom_prompt: Optional custom prompt for OpenAI processing
        use_azure_redaction: Whether to use Azure redaction service
        
    Returns:
        Dictionary containing processing results for all documents
    """
    # Use concurrent LangGraph processing for multiple documents
    print("use_azure_redaction",use_azure_redaction)
    try:
        logger.info("Calling CONCURRENT processing function...")
        result= await _run_processing_for_files_concurrent(
            file_paths,
            documents,
            fields_needed,
            field_details,
            gridlist,
            custom_prompt,
            language_code,
            use_azure_redaction
        )
        
        # print("resultsss",result)
        if result.status == ProcessingStatus.FAILED:
            return {"final_result": None, "error": result.error}
        else:
            return {"final_result": result.data, "error": None}
        
    except Exception as e:
        logger.error(f"Main processing function failed: {str(e)}", exc_info=True)
        return {"final_result": None, "error": str(e)}

if __name__ == "__main__":
    # Multiple sample files for concurrent processing demonstration
    # SAMPLE_FILES = [
    #         r"C:/Users/uprevika/Downloads/C-10549980463.pdf",
    #         r"C:/Olympus_Code/Samples/Sample_PS.pdf"
    # ]
   
    SAMPLE_FILES = [
        r"C:\Users\asikarwa\Downloads\Contract DGE EPS T3 (1).pdf",
        r"C:\Users\asikarwa\Downloads\Contract DGE EPS T1 (1).pdf"
        # r"C:\Users\rkumar5\Desktop\Payslip\Files\Page 1 Nominas 07.2024 v2.pdf"
    ]
    
    # Filter to only existing files
    import os
    SAMPLE_FILES = [f for f in SAMPLE_FILES if os.path.exists(f)]
    
    USE_AZURE_REDACTION = True
    
    try:
        start_time  = time.time()
        
        final_state = asyncio.run(_run_processing_for_files(
            file_paths=SAMPLE_FILES,
            documents=None,
            # fields_needed=None,
            # field_details=None,
            # custom_prompt=None,
            # language_code='en', 
            use_azure_redaction=USE_AZURE_REDACTION
        ))
        # print("final_state1",final_state)
        
        if final_state.get("error"):
            print("\nProcessing completed with error:")
            print(final_state.get("error"))
        else:
            final_result = final_state.get("final_result")
            # print("final_result1",final_result)
            if final_result:
                if isinstance(final_result, dict):
                    response = final_result.get('final_response', 'No response')
                    # print("final_response1", response)
                else:
                    print("final_response", final_result)                    
                        
            else:
                print("Processing completed but no final result available")
                
    except Exception as e:
        print(f"Concurrent processing failed: {e}")
        import traceback
        traceback.print_exc()