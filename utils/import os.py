#import os
from PIL import Image
import random
import io
import tiktoken
import shortuuid
from pdfminer.high_level import extract_text
from pdfminer.pdfpage import PDFPage
from pdf2image import convert_from_path
import pytesseract
import os

# from crewai.tools import tool

# @tool
# def detect_file_category(file_path: str,sample_pages=5) -> str:
#     """
#     Detect whether the input file is:
#     - 'pdf' (text-based PDF)
#     - 'scanned_pdf' (PDF with images only)
#     - 'image' (jpg, png)
#     """
#     ext = os.path.splitext(file_path)[1].lower()
#     if ext in [".jpg", ".jpeg", ".png"]:
#         try:
#             Image.open(file_path)
#             return "image"
#         except Exception:
#             return "unknown (invalid image)"

#     if ext == ".pdf":
#         try:
#             reader = PdfReader(file_path)
#             total_pages= len(reader.pages)
#             if total_pages ==0:
#                 return "unknown (empty pdf)"
#             sample_pages = min(sample_pages, total_pages)
#             # Randomly spread sample pages across the PDF
#             sample_indices = sorted(random.sample(range(total_pages), sample_pages))

#             text_page_count = 0
#             for idx in sample_indices:
#                 text = reader.pages[idx].extract_text()
#                 if text and text.strip():
#                     text_page_count += 1

#             # if total_pages==1 and text_page_count >= (len(sample_indices) / 2):
#             #     return "Single Page pdf"
#             # Majority rule: more than half of sampled pages contain text
#             return "pdf" if text_page_count >= (len(sample_indices) / 2) else "Scanned pdf" 
#         except Exception:
#             return "invalid_pdf"

#     return "unknown (unsupported format)"

# print(detect_file_category(r"C:\Users\rsharma0\Pictures\Screenshots\id.pdf"))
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


#print(detect_file_category(r"C:\Users\rsharma0\Documents\FIles_Detect\Image"))
#pdf- actual
# return extraction/output type[]
# extraction type *page*/paragraph-pymupdf
# chunk size=1
#tiktokne based
def get_tokenizer(model: str):
    """
    Parameters:
    - model: Encoding model name
    """
    try:
        tokenizer = tiktoken.get_encoding(model)
        return tokenizer
    except ValueError as v1:
        try:
            tokenizer = tiktoken.encoding_for_model(model)
            return tokenizer
        except ValueError as v2:
            raise Exception(str(v1))
    except Exception as e:
        #logger.exception("Unexpected exception while loading encoder", stack_info=True)
        raise Exception("It seems there was an issue loading the file. Please try again later. If the problem persists, feel free to reach out for assistance!")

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
                pages_in_chunk.append(page_num + 1)  # 1-based page index

        if chunk_text.strip():
            all_chunks.append({
                "pages": pages_in_chunk,        # list of pages included
                "chunk_index": len(all_chunks), # chunk number
                "text": chunk_text.strip()      # combined text
            })

    return all_chunks 
    # if not chunk_type=="normal":
        # token =encoding.encode(page_text)
        # all_tokens.extend(token)
        # page_references.extend([page_num] * len(token))  # Track word origins

        # if len(all_tokens)==0:
        #     raise Exception('You have uploaded a blank document. Please check it!')
        # total_tokens = len(all_tokens)
        # # print(f"{total_tokens = }")
        # chunks = []  # Store chunks with metadata
        # start = 0

        # # Step 2: Generate chunks with overlap and track page-level citations
        # while start < total_tokens:
        #     chunk_id = shortuuid.uuid()
        #     end = min(start + chunk_size, total_tokens)  # Determine chunk boundary
        #     chunk_tokens = all_tokens[start:end]  # Get tokens for the current chunk
        #     chunk_text = encoding.decode(chunk_tokens)
        #     # print(f"{chunk_text = }")
        #     # Get unique page numbers (citations) for this chunk
        #     chunk_citations = sorted(set(page_references[start:end]))

        #     # Store the chunk with its metadata
        #     chunks.append({
        #         'chunk_id': chunk_id,
        #         'chunk_text': chunk_text,
        #         'citations': chunk_citations
        #     })

        #     # Update the starting index for the next chunk with overlap
        #     start = end if end==total_tokens else end - overlap
        # return chunks

#print(pdf_extraction_chunks("gpt-4o-mini",r"C:\Users\rsharma0\Pictures\Screenshots\BRD_CPA_DSN_Module 3.1_V1.9.pdf",chunk_size=3))

#upload S3 
#start extraction
#retunr job id, file_key, bucket_name
# def aws_extraction_tool(,,):


#scanned pdf and image-img_bytes[]
# def pre_processor(file_path,file_type,dpi=300,image_format="png"):

#     images_bytes = []
#     if file_type=="image":
#         if os.path.isdir(file_path):
#             # All images in directory
#             for file_name in os.listdir(file_path):
#                 full_path = os.path.join(file_path, file_name)
#                 if os.path.isfile(full_path):
#                     with open(full_path, "rb") as img_file:
#                         images_bytes.append(io.BytesIO(img_file.read()))
#         else:
#             # Single image file
#             with open(file_path, "rb") as img_file:
#                 images_bytes.append(io.BytesIO(img_file.read()))
#     elif file_type == "pdf":
#         pages= convert_from_path(file_path,dpi=dpi)
#         for img in pages:
#             bytes_io = io.BytesIO()
#             img.save(bytes_io,format=image_format)
#             images_bytes.append(bytes_io)
#     return images_bytes 

# print(pre_processor(r"C:\Users\rsharma0\Documents\FIles_Detect\ScannedPDF\BAT_documentazione_assunzione_Bianco_Emma_07012025_signed(1).pdf","pdf"))
#img/scanned pdf
#aws text, opencv/tesract,azure di
# list of img
# return extraction/output type[]
# extraction type *page*/paragraph
# chunk size=1

def tesseract_extraction(file_path:str, file_type:str):
    images_bytes = []
    result=[]
    lang:str="eng"
    dpi:int=300
    image_format ="png"
    if file_type=="image":
        file_list=[]
        if os.path.isdir(file_path):
            file_list=[os.path.join(file_path,f) for f in os.listdir(file_path) if os.path.isfile(os.path.join(file_path,f))]
        else:
            file_list= [file_path]
        for f in file_list:
            with open(f, "rb") as img_file:
                images_bytes.append(io.BytesIO(img_file.read()))
                img = Image.open(io.BytesIO(images_bytes.getvalue()))
                text = pytesseract.image_to_string(img,lang=lang)
                result.append(text)
            
    elif file_type == "scanned_pdf":
        file_list=[]
        if os.path.isdir(file_path):
            file_list=[os.path.join(file_path,f) for f in os.listdir(file_path) if os.path.isfile(os.path.join(file_path,f))]
        else:
            file_list= [file_path]
        for pdf_file in file_list:    
            pages= convert_from_path(pdf_file,dpi=dpi)
            for img in pages:
                bytes_io = io.BytesIO()
                img.save(bytes_io,format=image_format)
                images_bytes.append(bytes_io)
                text = pytesseract.image_to_string(img,lang=lang)
                result.append(text)
    return result 

print (tesseract_extraction(r"C:\Users\rsharma0\Documents\FIles_Detect\ScannedPDF\BAT_documentazione_assunzione_Bianco_Emma_07012025_signed(1).pdf","scanned_pdf"))