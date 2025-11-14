import os
import time
from PIL import Image
import random
from typing import List
from pdfminer.high_level import extract_text
from pdfminer.pdfpage import PDFPage
from crewai.tools import tool

def debug_detect(path):
    print("---- DEBUG DETECT START ----")
    print("path:", path)
    print("exists:", os.path.exists(path))
    print("isfile:", os.path.isfile(path), "isdir:", os.path.isdir(path))
    if os.path.isdir(path):
        try:
            items = [os.path.join(path, f) for f in os.listdir(path)]
            print("dir items:", items)
        except Exception as e:
            print("error listing dir:", e)
            print("---- DEBUG DETECT END ----")

def wait_for_path(path: str, expect: str = "dir", timeout: float = 6.0, interval: float = 0.5) -> bool:
    """
    Polls for a path to appear.
    expect: "dir" or "file"
    timeout: max seconds to wait
    interval: seconds between checks
    Returns True if the expected thing exists within timeout, else False.
    """
    deadline = time.time() + timeout
    attempt = 1
    while time.time() < deadline:
        is_here = os.path.isdir(path) if expect == "dir" else os.path.isfile(path)
        print(f"[wait_for_path] attempt={attempt} expect={expect} exists={is_here} path={path}")
        if is_here:
            return True
        time.sleep(interval)
        attempt += 1
    return False

@tool("detect_document_type", result_as_answer=True)
def detect_document_type(folder_path: str) -> str:
    """
    Detects the type of documents in a folder or single file and returns ONE of:
    "image", "pdf_readable", "pdf_scanned", "empty_pdf",
    "invalid_pdf", "invalid_image", "unsupported_format",
    "invalid_document_formats", "multiple_document_formats"
    Prints a short audit trail while processing.
    """
    sample_pages = 5
    # debug_detect(folder_path)

    if not wait_for_path(folder_path, expect="dir", timeout=20.0, interval=2.0):
        print("[detect] Path still not available after retries:", folder_path)
        return "invalid_document_formats"

    def p(*args):
        print("[detect_document_type]", *args)

    results: List[str] = []

    # ---------- Build file list ----------
    try:
        if os.path.isdir(folder_path):
            try:
                file_list = [os.path.join(folder_path, f) for f in os.listdir(folder_path)]
                if not file_list:
                    p("Folder is empty:", folder_path)
            except PermissionError as e:
                p("Permission denied listing folder:", folder_path, "|", e)
                return "invalid_document_formats"
        elif os.path.isfile(folder_path):
            file_list = [folder_path]
        else:
            p("Path does not exist or is not accessible:", folder_path)
            return "invalid_document_formats"
    except Exception as e:
        p("Unexpected error resolving path:", folder_path, "|", e)
        return "invalid_document_formats"

    # ---------- Iterate files ----------
    for file_path in file_list:
        try:
            ext = os.path.splitext(file_path)[1].lower()
        except Exception as e:
            p("Failed to read extension for:", file_path, "|", e)
            results.append("invalid_document_formats")
            continue

        # ----- Images -----
        if ext in (".jpg", ".jpeg", ".png"):
            p("Checking image:", file_path)
            try:
                # verify() checks structure without decoding all pixels
                with Image.open(file_path) as im:
                    im.verify()
                results.append("image")
                p("  ✓ valid image")
            except FileNotFoundError:
                p("  ✗ image not found")
                results.append("invalid_image")
            except PermissionError as e:
                p("  ✗ permission denied:", e)
                results.append("invalid_image")
            except Exception as e:
                p("  ✗ invalid/corrupt image:", e)
                results.append("invalid_image")
            continue

        # ----- PDFs -----
        if ext == ".pdf":
            p("Checking PDF:", file_path)
            try:
                with open(file_path, "rb") as f:
                    try:
                        total_pages = sum(1 for _ in PDFPage.get_pages(f))
                    except Exception as e:
                        p("  ✗ failed to enumerate pages:", e)
                        results.append("invalid_pdf")
                        continue

                if total_pages == 0:
                    p("  ✗ empty PDF (0 pages)")
                    results.append("empty_pdf")
                    continue

                pages_to_check = min(sample_pages, total_pages)
                try:
                    sample_indices = sorted(random.sample(range(total_pages), pages_to_check))
                except ValueError as e:
                    # happens if total_pages < pages_to_check but we already min()'d; safeguard anyway
                    p("  ✗ sampling error:", e)
                    sample_indices = list(range(pages_to_check))

                text_page_count = 0
                for idx in sample_indices:
                    try:
                        text = extract_text(file_path, page_numbers=[idx])
                        if text and text.strip():
                            text_page_count += 1
                    except Exception as e:
                        p(f"  ! text extraction failed on page {idx+1}:", e)
                        # don’t fail the whole file; just treat as no text for that page

                if text_page_count > (len(sample_indices) / 2):
                    results.append("pdf_readable")
                    p(f"  ✓ readable PDF ({text_page_count}/{len(sample_indices)} pages had text)")
                else:
                    results.append("pdf_scanned")
                    p(f"  ✓ scanned PDF ({text_page_count}/{len(sample_indices)} pages had text)")

            except FileNotFoundError:
                p("  ✗ PDF not found")
                results.append("invalid_pdf")
            except PermissionError as e:
                p("  ✗ permission denied:", e)
                results.append("invalid_pdf")
            except Exception as e:
                p("  ✗ unexpected PDF error:", e)
                results.append("invalid_pdf")
            continue

        # ----- Unknown types -----
        p("Unsupported file type:", file_path, f"(ext='{ext}')")
        results.append("unsupported_format")

    # ---------- Summarize ----------
    if not results:
        p("No files classified; returning 'invalid_document_formats'")
        return "invalid_document_formats"

    unique = set(results)
    if len(unique) == 1:
        final_label = unique.pop()
        p("Final classification:", final_label)
        return final_label
    else:
        p("Multiple categories observed:", unique, "-> returning 'multiple_document_formats'")
        return "multiple_document_formats" 

# @tool("detect_document_type")
# def detect_document_type(folder_path: str):
#     """
#     Detects the type of documents present in a folder, classifies them and return one of image, pdf_readable, pdf_scanned, multiple_document_formats and invalid_pdf
#     """
#     try:
#         sample_pages = 5
#         results =[]
#         file_list = []
#         if os.path.isdir(folder_path):
#             file_list = [os.path.join(folder_path, f) for f in os.listdir(folder_path)
#                         if os.path.isfile(os.path.join(folder_path, f))]
#         else:
#             file_list = [folder_path]

#         for file_path in file_list:
#             ext = os.path.splitext(file_path)[1].lower()
#             print("extension---->", ext)
#             if ext in [".jpg", ".jpeg", ".png"]:
#                 print("Files format in request directory are image")
#                 try:
#                     Image.open(file_path)
#                     results.append("image")
#                 except:
#                     results.append("invalid_image")
#                 continue

#             if ext == ".pdf":
#                 print("Files format in request directory is pdf")
#                 try:
#                     # Count total pages
#                     with open(file_path, "rb") as f:
#                         total_pages = sum(1 for _ in PDFPage.get_pages(f))

#                     if total_pages == 0:
#                         results.append("empty_pdf")
#                         continue

#                     sample_pages_to_check = min(sample_pages, total_pages)
#                     sample_indices = sorted(random.sample(range(total_pages), sample_pages_to_check))

#                     text_page_count = 0
#                     for idx in sample_indices:
#                         text = extract_text(file_path, page_numbers=[idx])
#                         if text and text.strip():
#                             text_page_count += 1

#                     results.append("pdf_readable") if text_page_count >= (len(sample_indices) / 2) else results.append("pdf_scanned")
#                 except:
#                     results.append("invalid_pdf")
#                 continue

#             results.append("multiple_document_formats")
#     except Exception as e:
#         print(str(e))
#         results.append("invalid_document_formats")

#     unique_categories = set(results)
#     return unique_categories.pop() if len(unique_categories) == 1 else "multiple_document_formats"
