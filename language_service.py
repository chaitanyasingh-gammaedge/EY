import boto3
import os
import requests
from abc import abstractmethod, ABC
from time import perf_counter
from azure.identity import DefaultAzureCredential
import asyncio
import aiohttp
import traceback

from utils.redaction import RAGCustomRedactor
# from utils.aigw_utils import (
#     get_AIGW_secrets,
#     get_xapi_gateway_key
# )

from services.base import BaseService, log_operation
from azure_ta_utils import Constants as PIIConstants

import logging

logger=logging.getLogger("Olympus")
logger.setLevel(logging.DEBUG)

# class CachedTokenCredential(TokenCredential):
#     def __init__(self, token, expiry):
#         self.token = AccessToken(token, expiry)
#         self.expiry = expiry

#     def get_token(self, *scopes, **kwargs):
#         return self.token
    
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
    async def detect_pii(self, text: str, language: str):
        pass

    @abstractmethod
    async def redact_text(self, text: str, custom_redactor: RAGCustomRedactor):
        pass

class AzureLanguageService(LanguageService):
    def __init__(self, chunker, entity_mapper,logger=None):
        super().__init__(logger=logger)
        self.chunker = chunker
        self.entity_mapper = entity_mapper
        self.DEFAULT_THRESHOLD = 0.5
        self.TA_TEXT_LIMIT = 5000
        
        print("chunker---",type(chunker),chunker)
        print("entity_mapper---",type(entity_mapper),entity_mapper)
        #Global Variables
        # self.xapi_gateway_key = get_xapi_gateway_key(os.environ["AIGW_SECRET_ARN"])
        self.xapi_gateway_key = 'd3e9f2b4-7c2a-4e1b-8f6d-3c9a2e6f8b4c'
        
        self.LANGUAGE_SERVICE_ENDPOINT = os.getenv("LANGUAGE_SERVICE_ENDPOINT")
        logger.info("Azure Language Service initialized")

    @log_operation
    def detect_lang(self, chunk):
        self.logger.info("In detect_lang function", extra={"chunk": chunk})
        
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
        'X-GATEWAY-API-KEY': self.xapi_gateway_key,
        'Content-Type': 'application/json'
        }
    
        response = requests.post(
                self.LANGUAGE_SERVICE_ENDPOINT,
                headers=headers,
                json=payload,
                timeout=10,
                verify=False
            )
        
        self.logger.info(
            "In detect_lang response  ",
            extra={"response": response.json()},
        )
        documents = response.json().get('results',{}).get('documents',[])
        self.logger.info(
            "In new detect_lang response  ",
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

    @log_operation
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
                    "language": str(language),
                    "text": str(chunk)
                }
                ]
            }
            }
        
        self.logger.info(
            "In recognize_pii_entities ",
            extra={"payload": payload},
        )
        
        headers = {
        'X-GATEWAY-API-KEY': self.xapi_gateway_key,
        'Content-Type': 'application/json'
        }
        response = requests.post(
                self.LANGUAGE_SERVICE_ENDPOINT,
                headers=headers,
                json=payload,
                timeout=10,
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
        except Exception as e:
            self.logger.error(
                "In detect_language  Error while calling API",
                extra={"text": text, "Error": str(e)},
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
            "Completed redaction detect_pii responses  ",
            extra={"responses": responses,"query_redaction_time":(redaction_end_time - redaction_start_time)},
        )
        return zip(chunks, responses)

    @log_operation
    def redact_text(self, text, custom_redactor, language="en"):
        """
        Detects PII entities in the text and redacts it using Azure
        """
        redacted_text = ""
        self.logger.info("In redact_text function", extra={"text": text})
        # print(f"Detect with Azure: {detect_with_azure(text, **kwargs)}")
        for chunk, entities in self.detect_pii(text):
            new_text = custom_redactor.uni_redact(
                input_text=chunk, entities_list=entities["Entities"]
            )
            redacted_text += " " + new_text if not redacted_text else new_text
            self.logger.info("detected_entities", extra={"entities": entities})
        self.logger.info("Testing values Redaction of Text Complete", extra={"redacted_text": redacted_text,"entity_map":custom_redactor.entity_map})
        return redacted_text, custom_redactor.entity_map

    @log_operation
    async def recognize_pii_entities_async(self, chunk, language, categories_filter, session):
        """
        Async version of recognize_pii_entities using aiohttp
        
        Args:
            chunk: Text chunk to analyze
            language: Language code
            categories_filter: PII categories to detect
            session: aiohttp ClientSession for making requests
        """
        payload = {
            "kind": "PiiEntityRecognition",
            "parameters": {
                "modelVersion": "latest",
                "piiCategories": categories_filter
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
        # print("self",type(self),self)
        # print("chunk",type(chunk),chunk)
        # print("language",type(language),language)
        # print("categories_filter",type(categories_filter),categories_filter)
        # print("session",type(session),session)
        self.logger.info(
            "In recognize_pii_entities_async",
            extra={"payload": payload},
        )
        
        headers = {
            'X-GATEWAY-API-KEY': self.xapi_gateway_key,
            'Content-Type': 'application/json'
        }
        
        try:
            # Make async HTTP request
            async with session.post(
                self.LANGUAGE_SERVICE_ENDPOINT,
                headers=headers,
                json=payload,
                timeout=aiohttp.ClientTimeout(total=120),
                ssl=False  # equivalent to verify=False in requests
            ) as response:
                result = await response.json()
                # print("resultsss@@@",response)
                documents = result.get('results', {}).get('documents', [])
                self.logger.info(
                    "In recognize_pii_entities_async response",
                    extra={"documents": documents},
                )
                
                entities = []
                for doc in documents:
                    entities.extend(doc.get('entities', []))
                
                self.logger.info(
                    "Returning recognize_pii_entities_async entities",
                    extra={"entities": entities},
                )
                return entities
        except Exception as e:
            self.logger.error(
                f"Error in recognize_pii_entities_async{e}",
                extra={"error": str(e), "chunk": chunk}
            )
            traceback.print_exc()
            return []  # Return empty list on error

    @log_operation
    async def detect_pii_async(self, text):
        try:
            responses = []
            redaction_start_time = perf_counter()

            self.logger.info("In detect_pii_async function", extra={"text": text})
            chunks = list(self.chunker(document=text, max_size=self.TA_TEXT_LIMIT))
            self.logger.info(f"Processing {len(chunks)} chunks in parallel")
            language = "en"
            async with aiohttp.ClientSession() as session:
                try:
                    tasks = [
                        self.recognize_pii_entities_async(
                            chunk,
                            language,
                            PIIConstants.PII_CATEGORIES,
                            session
                        )
                        for chunk in chunks
                    ]
                except Exception as e:
                    print(f"PII detection errorrr{e}")

                self.logger.info("Starting parallel PII entity recognition...")
                ta_responses = await asyncio.gather(*tasks, return_exceptions=True)

                for i, ta_response in enumerate(ta_responses):
                    if isinstance(ta_response, Exception):
                        self.logger.error(
                            f"Error processing chunk {i}: {ta_response}"
                        )
                        response = {"Entities": []}
                    else:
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
                "Completed async redaction> detect_pii responses",
                extra={
                    "responses": responses,
                    "query_redaction_time": (redaction_end_time - redaction_start_time),
                    "chunks_processed": len(chunks)
                },
            )
            return zip(chunks, responses)
        except Exception as e:
            print(f"recognize_pii_entities_async---------{e}")
            raise Exception
            

    @log_operation
    async def redact_text_async(self, text, custom_redactor, language="en"):
        redacted_text = ""
        self.logger.info("In redact_text_async function", extra={"text": text})
        
        chunks_and_responses = await self.detect_pii_async(text)        
        for chunk, entities in chunks_and_responses:
            new_text = custom_redactor.uni_redact(
                input_text=chunk, entities_list=entities["Entities"]
            )
            redacted_text += " " + new_text if redacted_text else new_text
            self.logger.info("detected_entities", extra={"entities": entities})
        
        self.logger.info(
            "Async redaction of text complete",
            extra={
                "redacted_text": redacted_text,
                "entity_map": custom_redactor.entity_map
            }
        )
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

