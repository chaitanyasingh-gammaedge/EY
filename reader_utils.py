import os, shortuuid
from typing import List, Dict, Generator

from pathlib import Path

# from aws_lambda_powertools import Logger

from PyPDF2 import PdfReader

import tiktoken

import requests
import logging

from core.utils.pythonic_utils import ceil_div

from core.utils.word_utils import FilePageCountExceedError, extract_text_from_docx
from core.utils.pdf_text_extraction_utils import extract_text_from_pdf
logger=logging.getLogger("Olympus")
logger.setLevel(logging.DEBUG)
# logger = Logger()

PAGE_COUNT_LIMIT = int(os.environ["Page_Count_Limit"])

logger.info("TIKTOKEN_CACHE_DIR bpe file exists?", extra={"status": os.path.exists(os.path.join(os.environ["TIKTOKEN_CACHE_DIR"], "9b5ad71b2ce5302211f9c61530b329a4922fc6a4"))})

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
        logger.exception("Unexpected exception while loading encoder", stack_info=True)
        raise Exception("It seems there was an issue loading the file. Please try again later. If the problem persists, feel free to reach out for assistance!")

class PDFParseError(Exception):
    """
    PDF Parsing Error
    """
    def __init__(self, err_msg):
        super().__init__(err_msg)
    pass

class DocxParseError(Exception):
    """
    PDF Parsing Error
    """
    def __init__(self, err_msg):
        super().__init__(err_msg)
    pass

class PPTXParseError(Exception):
    """
    PDF Parsing Error
    """
    def __init__(self, err_msg):
        super().__init__(err_msg)
    pass

class TxtParseError(Exception):
    """
    TXT Parsing Error
    """
    def __init__(self, err_msg):
        super().__init__(err_msg)
    pass

class FileExtractor:
    def __init__(self, file_path: str):
        self.file_path = file_path
        self.file_name = Path(self.file_path).stem
        self.file_ext = Path(self.file_path).suffix
        self.user_id : str = ""
        self.key : str = ""
        self.document_id : str = ""
        logger.info(f"FileExtractor: {self.file_name}, {self.file_ext}")

    def extract_file(self, textract_client=None):
        if self.file_ext.lower() == '.docx':
            try:
                extract_contents = self.extract_word(self.file_path)
                return extract_contents
            except Exception as e:
                if str(e).isdigit():
                    logger.debug("page count limit exceeded trigger", extra={"actual_page_count": int(str(e))})
                    raise Exception(f"Uh-oh! The file you uploaded has exceeded the maximum page limit of {PAGE_COUNT_LIMIT} pages. Please reduce the number of pages and try again!")
                # raise Exception('Cannot parse Word file. Please check the format of file or its contents.')
                else:
                    raise Exception(f"Oops! It looks like the file you uploaded is not readable/might have exceeded the {PAGE_COUNT_LIMIT} limit. Please check the file and try again!")

            
        elif self.file_ext.lower() =='.pdf':
            try:
                extract_contents = self.extract_pdf(self.file_path)
                return extract_contents
            except Exception as e:
                if str(e).isdigit():
                    logger.debug("page count limit exceeded trigger", extra={"actual_page_count": int(str(e))})
                    raise Exception(f"Uh-oh! The file you uploaded has exceeded the maximum page limit of {PAGE_COUNT_LIMIT} pages. Please reduce the number of pages and try again!")
                else:
                    raise Exception(f"Oops! It looks like the file you uploaded is either password-protected/not readable/might have exceeded the {PAGE_COUNT_LIMIT} limit. Please check the file and try again!")
        
        elif self.file_ext.lower() =='.pptx':
            try:
                extract_contents = self.extract_pptx(self.file_path)
                return extract_contents
            except Exception as e:
                if str(e).isdigit():
                    logger.debug("page count limit exceeded trigger", extra={"actual_page_count": int(str(e))})
                    raise Exception(f"Uh-oh! The file you uploaded has exceeded the maximum page limit of {PAGE_COUNT_LIMIT} pages. Please reduce the number of pages and try again!")
                else:
                    raise Exception(f"Oops! It looks like the file you uploaded is either password-protected/not readable/might have exceeded the {PAGE_COUNT_LIMIT} limit. Please check the file and try again!")
        
        elif self.file_ext.lower() =='.txt':
            try:
                extract_contents = self.extract_txt(self.file_path)
                return extract_contents
            except Exception as e:
                # if str(e).isdigit():
                #     logger.debug("page count limit exceeded trigger", extra={"actual_page_count": int(str(e))})
                #     raise Exception(f"Uh-oh! The file you uploaded has exceeded the maximum page limit of {PAGE_COUNT_LIMIT} pages. Please reduce the number of pages and try again!")
                # else:
                raise Exception(f"Oops! It looks like the file you uploaded is either password-protected/not readable/might have exceeded the {PAGE_COUNT_LIMIT} limit. Please check the file and try again!")
        
        elif self.file_ext.lower() in [".jpg", ".jpeg", ".png"]:
            try:
                extract_contents = self.extract_image(self.file_path, textract_client)
                # pages = extract_contents.get('pages', [])[0]
                # lines = pages.get('lines')
                # markdown_lines = '\n'.join(lines)
                return extract_contents
            except Exception as e:
                raise Exception(f"Oops! It looks like the Image you uploaded is not readable or caused an error. \n {str(e)}.")
        
        else:
            raise Exception('Currently, we do not support this file format!')
    
    def extract_word(self, file_path):
        try:
            return extract_text_from_docx(file_path)
        except Exception as e:
            logger.exception("Unexpected exception when parsing Word file", stack_info=True)
            raise DocxParseError("Oops! It looks like the Word file you uploaded is not readable. Please check the file and try again!")

    def extract_pdf(self, file_path: str):
        page_list = []
        try:
            # with open(file_path, 'rb') as pdf_file:
            #     pdf_reader = PdfReader(pdf_file)
            #     total_count = len(pdf_reader.pages)
            #     if total_count > PAGE_COUNT_LIMIT:
            #         raise FilePageCountExceedError(f"{total_count}")
            #     for i, page in enumerate(pdf_reader.pages):
            #         page_list.append({'page_number': i+1,
            #                         'text': page.extract_text(),
            #                         'total_count': total_count})
            # return total_count, page_list
            total_pages, output = extract_text_from_pdf(file_path, self.user_id, self.key, self.document_id)
            logger.info(f"Total pages extracted from pdf: {total_pages} and content: {output}")
            return total_pages, output
        except Exception as e:
            logger.exception("Unexpected exception when parsing pdf file", stack_info=True)
            raise PDFParseError("Oops! It looks like the PDF you uploaded is either password-protected or not readable. Please check the file and try again!")

    def extract_pptx_old(self, file_path: str):
        pptx_list = []
        from pptx import Presentation
        try:
            prs = Presentation(file_path)
            total_count = len(prs.slides)
            if total_count > PAGE_COUNT_LIMIT:
                raise FilePageCountExceedError(f"{total_count}")
            for i, slide in enumerate(prs.slides, 1):
                text = ""
                # Extract text from shapes
                for shape in slide.shapes:
                    # Text extraction
                    if shape.has_text_frame:
                        text += shape.text.strip()
                    # Table extraction
                    if shape.has_table:
                        table_data = []
                        for row in shape.table.rows:
                            row_data = []
                            for cell in row.cells:
                                row_data.append(cell.text)
                            table_data.append(row_data)
                        text+="Table: "+str(table_data)  
                pptx_list.append({'page_number': i+1,
                                'text': text,
                                'total_count': total_count})
            return total_count, pptx_list
        except Exception as e:
            logger.exception("Unexpected exception when parsing pptx file", stack_info=True)
            raise PPTXParseError("Oops! It looks like the pptx file you uploaded is either password-protected or not readable. Please check the file and try again!")

    def extract_pptx(self,file_path:str): 
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE
        logger.info("inside extract_pptx_file",stack_info=True)

        try:        
            presentation= Presentation(file_path)            
            page_count=len(presentation.slides)
            logger.info(f"page_count of pptx file: {page_count}")
            if page_count > PAGE_COUNT_LIMIT:
                raise FilePageCountExceedError(f"{page_count}")
            slides_content=[]

            def handle_shapes(shape,output,slide_number):
                if shape.has_text_frame:                    
                    for para in shape.text_frame.paragraphs:
                        text=para.text.strip()
                        if text:
                            output.append(text)

                elif shape.shape_type == MSO_SHAPE_TYPE.TABLE:
                    for row in shape.table.rows:
                        row_text=[cell.text.strip() for cell in row.cells]
                        output.append(" | ".join(row_text))

                elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    image=shape.image
                    ext=image.ext
                    image_name= f"slide_{slide_number}_image_{len(output)}.{ext}"
                    # image_path=os.path.join("images_extracted",image_name)
                    # with open(image_path,"wb") as f:
                    #     f.write(image.blob)
                    output.append(f"<image:{image_name}>")

                elif shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                    for sub_shape in shape.shapes:
                        handle_shapes(sub_shape,output,slide_number)
            

            for idx,slide in enumerate(presentation.slides, start=1):
                slide_text=[]
                for shape in sorted(slide.shapes, key=lambda s: (getattr(s,'top',0),getattr(s,'left',0))):

                    handle_shapes(shape=shape,output=slide_text,slide_number=idx)
                
                full_text="\n".join(slide_text).strip()
                slides_content.append({
                    'page_number': idx,
                    'text': full_text,
                })

            return page_count,slides_content
        
        except FileNotFoundError:
            error_msg=f"[ERROR] File not found: {file_path}"
            logger.exception(error_msg,stack_info=True)
            raise FileNotFoundError(error_msg) from e
        except ValueError as ve:
            error_msg=f"[ERROR] Possibly Password-Protected or Corrupted file. \n Details: {ve}"
            logger.exception(error_msg,stack_info=True)
            raise ValueError(error_msg) from e
        except Exception as e:
            error_msg=f"[ERROR] PPTX Extraction failed for file '{file_path}': {e} "
            logger.exception(error_msg,stack=True)
            raise Exception(error_msg) from e
        
    def extract_txt(self, file_path: str):
        try:
            #detect the encoding
            import charset_normalizer
            encoding_ = charset_normalizer.from_path(file_path).best()
            encoding = encoding_.encoding
            with open(file_path, 'r',encoding=encoding) as file:
                text = file.read()
                txt_list = [{'page_number': 1,
                                'text': text,
                                'total_count': 1}]
                return 1, txt_list #since there are no paging in txt files 
        
        except Exception as e:
            logger.exception("Unexpected exception when parsing txt file", stack_info=True)
            raise TxtParseError("Oops! It looks like the txt you uploaded is either password-protected or not readable. Please check the file and try again!")
        
    def extract_image(self, file_path, textract_client):
        try:
            with open(file_path, "rb") as image_file:
                image_bytes = image_file.read()
                file_name = Path(file_path).name
                file_ext = Path(file_path).suffix.lower()
                page_count = 1

                # mime_type = "image/jpeg" if file_ext in [".jpg", ".jpeg"] else "image/png"
                logger.info("Extracting text from AWS Textract", extra={"textract_client": textract_client})
                textract_data = textract_client.detect_document_text(Document={'Bytes': image_bytes})
                logger.info("Textract Data", extra={"textract_data": textract_data})
                extracted_text = "\n".join([block['Text'] for block in textract_data['Blocks'] if block['BlockType'] == 'LINE'])
                logger.info("Extracted Text", extra={"extracted_text": extracted_text})

                # files = {
                #     "file": (file_name, image_file, mime_type)
                # }

                # response = requests.post(
                #     "https://gi2phu4j6j.execute-api.eu-west-3.amazonaws.com/dev-paras-extraction/extract", files=files
                # )
                # response.raise_for_status()

                # response_ = {'page_number': 1,
                #                     'text': response.json().get('result', ""),
                #                     'total_count': 1}
                response_ = {'page_number': 1,
                                    'text': extracted_text,
                                    'total_count': 1}
                return page_count, [response_]
        except Exception as e:
            raise Exception(f"Image Extraction Failed: {str(e)}")
        

def document_chunking(pages: List, chunk_size: int, overlap: int, model: str = 'cl100k_base'):
    """
    Perform aggregate chunking across page-level text with citations.

    Parameters:
    - pages (list of tuples): Each tuple contains (page_number, page_text).
    - chunk_size (int): Total number of chunks to generate.
    - overlap (int): Number of overlapping tokens between consecutive chunks.

    Returns:
    - List of dictionaries with 'chunk_id', 'chunk_text', and 'citations'.
    """
    # Step 1: Concatenate all pages' text and track page boundaries.
    all_tokens = []
    page_references = []  # Keeps track of which page each word came from

    try:
        tokenizer = get_tokenizer(model=model)
    except Exception as e:
        raise Exception("It seems there was an issue loading the file. Please try again later. If the problem persists, feel free to reach out for assistance!")

    for page in pages:
        page_number = page['page_number']   
        page_text = page['text']
        # tokens = page_text.split(' ')
        tokens = tokenizer.encode(page_text)
        all_tokens.extend(tokens)
        page_references.extend([page_number] * len(tokens))  # Track word origins
    
    if len(all_tokens)==0:
      raise Exception('You have uploaded a blank document. Please check it!')
    total_tokens = len(all_tokens)
    # print(f"{total_tokens = }")
    chunks = []  # Store chunks with metadata
    start = 0
    
    # Step 2: Generate chunks with overlap and track page-level citations
    while start < total_tokens:
        chunk_id = shortuuid.uuid()
        end = min(start + chunk_size, total_tokens)  # Determine chunk boundary
        chunk_tokens = all_tokens[start:end]  # Get tokens for the current chunk
        chunk_text = tokenizer.decode(chunk_tokens)
        # print(f"{chunk_text = }")
        # Get unique page numbers (citations) for this chunk
        chunk_citations = sorted(set(page_references[start:end]))

        # Store the chunk with its metadata
        chunks.append({
            'chunk_id': chunk_id,
            'chunk_text': chunk_text,
            'citations': chunk_citations
        })

        # Update the starting index for the next chunk with overlap
        start = end if end==total_tokens else end - overlap

    logger.info("Successful Chunking of documents!")
    return chunks


# def ppt_chunking(pages: List, chunk_size: int, overlap: int, model: str = 'cl100k_base'):
#     """
#     Perform aggregate chunking across page-level text with citations.

#     Parameters:
#     - pages (list of tuples): Each tuple contains (page_number, page_text).
#     - chunk_size (int): Total number of chunks to generate.
#     - overlap (int): Number of overlapping tokens between consecutive chunks.

#     Returns:
#     - List of dictionaries with 'chunk_id', 'chunk_text', and 'citations'.
#     """
#     # Step 1: Concatenate all pages' text and track page boundaries.
#     all_tokens = []
#     slide_references = []  # Keeps track of which page each word came from

#     try:
#         tokenizer = get_tokenizer(model=model)
#     except Exception as e:
#         raise Exception("It seems there was an issue loading the file. Please try again later. If the problem persists, feel free to reach out for assistance!")

#     for slide in slides:
#         page_number = page['page_number']   
#         page_text = page['text']
#         # tokens = page_text.split(' ')
#         tokens = tokenizer.encode(page_text)
#         all_tokens.extend(tokens)
#         page_references.extend([page_number] * len(tokens))  # Track word origins
    
#     if len(all_tokens)==0:
#       raise Exception('You have uploaded a blank document. Please check it!')
#     total_tokens = len(all_tokens)
#     # print(f"{total_tokens = }")
#     chunks = []  # Store chunks with metadata
#     start = 0
    
#     # Step 2: Generate chunks with overlap and track page-level citations
#     while start < total_tokens:
#         chunk_id = shortuuid.uuid()
#         end = min(start + chunk_size, total_tokens)  # Determine chunk boundary
#         chunk_tokens = all_tokens[start:end]  # Get tokens for the current chunk
#         chunk_text = tokenizer.decode(chunk_tokens)
#         # print(f"{chunk_text = }")
#         # Get unique page numbers (citations) for this chunk
#         chunk_citations = sorted(set(page_references[start:end]))

#         # Store the chunk with its metadata
#         chunks.append({
#             'chunk_id': chunk_id,
#             'chunk_text': chunk_text,
#             'citations': chunk_citations
#         })

#         # Update the starting index for the next chunk with overlap
#         start = end if end==total_tokens else end - overlap

#     logger.info("Successful Chunking of documents!")
#     return chunks