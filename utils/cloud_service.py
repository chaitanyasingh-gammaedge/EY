from utils.language_service import AzureTokenService, CachedTokenCredential, AzureLanguageService, AWSLanguageService
from utils.llm_service import OpenAIService, AnthropicService
from utils.azure_ta_utils import Azure2AWSMapper, azure_ta_chunker
from azure.ai.textanalytics import TextAnalyticsClient
import os 
from abc import ABC, abstractmethod

AIGW_SECRET_ARN = os.environ["AIGW_SECRET_ARN"]
REDACTION_SERVICE = "azure"
AZURE_REDACTION_ENDPOINT = "https://lang-rpa-blueprism-weu-nonprod.cognitiveservices.azure.com/"
LLM_SERVICE = "OpenAI"
OPENAI_BASE_URL = "https://aigateway-emea-nonprod.oneadp.com/v0/r0"
CLAUDE_BASE_URL = os.getenv('CLAUDE_BASE_URL')
CLAUDE_COMPLETION_MODEL = os.getenv('CLAUDE_COMPLETION_MODEL')
OPENAI_COMPLETION_MODEL = os.getenv('OPENAI_COMPLETION_MODEL')


class BaseRedactionClient(ABC):
    """

    """

    @staticmethod
    @abstractmethod
    def get_azure_redaction_client():
        pass

    @staticmethod
    @abstractmethod
    def get_aws_redaction_client():
        pass

class RedactionClient(BaseRedactionClient):
    _azure_client_instance = None
    _aws_client_instance = None
    _client_lock = None
    
    @classmethod
    def _get_lock(cls):
        if cls._client_lock is None:
            import threading
            cls._client_lock = threading.Lock()
        return cls._client_lock

    @classmethod
    def get_azure_redaction_client(cls, logger):
        # Use singleton pattern to share client instance across concurrent requests
        if cls._azure_client_instance is None:
            with cls._get_lock():
                # Double-check locking pattern
                if cls._azure_client_instance is None:
                    # print("arn secret", AIGW_SECRET_ARN)
                    tokenservice = AzureTokenService(secret_arn=AIGW_SECRET_ARN, logger=logger)
                    credential = tokenservice.get_azure_token()
                    # Pass the token service to enable automatic token refresh
                    token = CachedTokenCredential(
                        token=credential.token, 
                        expiry=credential.expires_on, 
                        token_service=tokenservice
                    )
                    logger.info(f"Created Cache token, expires: {credential.expires_on}")
                    text_client = TextAnalyticsClient(AZURE_REDACTION_ENDPOINT, credential=token)
                    logger.info("Acquired text analytics client from azure")
                    cls._azure_client_instance = AzureLanguageService(
                        client=text_client, 
                        chunker=azure_ta_chunker, 
                        entity_mapper=Azure2AWSMapper, 
                        logger=logger
                    )
        
        return cls._azure_client_instance

    @classmethod
    def get_aws_redaction_client(cls, logger):
        # Use singleton pattern for AWS client as well
        if cls._aws_client_instance is None:
            with cls._get_lock():
                if cls._aws_client_instance is None:
                    cls._aws_client_instance = AWSLanguageService(logger=logger)
        
        return cls._aws_client_instance
    
    @staticmethod
    def get_redaction_client(logger):
        if REDACTION_SERVICE == "azure":
            return RedactionClient.get_azure_redaction_client(logger)
        elif REDACTION_SERVICE == "aws":
            return RedactionClient.get_aws_redaction_client(logger)
        else:
            raise ValueError(f"Unsupported REDACTION_SERVICE: {REDACTION_SERVICE}")
        
class BaseLLMClient(ABC):

    @staticmethod
    @abstractmethod
    def get_openai_llm_client(self):
        pass

    @staticmethod
    @abstractmethod
    def get_anthropic_llm_client(self):
        pass

class LLMClient(BaseLLMClient):
    """
    """

    @staticmethod
    def get_openai_llm_client(cert_path, logger):
        return OpenAIService(aigw_endpoint=OPENAI_BASE_URL, model=OPENAI_COMPLETION_MODEL, ssl_context=cert_path, logger=logger)
    
    @staticmethod
    def get_anthropic_llm_client(cert_path, logger):
        return AnthropicService(aigw_endpoint=CLAUDE_BASE_URL, model=CLAUDE_COMPLETION_MODEL, ssl_context=cert_path, logger=logger)
    
    @staticmethod
    def get_llm_client(cert_path, logger):
        if LLM_SERVICE == "OpenAI":
            return LLMClient.get_openai_llm_client(cert_path, logger)
        elif LLM_SERVICE == "Anthropic":
            return LLMClient.get_anthropic_llm_client(cert_path, logger)
        else:
            raise ValueError(f"Unsupported LLM_SERVICE: {LLM_SERVICE}")
