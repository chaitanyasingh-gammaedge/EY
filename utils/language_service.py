import boto3
import os
import requests
import threading
from abc import abstractmethod, ABC
from azure.core.credentials import TokenCredential, AccessToken
import time
from time import perf_counter
import json
from azure.identity import DefaultAzureCredential

from utils.redaction import RAGCustomRedactor
from utils.aigw_utils import (
    get_AIGW_secrets,
)
from .base import BaseService, log_operation
from utils.azure_ta_utils import Constants as PIIConstants
class CachedTokenCredential(TokenCredential):
    def __init__(self, token, expiry, token_service=None):
        self.token = AccessToken(token, expiry)
        self.expiry = expiry
        self.token_service = token_service
        self._lock = threading.Lock()

    def get_token(self, *scopes, **kwargs):
        import time
        
        # Check if token is expired or about to expire (5 minute buffer)
        current_time = time.time()
        buffer_time = 300  # 5 minutes buffer
        
        if current_time >= (self.expiry - buffer_time):
            with self._lock:
                # Double-check after acquiring lock
                if current_time >= (self.expiry - buffer_time):
                    if self.token_service:
                        try:
                            # Get fresh token
                            new_token = self.token_service.get_azure_token()
                            self.token = AccessToken(new_token.token, new_token.expires_on)
                            self.expiry = new_token.expires_on
                            print(f"Token refreshed successfully, new expiry: {self.expiry}")
                        except Exception as e:
                            print(f"Failed to refresh token: {str(e)}")
                            # Continue with existing token and let the downstream handle the error
        
        return self.token
    
class AzureTokenService(BaseService):
    def __init__(self, secret_arn, issuer_url ="https://cognitiveservices.azure.com/.default", logger=None):
        super().__init__(logger=logger)
        self.service = secret_arn
        self.issuer_url = issuer_url
        self.secret_arn = secret_arn

    def set_azure_secrets(self):
        """
        Sets the azure secrets as environment variables if it is not set
        """
 
        # OAI_CLIENT_ID = os.environ.get("AZURE_CLIENT_ID", None)
        # OAI_CLIENT_SECRET = os.environ.get("AZURE_CLIENT_SECRET", None)
        # OAI_TENANT_ID = os.environ.get("AZURE_TENANT_ID", None)

        # if any(v is None for v in [OAI_TENANT_ID, OAI_CLIENT_ID, OAI_CLIENT_SECRET]):
        OAI_TENANT_ID, OAI_CLIENT_ID, OAI_CLIENT_SECRET, SCOPE = get_AIGW_secrets(
            self.secret_arn
        )
        os.environ["AZURE_CLIENT_ID"] = OAI_CLIENT_ID
        os.environ["AZURE_CLIENT_SECRET"] = OAI_CLIENT_SECRET
        os.environ["AZURE_TENANT_ID"] = OAI_TENANT_ID
        return True

    def get_azure_default_credential(self):
        """Create azure default credential"""
        self.set_azure_secrets()
        credential = DefaultAzureCredential()

        return credential
    
    def get_azure_token(self):
        """Generates azure token"""
        cred = self.get_azure_default_credential()
        token = cred.get_token(self.issuer_url)
        return token


class LanguageService(BaseService, ABC):
    @abstractmethod
    def detect_language(self, text: str) -> str:
        pass

    @abstractmethod
    def detect_pii(self, text: str, language: str):
        pass

    @abstractmethod
    def redact_text(self, text: str, custom_redactor: RAGCustomRedactor):
        pass

class AzureLanguageService(LanguageService):
    def __init__(self, client, chunker, entity_mapper,logger=None):
        super().__init__(logger=logger)
        self.client = None
        self.chunker = chunker
        self.entity_mapper = entity_mapper
        self.DEFAULT_THRESHOLD = 0.5
        self.TA_TEXT_LIMIT = 5000
      
    def detect_lang(self,chunk,):
        payload = {
            "kind": "LanguageDetection",
            "parameters": {
                "modelVersion": "latest"
            },
            "analysisInput": {
                "documents": [
                {
                    "id": "1",
                    "text": chunk
                }
                ]
            }
            }
        headers = {
        'X-GATEWAY-API-KEY': 'd3e9f2b4-7c2a-4e1b-8f6d-3c9a2e6f8b4c',
        'Content-Type': 'application/json'
        }
        response = requests.post(
                # "https://internal-nonprod-alb-adpchat-gw-us-481746640.us-east-1.elb.amazonaws.com/US/REST/LANGSERVICE/language/:analyze-text?api-version=2023-04-01",
                "https://internal-nonprod-alb-adpchat-gw-1464157745.eu-west-3.elb.amazonaws.com/EU/REST/LANGSERVICE/language/:analyze-text?api-version=2024-11-01",
                headers=headers,
                json=payload,
                timeout=60,
                verify=False
            )
        documents = response.json().get('results',{}).get('documents',[])
        self.logger.info(
            "In detect_lang response  ",
            extra={"documents": documents},
        )
        entities={}
        for i in documents:
            entities.update(i.get('detectedLanguage',[]))
        self.logger.info(
            "Returning language from detect_language function ",
            extra={"languages": entities},
        )
        return entities

    def recognize_pii_entities(self,chunk,language,categories_filter):
        payload = {
            "kind": "PiiEntityRecognition",
            "parameters": {
                "modelVersion": "latest",
                "piiCategories":categories_filter
            },
            "analysisInput": {
                "documents": [
                {
                    "id": "1",
                    "language": language,
                    "text": chunk
                }
                ]
            }
            }
        self.logger.info(
            "In recognize_pii_entities sending payload ",
            extra={"payload": payload},
        )
        headers = {
        'X-GATEWAY-API-KEY': 'd3e9f2b4-7c2a-4e1b-8f6d-3c9a2e6f8b4c',
        'Content-Type': 'application/json'
        }
        response = requests.post(
                #"https://internal-nonprod-alb-adpchat-gw-us-481746640.us-east-1.elb.amazonaws.com/US/REST/LANGSERVICE/language/:analyze-text?api-version=2023-04-01",
                "https://internal-nonprod-alb-adpchat-gw-1464157745.eu-west-3.elb.amazonaws.com/EU/REST/LANGSERVICE/language/:analyze-text?api-version=2024-11-01",
                headers=headers,
                json=payload,
                timeout=60,
                verify=False
            )
        documents = response.json().get('results',{}).get('documents',[])
        self.logger.info(
            "In recognize_pii_entities response  ",
            extra={"documents": documents},
        )
        entities=[]
        for i in documents:
            entities.extend(i.get('entities',[]))
        self.logger.info(
            "Returning recognize_pii_entities entities  ",
            extra={"entities": entities},
        )
        return entities


    @log_operation
    def detect_language(self, text):
        try:
            response = self.detect_lang(text)
            if response["confidenceScore"] > self.DEFAULT_THRESHOLD:
                return response["iso6391Name"]
        except:
            self.logger.error(
                "In detect_language  Error while calling API",
                extra={"text": text},
            )
        return "en"

    @log_operation
    def detect_pii(self, text):
        responses = []
        redaction_start_time = perf_counter()
        
        chunks = self.chunker(document=text, max_size=self.TA_TEXT_LIMIT)

        for chunk in chunks:
            language = self.detect_language(chunk)
            ta_response = self.recognize_pii_entities(
                chunk, language=language, categories_filter=PIIConstants.PII_CATEGORIES
            )
            # convert the response from azure into one compatible with comprehend
            response = {"Entities": []}
            for entity in ta_response:
                entity_info = {
                    "Score": entity["confidenceScore"],
                    "Type": self.entity_mapper.transform(entity["category"]),
                    "BeginOffset": entity["offset"],
                    "EndOffset": entity["offset"] + entity["length"],
                }
                response["Entities"].append(entity_info)
            responses.append(response)
        
        redaction_end_time = perf_counter()
        self.logger.info(
            "Completed redaction> detect_pii responses  ",
            extra={"responses": responses,"query_redaction_time":(redaction_end_time - redaction_start_time)},
        )
        return zip(chunks, responses)

    @log_operation
    def redact_text(self, text, custom_redactor, language="en"):
        """
        Detects PII entities in the text and redacts it using Azure
        """
        redacted_text = ""
        # print(f"Detect with Azure: {detect_with_azure(text, **kwargs)}")
        for chunk, entities in self.detect_pii(text):
            new_text = custom_redactor.uni_redact(
                input_text=chunk, entities_list=entities["Entities"]
            )
            redacted_text += " " + new_text if not redacted_text else new_text
            self.logger.info("detected_entities", extra={"entities": entities})
        self.logger.info("Testing values", extra={"redacted_text": redacted_text,"entity_map":custom_redactor.entity_map})
        return redacted_text, custom_redactor.entity_map

class AWSLanguageService(LanguageService):
    DEFAULT_THRESHOLD = 0.5
    TA_CHAR_LIMIT = 5000

    def __init__(self, region="eu-west-1",logger=None):
        super().__init__(logger=logger)
        self.region = region
        self.client = boto3.client("comprehend", region_name=region)
    @log_operation
    def detect_pii(self, text, language="en"):

        response = self.client.detect_pii_entities(Text=text, LanguageCode=language)
        entities = response["Entities"]
        return entities

    @log_operation
    def redact_text(self, text, custom_redactor, language="en"):
        """
        Detects PII entities in the text and redacts it using AWS or Azure
        """

        entities = self.detect_with_comprehend(text, language)
        self.logger.debug("detected_entities", extra={"entities": entities})
        new_text = custom_redactor.uni_redact(input_text=text, entities_list=entities)

        return new_text, custom_redactor.entity_map

    @log_operation
    def detect_language(self, text, threshold=DEFAULT_THRESHOLD):
        response = self.client.detect_dominant_language(Text=text)
        languages = response["Languages"]
        languages = sorted(languages, key=lambda x: x["Score"], reverse=True)
        self.logger.debug("languages", extra={"languages": languages})
        for language in languages:
            if language["Score"] >= threshold:
                return language["LanguageCode"]
        return "en"
