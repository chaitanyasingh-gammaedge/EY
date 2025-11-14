import re
from typing import List, Generator
import unicodedata
import regex

TA_TEXT_LIMIT = 5000
TA_DOC_LIMIT = 5

class Constants:
    PII_CATEGORIES = ["PhoneNumber", "Person", "InternationalBankingAccountNumber",
                  "IPAddress", "DateTime", "EUSocialSecurityNumber", "FRSocialSecurityNumber",
                  "ESSocialSecurityNumber", "CHSocialSecurityNumber", "USSocialSecurityNumber",
                  "UKDriversLicenseNumber", "UKNationalInsuranceNumber", "UKNationalHealthNumber",
                  "USUKPassportNumber", "USBankAccountNumber", "INPermanentAccount",
                  "INUniqueIdentificationNumber", "URL", "Email", "CreditCardNumber"]

class Azure2AWSMapper:
    def transform(azure_entity: str):
        map_az_entity_type2aws= {
            'Person': 'NAME',
            'PhoneNumber': 'PHONE',
            'Address': 'ADDRESS',
            'Email': 'EMAIL',
            'URL': 'URL',
            'IPAddress': 'IP_ADDRESS',
            'CreditCardNumber': "CREDIT_DEBIT_NUMBER",
            'DateTime': 'DATE_TIME',
            'InternationalBankingAccountNumber': 'INTERNATIONAL_BANK_ACCOUNT_NUMBER',
            }
        if azure_entity in map_az_entity_type2aws.keys():
            return map_az_entity_type2aws[azure_entity]
        elif 'BankAccountNumber' in azure_entity:
            return 'BANK_ACCOUNT_NUMBER'
        elif 'BankAccountNumber' in azure_entity:
            return 'BANK_ACCOUNT_NUMBER'
        elif 'PassportNumber' in azure_entity:
            return 'PASSPORT_NUMBER'
        elif 'DriversLicenseNumber' in azure_entity:
            return 'DRIVER_ID'
        elif 'SocialSecurityNumber' in azure_entity:
            return 'SSN'
        else:
            return azure_entity

class PythonStringInfo:
    def Split(text: str):
        return regex.findall(r'\X', text)
    
    def LengthInTextElements(text: str):
        return len(list(unicodedata.normalize('NFC', text)))
    

def azure_ta_chunker(document: str, max_size: int) -> Generator:
    """
    Handles chunking of LenghtInTextElements(single text instance) > 5k elements
    Returns list of strings no larger then accepted redaction service limit per chunk.
    """
    segments = []
    current_segment = ""

    document = re.sub(r'[ \n]+', '\n', document.strip())
    paragraphs = [p.strip() for p in document.split('\n') if p.strip()]

    for p in paragraphs:
        if PythonStringInfo.LengthInTextElements(p) + PythonStringInfo.LengthInTextElements(current_segment) + 1 <= max_size:
            current_segment += " " + p if current_segment else p
        else:
            segments.append(current_segment)
            current_segment = p 

    if current_segment:
        segments.append(current_segment)

    return segments

def azure_ta_docs_chunker(documents: List, max_size: int) -> Generator:
    """
    Handles chunking of multiple text/document instances.
    Returns list of string no larger then accepted redaction service limit per chunk.
    """
    all_segments = []

    for document in documents:
        all_segments.extend(azure_ta_chunker(document=document, max_size=max_size))

    return all_segments