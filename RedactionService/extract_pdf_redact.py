import os
import ssl
import time
import pdfplumber
from dotenv import load_dotenv
load_dotenv()
from RedactionService.azure_redact import redact_pii_with_requests, getTokenForRedaction
from azure.ai.textanalytics import PiiEntityCategory

# Your existing functions remain here...
def extract_and_redact_pdf_text(pdf_path):
    """
    Extract text from PDF and apply PII redaction with chunking for large documents
    """
    tenant_id = os.environ.get("TENANT_ID")
    client_id = os.environ.get("CLIENT_ID")
    client_secret = os.environ.get("CLIENT_SECRET")
    proxy_url = os.environ.get("PROXY_URL_FULL")
    azure_endpoint = os.environ.get("REDACT_AZURE_ENDPOINT", "https://lang-rpa-blueprism-weu-nonprod.cognitiveservices.azure.com")
    token = getTokenForRedaction()
    ssl_cert_path = os.environ.get("SSL_CERT_PATH")
    
    try:
        with pdfplumber.open(pdf_path) as pdf:
            # Extract text from each page
            all_text = ""
            for page in pdf.pages:
                page_text = page.extract_text() or ""
                all_text += page_text + "\n"
            
            # If no text was extracted, return empty string
            if not all_text.strip():
                return "No text could be extracted from the PDF.", {}
            
            # Redact the extracted text
            if token and azure_endpoint:
                try:
                    # Use our enhanced redaction function with chunking support
                    redacted_text, entities, mapping = redact_pii_with_requests(
                        text=all_text,
                        endpoint=azure_endpoint,
                        token=token,
                        ssl_cert_path=ssl_cert_path,
                        proxy_url=proxy_url,
                        return_entities=True,
                        return_mapping=True,
                        pii_categories=[
    PiiEntityCategory.PERSON,
    PiiEntityCategory.PHONE_NUMBER,
    PiiEntityCategory.EMAIL,
    PiiEntityCategory.ADDRESS,
    PiiEntityCategory.ORGANIZATION,
    PiiEntityCategory.DATE,
    PiiEntityCategory.AGE,
    # PiiEntityCategory.BANK_ACCOUNT_NUMBER,
    PiiEntityCategory.CREDIT_CARD_NUMBER,
    PiiEntityCategory.US_SOCIAL_SECURITY_NUMBER,
    # PiiEntityCategory.PASSPORT_NUMBER,
    PiiEntityCategory.IP_ADDRESS,
    # PiiEntityCategory.TAX_ID,
    # PiiEntityCategory.DRIVER_LICENSE_NUMBER,
],
                        domain_filter="us_pii,eu_gdpr,uk,australia,canada"
                    )
                    
                    print("\nDetected Entities:")
                    for entity in entities:
                        print(f"- {entity['category']}: {entity['text']} (confidence: {entity['confidence']:.2f})")
                    
                    return redacted_text, mapping
                    
                except ValueError as e:
                    # Handle document too large errors
                    if "Document too large" in str(e):
                        print(f"Warning: {str(e)}")
                        print("Attempting fallback processing with smaller chunks...")
                        
                        # Implement a page-by-page approach
                        combined_redacted_text = ""
                        combined_mapping = {}
                        
                        # Process each page separately
                        for i, page in enumerate(pdf.pages):
                            page_text = page.extract_text() or ""
                            if not page_text.strip():
                                continue
                                
                            print(f"Processing page {i+1}/{len(pdf.pages)}")
                            
                            try:
                                page_redacted, page_mapping = redact_pii_with_requests(
                                    text=page_text,
                                    endpoint=azure_endpoint,
                                    token=token,
                                    ssl_cert_path=ssl_cert_path,
                                    proxy_url=proxy_url,
                                    return_mapping=True,
                                    pii_categories=[
    PiiEntityCategory.PERSON,
    PiiEntityCategory.PHONE_NUMBER,
    PiiEntityCategory.EMAIL,
    PiiEntityCategory.ADDRESS,
    PiiEntityCategory.ORGANIZATION,
    PiiEntityCategory.DATE,
    PiiEntityCategory.AGE,
    # PiiEntityCategory.BANK_ACCOUNT_NUMBER,
    PiiEntityCategory.CREDIT_CARD_NUMBER,
    PiiEntityCategory.US_SOCIAL_SECURITY_NUMBER,
    # PiiEntityCategory.PASSPORT_NUMBER,
    PiiEntityCategory.IP_ADDRESS,
    # PiiEntityCategory.TAX_ID,
    # PiiEntityCategory.DRIVER_LICENSE_NUMBER,
],
                                    domain_filter="us_pii,eu_gdpr,uk,australia,canada"
                                )
                                
                                combined_redacted_text += page_redacted + "\n"
                                combined_mapping.update(page_mapping)
                                
                            except Exception as page_e:
                                print(f"Error processing page {i+1}: {str(page_e)}")
                                combined_redacted_text += page_text + "\n"
                        
                        return combined_redacted_text, combined_mapping
                
                except Exception as e:
                    print(f"Error in redaction: {str(e)}")
                    return all_text, {}
                    
            else:
                # If no token or endpoint, return the text without redaction
                print("Warning: No Azure credentials provided for redaction. Returning unredacted text.")
                return all_text, {}
                
    except Exception as e:
        print(f"Error in PDF extraction or redaction: {str(e)}")
        return f"Error processing PDF: {str(e)}", {}