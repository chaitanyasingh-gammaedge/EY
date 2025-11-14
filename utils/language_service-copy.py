import boto3
import os

from abc import abstractmethod, ABC
from azure.core.credentials import TokenCredential, AccessToken


from azure.identity import DefaultAzureCredential

from utils.redaction import RAGCustomRedactor
from utils.aigw_utils import (
    get_AIGW_secrets,
)

from .base import BaseService, log_operation
from utils.azure_ta_utils import Constants as PIIConstants

class CachedTokenCredential(TokenCredential):
    def __init__(self, token, expiry):
        self.token = AccessToken(token, expiry)
        self.expiry = expiry

    def get_token(self, *scopes, **kwargs):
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
        #     OAI_TENANT_ID, OAI_CLIENT_ID, OAI_CLIENT_SECRET, SCOPE = get_AIGW_secrets(
        #         self.secret_arn
        #     )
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
        self.client = client
        self.chunker = chunker
        self.entity_mapper = entity_mapper
        self.DEFAULT_THRESHOLD = 0.5
        self.TA_TEXT_LIMIT = 5000

    @log_operation
    def detect_language(self, text):
        response = self.client.detect_language(documents=[text])[0]

        if response["is_error"]:
            raise Exception("Language detection failed")

        if response["primary_language"]["confidence_score"] > self.DEFAULT_THRESHOLD:
            return response["primary_language"]["iso6391_name"]
        return "en"

    @log_operation
    def detect_pii(self, text, language="es"):
        responses = []
        chunks = self.chunker(document=text, max_size=self.TA_TEXT_LIMIT)

        for chunk in chunks:
            ta_response = self.client.recognize_pii_entities(
                [chunk], language=language, categories_filter=PIIConstants.PII_CATEGORIES
            )
            # convert the response from azure into one compatible with comprehend
            response = {"Entities": []}
            for doc in ta_response:
                for entity in doc.entities:
                    entity_info = {
                        "Score": entity.confidence_score,
                        "Type": self.entity_mapper.transform(entity.category),
                        "BeginOffset": entity.offset,
                        "EndOffset": entity.offset + entity.length,
                    }
                    response["Entities"].append(entity_info)
            responses.append(response)

        return zip(chunks, responses)

    @log_operation
    def redact_text(self, text, custom_redactor, language="es"):
        """
        Detects PII entities in the text and redacts it using Azure
        """
        redacted_text = ""
        # print(f"Detect with Azure: {detect_with_azure(text, **kwargs)}")
        for chunk, entities in self.detect_pii(text, language):
            new_text = custom_redactor.uni_redact(
                input_text=chunk, entities_list=entities["Entities"]
            )
            redacted_text += " " + new_text if not redacted_text else new_text
            self.logger.debug("detected_entities", extra={"entities": entities})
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

        entities = self.detect_pii(text, language)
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
