from dotenv import load_dotenv
load_dotenv()
import os
import pdfplumber
import PyPDF2
import docx
import time
import openpyxl
import aiofiles
import json
from pdf2image import convert_from_path
import pytesseract
import logging
from typing import Optional, Any,List,Tuple
import httpx
from azure.identity import ClientSecretCredential
import asyncio
from logging_config import get_logger
from AWS.extract_with_textract import AWSTextractService
from AWS.AWS_Token import get_aws_token
from concurrent.futures import ThreadPoolExecutor


logger = get_logger(__name__)

class MultiFileTextExtractor:
    def __init__(self):
        
        logger.info("Initializing MultiFileTextExtractor")
        self.textract_service=AWSTextractService()
   
    async def extract_text_from_file(self, file_path: str, file_type: str) -> str:
        logger.info(f"Starting text extraction from file: {file_path}, type: {file_type}")
        try:
            file_name=os.path.basename(file_path)
            logger.debug(f"Processing file: {file_name}")
            
            if file_type.lower()=="pdf":
                logger.info(f"Processing PDF file with pdfplumber: {file_path}")
                text= await self._extract_from_pdf(file_path)
                # print("textttt",text)
                text_dict = json.loads(text)
                # Assume 'data' is your dictionary
                all_text = "\n".join(page["page_content"] for page in text_dict.get("pages", []))
                print("Extracted text:", all_text[:500])  # prints first 500 chars
                print("all_text_len",len(all_text))
                if all_text and len(all_text.strip()) > 50:
                    logger.info(f"Successfully extracted text from PDF using pdfplumber: {file_name} ({len(text)} characters)")
                    print("path plumber",file_path)
                    return {
                        "file_name": file_name,
                        "extracted_text": text
                        }
                else:
                    logger.info(f"Processing PDF with AWS Textract: {file_path}")
                    print("path textract",file_path)
                    extracted_text = await self.textract_service.extract_text(file_path)
                    logger.info(f"AWS Textract extraction completed for {file_name} ({len(extracted_text)} characters)")
                    
                    return {
                        "file_name": file_name,
                        "extracted_text": extracted_text,
                        "s3_object": ""
                    }  
                    
            elif file_type.lower() in ["tiff", "jpg", "jpeg", "png"]:
                logger.info(f"Processing image file with AWS Textract: {file_path}")
                file_name, extracted_text, s3_object = await self.textract_service.extract_text(file_path)
                logger.info(f"AWS Textract extraction completed for image {file_name} ({len(extracted_text)} characters)")
                return {
                        "file_name": file_name,
                        "extracted_text": extracted_text,
                    
                    }        
            elif file_type.lower() in ['docx', 'doc']:
                logger.info(f"Processing DOCX file: {file_path}")
                text= await self._extract_from_docx(file_path)
                logger.info(f"Successfully extracted text from DOCX: {file_name} ({len(text)} characters)")
                return {
                    "file_name": file_name,
                    "extracted_text": text,
                }
            elif file_type.lower() in ['xlsx', 'xls']:
                logger.info(f"Processing Excel file: {file_path}")
                text = await self._extract_from_excel(file_path)
                logger.info(f"Successfully extracted text from Excel: {file_name} ({len(text)} characters)")

                return {
                    "file_name": file_name,
                    "extracted_text": text,
                }
            elif file_type.lower() == 'txt':
                logger.info(f"Processing text file: {file_path}")

                text = await self._extract_from_text(file_path)
                logger.info(f"Successfully extracted text from TXT: {file_name} ({len(text)} characters)")

                return {
                    "file_name": file_name,
                    "extracted_text": text,
                }
            else:
                logger.error(f"Unsupported file type: {file_type} for file: {file_path}")
                raise ValueError(f"Unsupported file type: {file_type}")
        except Exception as e:
            logger.error(f"Error extracting text from {file_path}: {str(e)}", exc_info=True)
            return {
                "file_name": os.path.basename(file_path),
                "extracted_text": "",
                "s3_object": "",
                "error": str(e)
            }
            
    async def extract_text_from_files(self, files: List[Tuple[str, str]]) -> List[dict]:
        import datetime
        from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor

        current_time = datetime.datetime.now().strftime("%H:%M:%S")
        start_time = time.time()

        print(f"extraction starttime{files}",current_time) 
        print(f"Starting batch text extraction for {len(files)} files")
        try:
            max_workers = min(os.cpu_count() or 4, len(files))

            # with ProcessPoolExecutor(max_workers = max_workers) as executor:
            #     results = list(executor.map(self.extract_text_from_file,  [file_path for file_path, _ in files], 
            #                    [file_type for _, file_type in files]))
            tasks = [self.extract_text_from_file(file_path, file_type) for file_path, file_type in files]
            results = await asyncio.gather(*tasks)
            successful_extractions = len([r for r in results if r.get("extracted_text") and not r.get("error")])
            failed_extractions = len(results) - successful_extractions
            logger.info(f"Batch extraction completed: {successful_extractions} successful, {failed_extractions} failed")
            if failed_extractions > 0:
                failed_files = [r.get("file_name") for r in results if r.get("error")]
                logger.warning(f"Failed extractions for files: {failed_files}")
            current_time = datetime.datetime.now().strftime("%H:%M:%S")
            print(f"extraction endtime{files}",current_time) 
            total_time = time.time() - start_time
            print(f"Total execution time: {total_time:.2f}s")
            return results
        
        except Exception as e:
            logger.error(f"Error in batch text extraction: {str(e)}", exc_info=True)
            raise
    
    
    async def _extract_from_pdf(self, file_path: str) -> str:
        start_time=time.time()
        """Extract text from PDF using pdfplumber only."""
        logger.debug(f"Starting PDF extraction with pdfplumber: {file_path}")
        def sync_pdf_extract(path):
            try:
                with pdfplumber.open(path) as pdf:
                    document = []
                    for i, page in enumerate(pdf.pages, start=1):
                        page_text = page.extract_text() or ""
                        document.append({
                            "page_number": i,
                            "text": page_text.strip()
                        })
                        logger.debug(f"Extracted text for page {i}: {len(page_text)} characters")

                    # Prepare the JSON-like structure
                    page_count = len(document)
                    extracted_json_file = {
                        "filename": os.path.basename(path),
                        "total_pages": page_count,
                        "pages": [
                            {
                                "page_number": page["page_number"],
                                "page_content": page["text"]
                            }
                            for page in document
                        ]
                    }

                # Convert to JSON string
                extracted_json_str = json.dumps(extracted_json_file, ensure_ascii=False)
                logger.debug(f"Extraction completed for {path}, total pages: {page_count}")
                print("extraction time:",time.time()-start_time)
                return extracted_json_str
            except Exception as e:
                logger.error(f"Error extracting text with pdfplumber from {file_path}: {e}", exc_info=True)
                return ""
        result = await asyncio.to_thread(sync_pdf_extract, file_path)
        logger.debug(f"PDF extraction completed, result length: {len(result)} characters")
        return result
    
    async def _extract_from_docx(self, file_path: str) -> str:
        logger.debug(f"Starting DOCX extraction: {file_path}")
        
        def sync_docx_extract(path):
            try:
                doc = docx.Document(path)
                text = ""
                for i, paragraph in enumerate(doc.paragraphs):
                    if paragraph.text.strip():  
                        text+=paragraph.text +"\n"
                        logger.debug(f"Paragraph {i+1}: {len(paragraph.text)} characters")
                logger.debug(f"Total extracted DOCX text length: {len(text)} characters")
                return text.strip()
            except Exception as e:
                logger.error(f"Error extracting text from DOCX: {e}",exc_info=True)
                return ""
        return await asyncio.to_thread(sync_docx_extract, file_path)
    
    def extract_page(self,page_info):
        """Extract text from a single page"""
        page_num, page = page_info
        try:
            text = page.extract_text() or ""
            return {
                "page_number": page_num,
                "text": text.strip()
            }
        except Exception as e:
            logger.error(f"Error extracting page {page_num}: {e}")
            return {
                "page_number": page_num,
                "text": ""
            }
    
    def sync_pdf_extract(self,file_path):
        """Extract text from a single PDF with parallel page processing"""
        start_time = time.time()
        try:
            with pdfplumber.open(file_path) as pdf:
                page_count = len(pdf.pages)

                # create page info list
                page_infos = [(i+1, page) for i, page in enumerate(pdf.pages)]

                # parallel page processing
                with ThreadPoolExecutor(max_workers=min(8, page_count)) as executor:
                    document = list(executor.map(self.extract_page, page_infos))

                # build result
                result = {
                    "filename": os.path.basename(file_path),
                    "filepath": file_path,
                    "total_pages": page_count,
                    "pages": document,
                    "extraction_time": time.time() - start_time,
                    "status": "success"
                }

                logger.info(f"Extracted {file_path}: {page_count} pages in {result['extraction_time']:.2f}s")
                return result
        except Exception as e:
            logger.error(f"Error extracting {file_path}: {e}", exc_info=True)
            return {
                "filename": os.path.basename(file_path),
                "filepath": file_path,
                "status": "error",
                "error": str(e),
                "extraction_time": time.time() - start_time
            }
            
    def extract_pdf_process(file_path: str) -> dict:
        """
        Extract PDF using process-based parallelism
        works with ProcessPoolExecutor
        """
        start_time = time.time()
    
        try:
            with pdfplumber.open(file_path) as pdf:
                pages = []
                for i, page in enumerate(pdf.pages, start=1):
                    text = page.extract_text() or ""
                    pages.append({
                        "page_number": i,
                        "text": text.strip()
                    })
    
                return {
                    "filename": os.path.basename(file_path),
                    "filepath": file_path,
                    "total_pages": len(pages),
                    "pages": pages,
                    "extraction_time": time.time() - start_time,
                    "status": "success"
                }
        except Exception as e:
            logger.error(f"Error extracting {file_path}: {e}")
            return {
                "filename": os.path.basename(file_path),
                "filepath": file_path,
                "status": "error",
                "error": str(e),
                "extraction_time": time.time() - start_time
            }
    
    async def _extract_from_excel(self, file_path: str) -> str:
        def sync_excel_extract(path):
            try:
                workbook = openpyxl.load_workbook(path)
                text = ""
                for sheet_name in workbook.sheetnames:
                    sheet = workbook[sheet_name]
                    text += f"Sheet: {sheet_name}\n"
                    for row in sheet.iter_rows(values_only=True):
                        row_text = " | ".join([str(cell) if cell is not None else "" for cell in row])
                        text += row_text + "\n"
                return text.strip()
            except Exception as e:
                logger.error(f"Error extracting text from Excel: {e}")
                return ""
        return await asyncio.to_thread(sync_excel_extract, file_path)
    
    async def _extract_from_text(self, file_path: str) -> str:
        logger.debug(f"Starting text file extraction: {file_path}")
        
        try:
            async with aiofiles.open(file_path, 'r', encoding='utf-8') as file:
                text= await file.read()
                logger.debug(f"Text file extraction completed: {len(text)} characters")
                return text
                
        except Exception as e:
            logger.error(f"Error extracting text from TXT: {e}",exc_info=True)
            return ""
        


async def main():
    processor = MultiFileTextExtractor()
    # SAMPLE_FILES=[(r"C:\Users\ESkardekas\Documents\olympus\Samples\Sample_PS.pdf","pdf"),(r"C:/Users/uprevika/Downloads/C-10549980463.pdf","pdf")]
    # SAMPLE_FILE = r"C:/Users/uprevika/Downloads/C-10549980463.pdf"
    # SAMPLE_FILES=[(r"C:\Olympus_Code\Samples\Sample_PS.pdf","pdf"),(r"C:/Users/uprevika/Downloads/C-10549980463.pdf","pdf")]
    # SAMPLE_FILE = [(r"C:\Olympus_Code\Samples\Sample_PS.pdf","pdf")]
    # SAMPLE_FILE = [(r"C:\Users\uprevika\Downloads\Files\Files\Page 1 Nominas 07.2024 v2.pdf","pdf")]
    # SAMPLE_FILE = [(r"C:\Users\uprevika\Downloads\Files\Files\SOPRA One Page.pdf","pdf")]
    # SAMPLE_FILE = [(r"C:\Users\uprevika\Downloads\Files\Files\Page 1 nominas enero25 HOTEL RITZ.pdf","pdf")]
    # SAMPLE_FILE = [(r"C:\Users\uprevika\Downloads\Files\Files\Spanish Payslip 1.pdf","pdf")]
    SAMPLE_FILE = [(r"C:\Users\asikarwa\Desktop\Document_extraction\olympus\Samples\Sample_PS.pdf","pdf")]
    # SAMPLE_FILE = [(r"C:\Users\uprevika\Downloads\Contract DGE EPS T3.pdf","pdf")]
    SAMPLE_FILES=[
    (r"C:\Users\asikarwa\Desktop\Document_extraction\olympus\Samples\Sample_PS.pdf", "pdf"),
    # (r"C:\Users\uprevika\Downloads\Contract DGE EPS T1 (1).pdf", "pdf"),
    # (r"C:\Users\uprevika\Downloads\OneDrive_2025-10-27\Contract Document\SOFINPAR_FY25-DGE PS-871.pdf", "pdf"),
    # (r"C:\Users\uprevika\Downloads\OneDrive_2025-10-27\Contract Document\Contract DGE MM T3.pdf", "pdf")
    ]

    # result = await processor.classify_pdf(file_path=SAMPLE_PATH)
    result = await processor.extract_text_from_files(SAMPLE_FILES)

if __name__ == "__main__":
    asyncio.run(main())


