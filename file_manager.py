import uuid
import aiofiles
from pathlib import Path
from typing import List, Tuple, Dict, Any
from fastapi import UploadFile, HTTPException
from models import Document
from config import AppConfig
from logging_config import get_logger

logger = get_logger(__name__)

class FileManager:
    def __init__(self, config: AppConfig = AppConfig()):
        self.config = config
        self.temp_dir = config.TEMP_DIR
        self.temp_dir.mkdir(exist_ok=True)
        
    async def validate_and_save_files(
        self, 
        files: List[UploadFile], 
        documents_metadata: List[Document]
    ) -> Tuple[List[str], List[Dict[str, Any]]]:
        """Validate, save files and return temp file paths and document info"""
        
        if len(files) != len(documents_metadata):
            raise HTTPException(
                status_code=400,
                detail=f"Mismatch: {len(files)} files uploaded but {len(documents_metadata)} document metadata provided"
            )
        
        temp_files = []
        documents = []
        
        try:
            for i, (file, doc_meta) in enumerate(zip(files, documents_metadata)):
                await self._validate_file(file)
                
                file_format, file_category = self._extract_file_metadata(file, doc_meta)
                
                file_path = await self._save_file(file, file_format)
                temp_files.append(str(file_path))
                
                # Create document info
                document_info = self._create_document_info(
                    file, file_path, file_format, file_category, doc_meta
                )
                documents.append(document_info)
                
                logger.info(f"Successfully prepared file {file.filename} for document {doc_meta.documentId}")

            return temp_files, documents
        
        except Exception as e:
            await self.cleanup_temp_files(temp_files)
            raise HTTPException(status_code=400, detail=f"File preparation failed: {str(e)}")
        
        
    async def _validate_file(self, file: UploadFile) -> None:
        if not file.filename:
            raise ValueError("Filename is required")
        
        file_ext = Path(file.filename).suffix.lower()
        if file_ext not in self.config.ALLOWED_EXTENSIONS:
            raise ValueError(
                f"File extension '{file_ext}' not allowed. "
                f"Allowed: {', '.join(self.config.ALLOWED_EXTENSIONS)}"
            ) 
         
        # Check file size      
        content = await file.read()
        if len(content) > self.config.MAX_FILE_SIZE:
            raise ValueError(f"File size exceeds maximum allowed size of {self.config.MAX_FILE_SIZE} bytes")
        
        # Reset file pointer
        await file.seek(0)
        
    def _extract_file_metadata(self, file: UploadFile, doc_meta: Document) -> Tuple[str, str]:
        file_format = Path(file.filename).suffix.lstrip('.').lower()
        file_category = "unknown"
        
        # Override with metadata if provided
        for attr in doc_meta.associatedAttributesList:
            if attr.key == "file-format":
                file_format = attr.value.lower()
            elif attr.key == "file-categorization":
                file_category = attr.value
        
        return file_format, file_category
    
    async def _save_file(self, file: UploadFile, file_format: str) -> Path:
        secure_filename = f"{uuid.uuid4().hex}.{file_format}"
        file_path = self.temp_dir / secure_filename
        
        async with aiofiles.open(file_path, 'wb') as f:
            content = await file.read()
            await f.write(content)
        
        return file_path
    
    def _create_document_info(
        self, 
        file: UploadFile, 
        file_path: Path, 
        file_format: str, 
        file_category: str, 
        doc_meta: Document
    ) -> Dict[str, Any]:
        return {
            "name": file.filename,
            "file_path": str(file_path),
            "file_type": file_format,
            "document_id": doc_meta.documentId,
            "category": file_category,
            "attributes": {attr.key: attr.value for attr in doc_meta.associatedAttributesList}
        }
    
    async def cleanup_temp_files(self, temp_files: List[str]) -> None:
        for temp_file in temp_files:
            try:
                Path(temp_file).unlink(missing_ok=True)
                logger.info(f"Cleaned up temp file: {temp_file}")
            except Exception as e:
                logger.warning(f"Failed to delete temp file {temp_file}: {str(e)}")