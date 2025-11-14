import os
import re
from typing import List, Generator
import unicodedata
import regex
import boto3
import logging
# from aws_lambda_powertools import Logger

# from core.utils.refresh_tokens_utils import get_Azure_token_secret
from azure.core.credentials import TokenCredential, AccessToken

from azure.ai.textanalytics import TextAnalyticsClient


TA_TEXT_LIMIT = 5000
TA_DOC_LIMIT = 5
# AZURE_TOKEN_ARN = os.environ["AZURE_TOKEN_ARN"]
logger=logging.getLogger("Olympus")
logger.setLevel(logging.DEBUG)


class CachedTokenCredential(TokenCredential):
    def __init__(self, token, expiry):
        self.token = AccessToken(token, expiry)
        self.expiry = expiry

    def get_token(self, *scopes, **kwargs):
        return self.token

# def get_cached_token_credential(secret_arn=AZURE_TOKEN_ARN, secrets_manager=boto3.client("secretsmanager")):
#     token_info = get_Azure_token_secret(secret_arn=secret_arn,
#                                         secrets_manager=secrets_manager)
#     # token = item["auth_token"]
#     token = token_info[0]
#     # expires_on = int(item["expires_on"])
#     expires_on = float(token_info[1])
#     cache_token = CachedTokenCredential(token=token, expiry=expires_on)

#     return cache_token

# def get_text_analytics_client(secret_arn, endpoint):
#     credential = get_cached_token_credential(secret_arn=secret_arn)
#     logger.info("Created Cache token", extra={"token_expires_on": credential.expiry})
#     return TextAnalyticsClient(endpoint, credential=credential)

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

    # document = re.sub(r'[ \n]+', '\n', document.strip()
    document = re.sub(r' +', ' ', document)

    # paragraphs = [p.strip() for p in document.split('\n') if p.strip()]
    paragraphs = document.split('\n')

    for p in paragraphs:
        if PythonStringInfo.LengthInTextElements(p) + PythonStringInfo.LengthInTextElements(current_segment) + 1 <= max_size:
            current_segment += "\n" + p if current_segment else p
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

def azure_ta_json_chunker(document: str, max_size: int) -> Generator:
    segments = []
    current_segment = ""

    # document = re.sub(r'[ \n]+', '\n', document.strip()
    paragraphs = re.split(r'(\s+)', document)

    # paragraphs = [p.strip() for p in document.split('\n') if p.strip()]
    #paragraphs = document.split('\n')

    for p in paragraphs:
        if PythonStringInfo.LengthInTextElements(p) + PythonStringInfo.LengthInTextElements(current_segment) <= max_size:
            current_segment += p 
        else:
            if current_segment:
                segments.append(current_segment)
            current_segment = p 

    if current_segment:
        segments.append(current_segment)

    return segments