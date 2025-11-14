import json
import time
from typing import Dict, Any, List
from models import ProcessingRequest, FieldValuesList, FieldValue
from main import _run_processing_for_files
from logging_config import get_logger
from dotenv import load_dotenv
load_dotenv()

logger = get_logger(__name__)

class ProcessingService:
    
    def __init__(self, config):
        self.config = config
    
    async def process_documents(
        self, 
        temp_files: List[str], 
        documents:List[str],
        request: ProcessingRequest,
        use_azure_redaction: bool = True
    ) -> Dict:

    
        if not temp_files:
            logger.error("No temp files provided for processing")
            return self._create_error_response(request)
        
        if not request:
            logger.error("No request provided for processing")
            raise ValueError("ProcessingRequest is required")
        
        if not request.fieldList and not request.gridList:
            logger.warning("No fields requested in the request")
            return {
            "fieldValuesList": [],
            "gridValuesList": []
                }
        
        try:
            logger.info(f"Starting processing for {len(temp_files)} files")
            
            fields_needed = [field.fieldKey for field in request.fieldList]
            language_code = getattr(request, 'languageCode', 'en')  # Default to 'en' if not provided
            
            field_details={}
            for field in request.fieldList:
                field_details[field.fieldKey]={
                    'type': getattr(field, 'fieldType', 'text'),
                    'help_text': getattr(field, 'fieldHelpText', ''),
                    'additional_prompt': getattr(field, 'additionalPrompt', ''),
                    'additional_context': getattr(field, 'additionalContext', '')
                }
            gridlist=self.convert_grid_objects_to_dict(request.gridList)
            # print("gridlist====",gridlist)
            # print("request",request)
            # print("filed",request.fieldList)
            # print("grid------",request.gridList)
            
            
            logger.info(f"Processing with language code: {language_code}")
            start_time=time.time()
            # Call main processing function
            final_state = await _run_processing_for_files(
                file_paths=temp_files,
                documents=documents,
                fields_needed=fields_needed,
                field_details=field_details,
                gridlist=gridlist,  
                language_code=language_code,
                use_azure_redaction=use_azure_redaction
            )
            print("proccessing_time of main file",time.time()-start_time)
            print("DEBUG final_state type:", type(final_state))
            if final_state is None:
                logger.error("Processing returned None state (final_state is None)")
                return self._create_error_response(request)
            if not final_state:
                logger.error("Processing returned None state")
                return self._create_error_response(request)
            
            if final_state.get("error"):
                logger.error(f"Processing error: {final_state.get('error')}")
                return self._create_error_response(request)
            
            final_result=final_state.get("final_result",{}) if final_state else{}
            # print("apifianl_res",final_result)
            
            if isinstance(final_result, str):
                try:
                    final_result = json.loads(final_result)
                except Exception as e:
                    logger.error(f"Failed to parse final_result string: {e}")
                    return self._create_error_response(request)
            
            # Transform final_result to required format
    
            transformed = self.transform_final_response(final_result)
            return transformed
                    
            
            
        except Exception as e :
            logger.error(f"Processing failed: {str(e)}")
            return self._create_error_response(request)
    
    def convert_grid_objects_to_dict(self,gridlist):
        grid_list = []
        for grid in gridlist:
            # print("gridkey",getattr(grid, "gridKey", ""))
            grid_dict = {
                "gridKey": getattr(grid, "gridKey", ""),
                "gridName": getattr(grid, "gridName", ""),
                "fieldList": [
                    {
                        "fieldKey": getattr(field, "fieldKey", ""),
                        "fieldName": getattr(field, "fieldName", ""),
                        "fieldType": getattr(field, "fieldType", ""),
                        "fieldHelpText": getattr(field, "fieldHelpText", ""),
                        "additionalPrompt": getattr(field, "additionalPrompt", ""),
                        "additionalContext": getattr(field, "additionalContext", "")
                    }
                    for field in getattr(grid, "fieldList", [])
                ],
                "gridContextList": getattr(grid, "gridContextList", [])
            }
            grid_list.append(grid_dict)
        # print("grid_dict",grid_list)
        return grid_list
    
    def transform_final_response(self, final_response):
        fieldValuesList = []
        gridValuesList = []
    
        # Collect all unique fieldKeys
        field_keys = set()
        for doc_data in final_response.values():
            for field in doc_data.get("fieldValuesList", []):
                field_keys.add(field["fieldKey"])
    
        # Build fieldValuesList
        for doc_id, doc_data in final_response.items():
            for fv in doc_data.get("fieldValuesList", []):
                field_key = fv.get("fieldKey")
                for field_value in fv.get("fieldValues", []):
                    # Ensure documentId is present
                    if "documentId" not in field_value or not field_value["documentId"]:
                        field_value["documentId"] = doc_id
                    # Ensure confidenceScore is present
                    if "confidenceScore" not in field_value:
                        field_value["confidenceScore"] = ""
                    # Find if this field_key already exists in fieldValuesList
                    existing = next((item for item in fieldValuesList if item["fieldKey"] == field_key), None)
                    if existing:
                        existing["fieldValues"].append(field_value)
                    else:
                        fieldValuesList.append({
                            "fieldKey": field_key,
                            "fieldValues": [field_value]
                        })
    
        # Build gridValuesList
        for doc_id, doc_data in final_response.items():
            for grid in doc_data.get("gridValuesList", []):
                grid_out = {
                    "gridKey": grid.get("gridKey", ""),
                    "documentId": grid.get("documentId", doc_id),
                    "pageNumber": grid.get("pageNumber", ""),
                    "sectionName": grid.get("sectionName", ""),
                    "confidenceScore": grid.get("confidenceScore", ""),
                    "rowList": []
                }
                for row in grid.get("rowList", []):
                    row_out = {
                        "order": row.get("order", ""),
                        "documentId": row.get("documentId", doc_id),
                        "pageNumber": row.get("pageNumber", ""),
                        "sectionName": row.get("sectionName", ""),
                        "confidenceScore": row.get("confidenceScore", ""),
                        "fieldValuesList": []
                    }
                    for fv in row.get("fieldValuesList", []):
                        if "fieldValues" in fv:
                            # Ensure documentId is present in each field value
                            for fv_item in fv["fieldValues"]:
                                if "documentId" not in fv_item or not fv_item["documentId"]:
                                    fv_item["documentId"] = row_out["documentId"]
                                if "confidenceScore" not in fv_item:
                                    fv_item["confidenceScore"] = ""
                            row_out["fieldValuesList"].append(fv)
                        else:
                            field_key = fv.get("fieldKey")
                            field_value = {k: v for k, v in fv.items() if k != "fieldKey"}
                            # Ensure documentId is present
                            if "documentId" not in field_value or not field_value["documentId"]:
                                field_value["documentId"] = row_out["documentId"]
                            if "confidenceScore" not in field_value:
                                field_value["confidenceScore"] = ""
                            row_out["fieldValuesList"].append({
                                "fieldKey": field_key,
                                "fieldValues": [field_value]
                            })
                    grid_out["rowList"].append(row_out)
                gridValuesList.append(grid_out)
    
        return {
            "fieldValuesList": fieldValuesList,
            "gridValuesList": gridValuesList
        }

    def _create_error_response(self, request: ProcessingRequest) -> Dict:
        return {
        "fieldValuesList": [],
        "gridValuesList": []
        }
        
    
