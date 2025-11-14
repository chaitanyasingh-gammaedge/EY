import os
from PIL import Image
import random
import io
import tiktoken
import shortuuid
import base64
from pdfminer.high_level import extract_text
from pdfminer.pdfpage import PDFPage
from pdf2image import convert_from_path
from s3_utils import upload_file_to_s3
import boto3
import time
import pytesseract
from collections import defaultdict
#from redaction import RAGCustomRedactor 

def detect_file_category(path: str, sample_pages: int = 5):
    results =[]
    file_list = []
    if os.path.isdir(path):
        file_list = [os.path.join(path, f) for f in os.listdir(path)
                    if os.path.isfile(os.path.join(path, f))]
    else:
        file_list = [path]

    for file_path in file_list:
        ext = os.path.splitext(file_path)[1].lower()

        if ext in [".jpg", ".jpeg", ".png"]:
            try:
                Image.open(file_path)
                results.append("image")
            except:
                results.append("invalid_image")
            continue

        if ext == ".pdf":
            try:
                # Count total pages
                with open(file_path, "rb") as f:
                    total_pages = sum(1 for _ in PDFPage.get_pages(f))

                if total_pages == 0:
                    results.append("empty_pdf")
                    continue

                sample_pages_to_check = min(sample_pages, total_pages)
                sample_indices = sorted(random.sample(range(total_pages), sample_pages_to_check))

                text_page_count = 0
                for idx in sample_indices:
                    text = extract_text(file_path, page_numbers=[idx])
                    if text and text.strip():
                        text_page_count += 1

                results.append("pdf_readable") if text_page_count >= (len(sample_indices) / 2) else results.append("pdf_scanned")
            except:
                results.append("invalid_pdf")
            continue

        results.append("multiple_document_formats")

    unique_categories = set(results)
    return unique_categories.pop() if len(unique_categories) == 1 else "multiple document formats"


def pdf_extraction_chunks(model,file_path,overlap=0,chunk_size=1,chunk_type="normal"):
    #encoding= get_tokenizer(model)
    all_chunks=[]
    all_tokens = []
    page_references = []
    with open(file_path, "rb") as f:
        total_pages = list(PDFPage.get_pages(f))
        
    num_pages = len(total_pages)

    for start_page in range(0, num_pages, chunk_size):
        end_page = min(start_page + chunk_size, num_pages)
        chunk_text = ""
        pages_in_chunk = []

        for page_num in range(start_page, end_page):
            page_text = extract_text(file_path, page_numbers=[page_num])
            if page_text and page_text.strip():
                chunk_text += page_text.strip() + "\n\n"
                pages_in_chunk.append(page_num + 1)

        if chunk_text.strip():
            all_chunks.append({
                "pages": pages_in_chunk,       
                "chunk_index": len(all_chunks), 
                "text": chunk_text.strip()
            })

    return all_chunks 

def wait_for_job_completion(job_id):
    next_token= None
    all_blocks=[]
    while True:
        textract = boto3.client('textract')
        if next_token:
            response = textract.get_document_text_detection(JobId=job_id,NextToken=next_token)
        else:
            response = textract.get_document_text_detection(JobId=job_id)

        status = response['JobStatus']
        if status in ['SUCCEEDED', 'FAILED']:
            if status=='SUCCEEDED':
                all_blocks.extend(response.get('Blocks',[]))
                while 'NextToken' in response:
                    next_token = response['NextToken']
                    response=textract.get_document_text_detection(JobId=job_id,NextToken=next_token)
                    all_blocks.extend(response.get('Blocks',[]))
            break
        
        next_token= response.get('NextToken')
        time.sleep(2)
    return all_blocks

def extract_text_from_blocks(blocks):
    pages=defaultdict(list)
    for block in blocks:
      page_num = block.get('Page')
      if page_num:
          pages[page_num].append(block)
   
    return pages

def extract_text_aws(textract, bucket_name, file_key):
    response = textract.start_document_text_detection(
        DocumentLocation={'S3Object':{
                'Bucket': bucket_name,
                'Name':file_key
        }},
        )
    return response['JobId']

def aws_extraction(file_path,file_type,chunks_page=1):
    textract = boto3.client('textract')
    bucket_name = "dev-paras-llmocrdocstore-e923eda0"
    images_bytes = []
    file_list = []
    if os.path.isdir(file_path):
        file_list = [os.path.join(file_path, f) for f in os.listdir(file_path)
                    if os.path.isfile(os.path.join(file_path, f))]
    else:
        file_list = [file_path]
    pages_in_chunk = []
    if file_type=="image":
        for img in file_list:
            with open(img,"rb") as f:
                file_content = f.read()
            file_base64 = base64.b64encode(file_content).decode('utf-8')
            file_name= os.path.basename(file_path)
            output_s3_path, file_key = upload_file_to_s3(bucket_name, file_name, file_content)
            suffix = shortuuid.ShortUUID().random(length=8)
            doc_id = f"{file_name}-{suffix}"
            job_id = extract_text_aws(textract, bucket_name, file_key)
            job_result = wait_for_job_completion(job_id)
            if job_result:
                extracted_text = extract_text_from_blocks(job_result)
                page_numbers = sorted(extracted_text.keys())
                total_pages = len(page_numbers)
                for i in range(0, total_pages, chunks_page):
                    group = page_numbers[i:i + chunks_page]  # Get n pages at a time
                    group_text=[]
                    for page in group:
                        for b in extracted_text[page]:
                            if b['BlockType'] == 'LINE':
                                group_text.append(b['Text'])
                    pages_in_chunk.append(" ".join(group_text))
            return pages_in_chunk
    else:
        file_path = file_list[0]
        with open(file_path,"rb") as f:
            file_content=f.read()
        file_base64 = base64.b64encode(file_content).decode('utf-8')
        file_name= os.path.basename(file_path)

        # S3 File Upload Function Call
        output_s3_path, file_key = upload_file_to_s3(bucket_name, file_name, file_content)        
        suffix = shortuuid.ShortUUID().random(length=8)
        doc_id = f"{file_name}-{suffix}"
        job_id = extract_text_aws(textract, bucket_name, file_key)
        job_result = wait_for_job_completion(job_id)
        if job_result:
            extracted_text_blocks = extract_text_from_blocks(job_result)
            page_numbers = sorted(extracted_text_blocks.keys())
            total_pages = len(page_numbers)
            for i in range(0, total_pages, chunks_page):
                group = page_numbers[i:i + chunks_page]  # Get n pages at a time
                group_text=[]
                for page in group:
                    for b in extracted_text_blocks[page]:
                        if b['BlockType'] == 'LINE':
                            group_text.append(b['Text'])
                pages_in_chunk.append(" ".join(group_text))
        return pages_in_chunk
    
#print (aws_extraction(r"C:\Users\rsharma0\Pictures\Screenshots\A3_equipo_F51_Metalurgica de Medina.pdf","scanned_pdf"))

def tesseract_extraction(folder_path:str, file_type:str):
    images_bytes = []
    result=[]
    lang:str="eng"
    dpi:int=300
    image_format ="png"
    if file_type=="image":
        file_list=[]
        if os.path.isdir(folder_path):
            file_list=[os.path.join(folder_path,f) for f in os.listdir(folder_path) if os.path.isfile(os.path.join(folder_path,f))]
        else:
            file_list= [folder_path]
        for f in file_list:
            with open(f, "rb") as img_file:
                img = Image.open(io.BytesIO(img_file.read()))
                text = pytesseract.image_to_string(img,lang=lang)
                result.append(text)
            
    elif file_type == "scanned_pdf":
        file_list=[]
        if os.path.isdir(folder_path):
            file_list=[os.path.join(folder_path,f) for f in os.listdir(folder_path) if os.path.isfile(os.path.join(folder_path,f))]
        else:
            file_list= [folder_path]
        for pdf_file in file_list:    
            pages= convert_from_path(pdf_file,dpi=dpi)
            for img in pages:
                bytes_io = io.BytesIO()
                img.save(bytes_io,format=image_format)
                images_bytes.append(bytes_io)
                text = pytesseract.image_to_string(img,lang=lang)
                result.append(text)
    return result 

def python_extractor(folder_path: str, file_type:str):
    """
    Extracts text from images or scanned pdf present in a folder and returns chunked results.
    """
    images_bytes = []
    result=[]
    lang:str="eng"
    dpi:int=300
    image_format ="png"
    if file_type=="image":
        file_list=[]
        if os.path.isdir(folder_path):
            file_list=[os.path.join(folder_path,f) for f in os.listdir(folder_path) if os.path.isfile(os.path.join(folder_path,f))]
        else:
            file_list= [folder_path]
        for f in file_list:
            with open(f, "rb") as img_file:
                img = Image.open(io.BytesIO(img_file.read()))
                text = pytesseract.image_to_string(img,lang=lang)
                result.append(text)
            
    elif file_type == "scanned_pdf":
        file_list=[]
        if os.path.isdir(folder_path):
            file_list=[os.path.join(folder_path,f) for f in os.listdir(folder_path) if os.path.isfile(os.path.join(folder_path,f))]
        else:
            file_list= [folder_path]
        for pdf_file in file_list:    
            pages= convert_from_path(pdf_file,dpi=dpi)
            for img in pages:
                bytes_io = io.BytesIO()
                img.save(bytes_io,format=image_format)
                images_bytes.append(bytes_io)
                text = pytesseract.image_to_string(img,lang=lang)
                result.append(text)
    return result 
print(python_extractor(r"C:\Users\rsharma0\Pictures\Screenshots\Id.pdf","scanned_pdf"))

def redaction_text_with_service(extracted_text, lang="es"):
    """
    Modern redaction function using DocumentRedactionService.
    
    Args:
        extracted_text: List of text strings to redact
        lang: Language code for detection
        
    Returns:
        Tuple of (redacted_texts, entity_map)
    """
    from redaction_service import DocumentRedactionService
    
    service = DocumentRedactionService()
    redacted_texts, entity_map = service.redact_text_list(extracted_text, language=lang)
    
    logger.debug("Redaction completed", extra={
        "original_count": len(extracted_text),
        "redacted_count": len(redacted_texts),
        "pii_entities_found": len(entity_map)
    })
    
    return redacted_texts, entity_map

# Legacy function for backward compatibility
def readaction_text(extracted_text,lang="es"):
    """Legacy redaction function - consider using redaction_text_with_service instead"""
    redaction_engine, aigw_client, redactor = get_ai_client(logger)
    for text in extracted_text:
        redacted_text, entity_map = redaction_engine.redact_text(text=text, custom_redactor=redactor, language=lang)
        # logger.debug("Redacted Text", extra={"redacted_text": redacted_text})
        redactor.entity_map = entity_map
        # logger.debug("Entity map", extra={"entity_map": entity_map})
        unmasked_summary_content = redactor.unmask_pii(redacted_text)
        # logger.debug("Unmasked Text", extra={"unmasked_summary_content": unmasked_summary_content})