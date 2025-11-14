
import os
from pdfminer.high_level import extract_text
from pdfminer.pdfpage import PDFPage
from crewai.tools import tool
from utils.util import get_ai_client
# from aws_lambda_powertools import Logger


@tool("pdf_extractor", result_as_answer=True)
def pdf_extractor(folder_path: str):
    """
    Extracts text from all PDFs in a folder and returns chunked results.
    """
    chunk_size = 1

    def p(*a): 
        print("[pdf_extractor]", *a)

    all_chunks = []

    if not os.path.isdir(folder_path):
        p("Not a directory or not found:", folder_path)
        return all_chunks

    for file_name in os.listdir(folder_path):
        if not file_name.lower().endswith(".pdf"):
            continue

        pdf_path = os.path.join(folder_path, file_name)
        p("Processing:", pdf_path)

        try:
            with open(pdf_path, "rb") as f:
                try:
                    total_pages = sum(1 for _ in PDFPage.get_pages(f))
                except Exception as e:
                    p("  ✗ failed to enumerate pages:", e)
                    continue

            if total_pages == 0:
                p("  ✗ empty PDF (0 pages)")
                continue
            entity_map_all = {}
            for start_page in range(0, total_pages, chunk_size):
                end_page = min(start_page + chunk_size, total_pages)

                try:
                    # Extract text for this chunk
                    chunk_text = extract_text(pdf_path, page_numbers=range(start_page, end_page))
                except Exception as e:
                    p(f"  ! text extraction failed for pages {start_page+1}-{end_page}:", e)
                    continue

                chunk_text = (chunk_text or "").strip()
                if chunk_text:
                    
                    logger = Logger()
                    entity_map = dict()
                    redaction_engine, redactor = get_ai_client(logger) 
                    redacted_text, entity_map = redaction_engine.redact_text(text=chunk_text, custom_redactor=redactor, language="fr")
                    redactor.entity_map = entity_map
                    # entity_map_all.update(entity_map)
                    for key, value in entity_map.items():
                        if key in entity_map_all:
                            if isinstance(entity_map_all[key], list):
                                entity_map_all[key].append(value)
                            else:
                                entity_map_all[key] = [entity_map_all[key], value]
                        else:
                            entity_map_all[key]=value
                    #list -- extraction list, entity map, redactor
                    all_chunks.append({start_page+1 : redacted_text})
                    p(f"  ✓ extracted pages {start_page+1}-{end_page}")
                else:
                    p(f"  • no text in pages {start_page+1}-{end_page}")

        except Exception as e:
            p("  ✗ unexpected file error:", e)

    p(f"Done. total chunks: {len(all_chunks)}")
    # return all_chunks
    output = {"all_chunks":all_chunks,
              "entity_maps":entity_map_all}
    # return [all_chunks, entity_map_all, redactor]
    return output


# @tool("pdf_extractor")
# def pdf_extractor(folder_path: str):
#     """
#     Extracts text from all PDFs in a folder and returns chunked results.
#     """
#     chunk_size: int = 1
#     all_chunks = []

#     for file_name in os.listdir(folder_path):
#         if file_name.lower().endswith(".pdf"):
#             pdf_path = os.path.join(folder_path, file_name)

#             with open(pdf_path, "rb") as f:
#                 total_pages = list(PDFPage.get_pages(f))
#                 num_pages = len(total_pages)

#             for start_page in range(0, num_pages, chunk_size):
#                 end_page = min(start_page + chunk_size, num_pages)
#                 chunk_text = ""
#                 pages_in_chunk = []

#                 for page_num in range(start_page, end_page):
#                     page_text = extract_text(pdf_path, page_numbers=[page_num])
#                     if page_text and page_text.strip():
#                         chunk_text += page_text.strip() + "\n\n"
#                         pages_in_chunk.append(page_num + 1)

#                 if chunk_text.strip():
#                     # all_chunks.append({
#                     #     "payslip_number": pages_in_chunk,
#                     #     "payslip_text": chunk_text.strip()
#                     # })
#                     all_chunks.append(chunk_text.strip())

#     return all_chunks
