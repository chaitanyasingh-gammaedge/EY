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
from typing import Optional, Any, List, Tuple
import httpx
from azure.identity import ClientSecretCredential
import asyncio
from logging_config import get_logger
from AWS.extract_with_textract import AWSTextractService
from AWS.AWS_Token import get_aws_token
from concurrent.futures import ThreadPoolExecutor

# Import redaction function
from extract_pdf_redact import extract_and_redact_pdf_text

# Import Brazil extraction & validation
from brazil_extractor import extract_brazil_fields, validate_brazil_data

logger = get_logger(__name__)

class MultiFileTextExtractor:
    def __init__(self):
        logger.info("Initializing MultiFileTextExtractor")
        self.textract_service = AWSTextractService()
   
    async def extract_text_from_file(self, file_path: str, file_type: str) -> dict:
        logger.info(f"Starting text extraction from file: {file_path}, type: {file_type}")
        try:
            file_name = os.path.basename(file_path)
            logger.debug(f"Processing file: {file_name}")
            
            if file_type.lower() == "pdf":
                logger.info(f"Processing PDF file with pdfplumber: {file_path}")
                text = await self._extract_from_pdf(file_path)
                text_dict = json.loads(text)
                all_text = "\n".join(page["page_content"] for page in text_dict.get("pages", []))
                print("all_text_len", len(all_text))
                
                if all_text and len(all_text.strip()) > 50:
                    logger.info(f"Successfully extracted text from PDF using pdfplumber: {file_name} ({len(text)} characters)")
                    print("path plumber", file_path)

                   
                    print("\n🔹 Running PII redaction for extracted text...")
                    redacted_text, mapping = extract_and_redact_pdf_text(file_path)

                    if mapping:
                        print(f"🔹 {len(mapping)} sensitive entities were redacted.")
                    else:
                        print("No PII entities detected.")

                   
                    print("\nExtracting Brazil document fields...")
                    extracted_fields = extract_brazil_fields(redacted_text)

                    
                    validated_fields = validate_brazil_data(extracted_fields)

                    
                    return {
                        "file_name": file_name,
                        "extracted_text": redacted_text,
                        "pii_mapping": mapping,
                        "brazil_fields": extracted_fields,
                        "validated_fields": validated_fields
                    }

                else:
                    # Fallback to AWS Textract
                    logger.info(f"Processing PDF with AWS Textract: {file_path}")
                    print("path textract", file_path)
                    extracted_text = await self.textract_service.extract_text(file_path)
                    logger.info(f"AWS Textract extraction completed for {file_name} ({len(extracted_text)} characters)")

                    # --- 🔹 Redaction for Textract text ---
                    print("\n🔹 Running PII redaction for Textract output...")
                    temp_path = f"temp_{file_name}"
                    with open(temp_path, "w", encoding="utf-8") as f:
                        f.write(extracted_text)
                    redacted_text, mapping = extract_and_redact_pdf_text(temp_path)
                    os.remove(temp_path)

                    # --- 🔹 Brazil Field Extraction ---
                    extracted_fields = extract_brazil_fields(redacted_text)
                    validated_fields = validate_brazil_data(extracted_fields)

                    return {
                        "file_name": file_name,
                        "extracted_text": redacted_text,
                        "pii_mapping": mapping,
                        "brazil_fields": extracted_fields,
                        "validated_fields": validated_fields,
                        "s3_object": ""
                    }

            elif file_type.lower() in ["tiff", "jpg", "jpeg", "png"]:
                logger.info(f"Processing image file with AWS Textract: {file_path}")
                file_name, extracted_text, s3_object = await self.textract_service.extract_text(file_path)
                logger.info(f"AWS Textract extraction completed for image {file_name} ({len(extracted_text)} characters)")
                
                # Redaction + Brazil extraction for image text
                redacted_text, mapping = extract_and_redact_pdf_text(file_path)
                extracted_fields = extract_brazil_fields(redacted_text)
                validated_fields = validate_brazil_data(extracted_fields)

                return {
                    "file_name": file_name,
                    "extracted_text": redacted_text,
                    "pii_mapping": mapping,
                    "brazil_fields": extracted_fields,
                    "validated_fields": validated_fields
                }

            elif file_type.lower() in ['docx', 'doc']:
                logger.info(f"Processing DOCX file: {file_path}")
                text = await self._extract_from_docx(file_path)
                logger.info(f"Successfully extracted text from DOCX: {file_name} ({len(text)} characters)")

                # Redaction + Brazil extraction
                redacted_text, mapping = extract_and_redact_pdf_text(file_path)
                extracted_fields = extract_brazil_fields(redacted_text)
                validated_fields = validate_brazil_data(extracted_fields)

                return {
                    "file_name": file_name,
                    "extracted_text": redacted_text,
                    "pii_mapping": mapping,
                    "brazil_fields": extracted_fields,
                    "validated_fields": validated_fields
                }

            elif file_type.lower() in ['xlsx', 'xls']:
                logger.info(f"Processing Excel file: {file_path}")
                text = await self._extract_from_excel(file_path)
                logger.info(f"Successfully extracted text from Excel: {file_name} ({len(text)} characters)")
                return {
                    "file_name": file_name,
                    "extracted_text": text
                }

            elif file_type.lower() == 'txt':
                logger.info(f"Processing text file: {file_path}")
                text = await self._extract_from_text(file_path)
                logger.info(f"Successfully extracted text from TXT: {file_name} ({len(text)} characters)")
                extracted_fields = extract_brazil_fields(text)
                validated_fields = validate_brazil_data(extracted_fields)
                return {
                    "file_name": file_name,
                    "extracted_text": text,
                    "brazil_fields": extracted_fields,
                    "validated_fields": validated_fields
                }

            else:
                logger.error(f"Unsupported file type: {file_type} for file: {file_path}")
                raise ValueError(f"Unsupported file type: {file_type}")

        except Exception as e:
            logger.error(f"Error extracting text from {file_path}: {str(e)}", exc_info=True)
            return {
                "file_name": os.path.basename(file_path),
                "extracted_text": "",
                "error": str(e)
            }

    async def extract_text_from_files(self, files: List[Tuple[str, str]]) -> List[dict]:
        import datetime
        current_time = datetime.datetime.now().strftime("%H:%M:%S")
        start_time = time.time()
        print(f"extraction starttime{files}", current_time)
        print(f"Starting batch text extraction for {len(files)} files")

        try:
            tasks = [self.extract_text_from_file(file_path, file_type) for file_path, file_type in files]
            results = await asyncio.gather(*tasks)
            current_time = datetime.datetime.now().strftime("%H:%M:%S")
            print(f"extraction endtime{files}", current_time)
            print(f"Total execution time: {time.time() - start_time:.2f}s")
            return results

        except Exception as e:
            logger.error(f"Error in batch text extraction: {str(e)}", exc_info=True)
            raise

    async def _extract_from_pdf(self, file_path: str) -> str:
        start_time = time.time()
        def sync_pdf_extract(path):
            try:
                with pdfplumber.open(path) as pdf:
                    document = []
                    for i, page in enumerate(pdf.pages, start=1):
                        page_text = page.extract_text() or ""
                        document.append({
                            "page_number": i,
                            "page_content": page_text.strip()
                        })
                    result = {
                        "filename": os.path.basename(path),
                        "total_pages": len(document),
                        "pages": document
                    }
                print("extraction time:", time.time() - start_time)
                return json.dumps(result, ensure_ascii=False)
            except Exception as e:
                logger.error(f"Error extracting text with pdfplumber from {file_path}: {e}", exc_info=True)
                return ""
        return await asyncio.to_thread(sync_pdf_extract, file_path)

    async def _extract_from_docx(self, file_path: str) -> str:
        def sync_docx_extract(path):
            try:
                doc = docx.Document(path)
                text = "\n".join([p.text for p in doc.paragraphs if p.text.strip()])
                return text.strip()
            except Exception as e:
                logger.error(f"Error extracting text from DOCX: {e}", exc_info=True)
                return ""
        return await asyncio.to_thread(sync_docx_extract, file_path)

    async def _extract_from_excel(self, file_path: str) -> str:
        def sync_excel_extract(path):
            try:
                workbook = openpyxl.load_workbook(path)
                text = ""
                for sheet_name in workbook.sheetnames:
                    sheet = workbook[sheet_name]
                    text += f"Sheet: {sheet_name}\n"
                    for row in sheet.iter_rows(values_only=True):
                        row_text = " | ".join([str(cell) if cell else "" for cell in row])
                        text += row_text + "\n"
                return text.strip()
            except Exception as e:
                logger.error(f"Error extracting text from Excel: {e}")
                return ""
        return await asyncio.to_thread(sync_excel_extract, file_path)

    async def _extract_from_text(self, file_path: str) -> str:
        try:
            async with aiofiles.open(file_path, 'r', encoding='utf-8') as file:
                return await file.read()
        except Exception as e:
            logger.error(f"Error extracting text from TXT: {e}", exc_info=True)
            return ""


async def main():
    processor = MultiFileTextExtractor()
    SAMPLE_FILES = [
        (r"C:\Users\asikarwa\Desktop\Document_extraction\olympus\Samples\Sample_PS.pdf", "pdf")
    ]
    results = await processor.extract_text_from_files(SAMPLE_FILES)
    print("\nFinal Redacted + Extracted Results:\n")
    for r in results:
        print(f"File: {r['file_name']}")
        print(f"Extracted Text Sample:\n{r['extracted_text'][:500]}...\n")
        print(f"Brazil Fields Extracted: {r.get('brazil_fields', {})}")
        print(f"Validated Fields: {r.get('validated_fields', {})}\n")

if __name__ == "__main__":
    asyncio.run(main())
