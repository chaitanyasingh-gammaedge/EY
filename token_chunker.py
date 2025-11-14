import tiktoken
import json
from typing import List, Dict, Generator

from dotenv import load_dotenv
load_dotenv()

from logging_config import get_logger

logger = get_logger(__name__)

def get_tokenizer(model:str='gpt-4o-2024-05-13'):
    try:
        tokenizer = tiktoken.get_encoding(model)
        print('tokenizer',tokenizer)
        return tokenizer
    except ValueError as v1:
        try:
            tokenizer = tiktoken.encoding_for_model(model)
            print('tokenizer1',tokenizer)

            return tokenizer
        except ValueError as v2:
            raise Exception(str(v1))
    except Exception as e:
        logger.exception("Unexpected exception while loading encoder", stack_info=True)
        raise Exception("It seems there was an issue loading the file. Please try again later. If the problem persists, feel free to reach out for assistance!")
    
def chunk_text_with_overlap(combined_text,max_tokens:int,overlap:int,model:str):
    """
    Splits text into overlapping chunks based on token count.
    Each chunk will have at most max_tokens tokens, with the specified overlap.
    """
    # print("max_tokens",max_tokens)
    # print("overlap",overlap)
    try:
        tokenizer=get_tokenizer(model=model)
        # print('tokenizer',tokenizer)
    except Exception as e:
        raise Exception("It seems there was an issue loading the file. Please try again later. If the problem persists, feel free to reach out for assistance!")
    
    
    tokens=tokenizer.encode(combined_text)
    # print("texttokens",len(tokens))
    if not tokens:
        raise Exception('You have uploaded a blank document. Please check it!')
    
    total_tokens=len(tokens)
    chunks=[]
    start=0
    while start < total_tokens:
        end = min(start+max_tokens, total_tokens)
        chunk_tokens=tokens[start:end]
        chunk_text=tokenizer.decode(chunk_tokens)
        
        chunks.append(chunk_text)
        
         # Update the starting index for the next chunk with overlap
        if end == total_tokens:
            break
        start = end - overlap 
        
    logger.info("Successful Chunking of document into %d chunks!", len(chunks))
    # print("chunklength",len(chunks))
    return chunks
    
def build_prompt_chunks(
    combined_text:str,
    prompt_template:str,
    doc_name:str,
    model:str,
    max_tokens:int=2000,
    response_max_tokens: int = 3000,
    overlap:int=500,
):
    """
    Chunks the document and builds a prompt for each chunk.
    """    
    
    tokenizer = get_tokenizer(model=model)
    # Calculate tokens used by the prompt template (without document)
    prompt_prefix = f"{prompt_template} \n\n DOCUMENT TO ANALYZE (part 1):\n"
    prompt_prefix_tokens = len(tokenizer.encode(prompt_prefix))
    # print("prompt_chunks",prompt_prefix)
    allowed_chunk_tokens = max_tokens - prompt_prefix_tokens-response_max_tokens
    # print("allowed_chunk_tokens",allowed_chunk_tokens)
    if allowed_chunk_tokens <= 0:
        raise Exception("Prompt template is too long for the specified max_tokens.")

    document_chunks=chunk_text_with_overlap(
        combined_text,
        max_tokens=allowed_chunk_tokens,
        overlap=overlap,
        model=model
    )
     # Build prompts for each chunk
    prompt_chunks=[]
    for idx,chunk in enumerate(document_chunks):
        prompt=f"{prompt_template} \n\n DOCUMENT TO ANALYZE (part {idx+1}):\n{doc_name}:\n{chunk}"
        # prompt=prompt_template.format(document_text=chunk)
        prompt_chunks.append(prompt)
    logger.info("Built %d prompt chucks.",len(prompt_chunks))
    # print("prompt_chunks",len(prompt_chunks))
    return prompt_chunks

import json

def merge_chunked_final_responses(chunked_responses):
    """
    Merges multiple chunked responses (each with fieldValuesList and gridValuesList).
    Prefers real values over NA for each field and grid.
    """
    merged_fields = {}
    merged_grids = {}

    for chunk in chunked_responses:
        if isinstance(chunk, str):
            chunk = json.loads(chunk)

        # Merge fieldValuesList
        for field in chunk.get("fieldValuesList", []):
            key = field["fieldKey"]
            if key not in merged_fields:
                merged_fields[key] = {"fieldKey": key, "fieldValues": []}
            # Merge fieldValues, prefer real values
            existing_values = {fv["retrievedValue"]: fv for fv in merged_fields[key]["fieldValues"]}
            for fv in field.get("fieldValues", []):
                rv = fv["retrievedValue"]
                if rv not in existing_values or existing_values[rv]["retrievedValue"] in ("NA", None, "", "Not Found"):
                    if rv not in ("NA", None, "", "Not Found"):
                        existing_values[rv] = fv
                    elif rv not in existing_values:
                        existing_values[rv] = fv
            merged_fields[key]["fieldValues"] = list(existing_values.values())

        # Merge gridValuesList
        for grid in chunk.get("gridValuesList", []):
            gkey = grid["gridKey"]
            if gkey not in merged_grids:
                merged_grids[gkey] = {
                    "gridKey": gkey,
                    "documentId": grid.get("documentId", ""),
                    "rowList": []
                }
            # Merge rows by order
            existing_rows = {r["order"]: r for r in merged_grids[gkey]["rowList"]}
            for row in grid.get("rowList", []):
                order = row["order"]
                if order not in existing_rows:
                    existing_rows[order] = row
                else:
                    # Merge fieldValuesList in this row
                    fv_map = {(fv["fieldKey"], fv.get("retrievedValue", "")): fv for fv in existing_rows[order].get("fieldValuesList", [])}
                    for fv in row.get("fieldValuesList", []):
                        fv_key = (fv["fieldKey"], fv.get("retrievedValue", ""))
                        if fv_key not in fv_map or fv_map[fv_key].get("retrievedValue", "") in ("NA", None, "", "Not Found"):
                            if fv.get("retrievedValue", "") not in ("NA", None, "", "Not Found"):
                                fv_map[fv_key] = fv
                            elif fv_key not in fv_map:
                                fv_map[fv_key] = fv
                    existing_rows[order]["fieldValuesList"] = list(fv_map.values())
            merged_grids[gkey]["rowList"] = list(existing_rows.values())

    # Final merged lists
    merged_result = {
        "fieldValuesList": list(merged_fields.values()),
        "gridValuesList": list(merged_grids.values())
    }
    return merged_result

# Example usage:
# merged_response = merge_chunked_final_responses([chunk1, chunk2, ...])
# print(json.dumps(merged_response, indent=2, ensure_ascii=False))

# Example usage:
# merged_response = merge_chunked_final_responses([chunk1, chunk2, ...])
# print(json.dumps(merged_response, indent=2, ensure_ascii=False))
            
