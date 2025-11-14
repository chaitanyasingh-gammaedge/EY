
import os,certifi

_ssl_cert = os.getenv("SSL_CERT_PATH") or certifi.where()
os.environ.setdefault("SSL_CERT_FILE", _ssl_cert)
os.environ.setdefault("REQUESTS_CA_BUNDLE", _ssl_cert)
# print("SSL_CERT_FILE:", os.environ.get("SSL_CERT_FILE"))
# print("REQUESTS_CA_BUNDLE:", os.environ.get("REQUESTS_CA_BUNDLE"))
# print("certifi.where():", certifi.where())

from dotenv import load_dotenv
load_dotenv()
from fastapi import FastAPI, HTTPException, Form, File, UploadFile, Depends,Body
from fastapi.middleware.cors import CORSMiddleware
from typing import List
import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from auth_dependency import authDependency
from auth import authorize_user
from config import AppConfig
from models import ProcessingRequest, ProcessingResponse
from file_manager import FileManager
from processing_service import ProcessingService
from azure_client import AzureOpenaiClient
from logging_config import get_logger
# from authentication import auth_middleware

logger = get_logger(__name__)

config = AppConfig()
file_manager = FileManager(config)
processing_service = ProcessingService(config)

app =FastAPI(
    title=config.API_TITLE,
    
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
# app.middleware("http")(auth_middleware)

# def get_file_service() -> FileManager:
#     return file_manager

# def get_processing_service() -> ProcessingService:
#     return processing_service


@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail},
    )

@app.post("/process_documents")
async def process_documents_api(
    files:List[UploadFile]=File(...),
    request_data:str=Form(...),
    # request_data:ProcessingRequest= Body(...),
    use_azure_redaction: bool = Form(default=True),
    auth:authDependency=Depends(),
    # file_mng: FileManager = Depends(get_file_service),
    # processing_svc: ProcessingService = Depends(get_processing_service),

):
    
    """
    Process documents with field extraction
    
    Args:
        request: ProcessingRequest JSON payload
        files: List of uploaded files
    
    Returns:
        ProcessingResponse with extracted field values
    """
    logger.info(f"API: Processing request with {len(files)} files")
    temp_files = []

    try:
        
        try:
            import time
            start_time=time.time()
            request_data = ProcessingRequest.model_validate_json(request_data)
            request_data_validation_time=time.time()-start_time
            print("proceesing_time request_data",request_data_validation_time)
            # print("requestdatata",request_data)
            # print("requestdatata",type(request_data))

        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Invalid request data: {str(e)}")

        if len(files) > config.MAX_FILES:
            raise HTTPException(
                status_code=400, 
                detail=f"Too many files. Maximum {config.MAX_FILES} allowed"
            )
        temp_files, documents = await file_manager.validate_and_save_files(
            files,request_data.documentsList )
        # print("documents",documents)
        # print("tempfiles",temp_files)
        # documentID=documents.get("document_id")
        # print("request_data",request_data.gridList)
        result = await processing_service.process_documents(
            temp_files,
            documents,
            request_data,
            use_azure_redaction)
        field_values_list=result.get("fieldValuesList")
        grid_values_list=result.get("gridValuesList")
        response_data = ProcessingResponse(
                        messageTypeVersion=request_data.messageTypeVersion,
                        # requestIdentifier= "", 
                        status="success",
                        fieldValuesList=field_values_list,
                        gridValuesList=grid_values_list
        )
        
        logger.info(f"Successfully processed {len(files)} files")
        return response_data
    
    except HTTPException as http_exc:
        logger.error(f"HTTP error during processing: {http_exc.detail}")
        raise http_exc
    except Exception as e:
        logger.error(f"Unexpected error processing documents: {str(e)}")
        raise HTTPException(status_code=500, 
                            detail=f"Processing failed: {str(e)}")
    finally:
        if temp_files:
            await file_manager.cleanup_temp_files(temp_files)

@app.get("/health")            
async def health_check():
    """Health check endpoint"""
    
    return JSONResponse(content={"status": "ok"}, status_code=200)

@app.get("/")            
async def root():
    """API information endpoint"""
    return {
        "message": config.API_TITLE,
        "version": config.API_VERSION,
        "endpoints": {
            "POST /process_documents": "Process documents with field extraction",
            "GET /health": "Health check",
            "GET /": "API information"
        },
        "documentation": "/docs"
    }
    
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app=app, 
        host="localhost", 
        port=8000,
        log_level="info"
    )