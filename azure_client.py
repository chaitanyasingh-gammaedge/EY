import os
import httpx
import logging
from typing import Optional
from azure.identity import ClientSecretCredential
import requests

from dotenv import load_dotenv
load_dotenv()

logger = logging.getLogger(__name__)

class AzureOpenaiClient:
    def __init__(self, azure_endpoint: Optional[str] = None, api_version: str = "2023-03-15-preview"):
        print("Client created!")
        self.azure_openai_client = None
        self.azure_endpoint = azure_endpoint or os.getenv("AZURE_OPENAI_ENDPOINT")
        # print("AZURE_OPENAI_ENDPOINT$$$$$$",os.getenv("AZURE_OPENAI_ENDPOINT"))
        self.api_version = api_version
        # print("self.azure_endpoint",self.azure_endpoint)
    def get_azure_openai_client(self):
        if self.azure_openai_client is None:
            try:
                self.azure_openai_client = self._create_azure_openai_client()
                print("azure_openai_client done", self.azure_openai_client)
            except Exception as e:
                logger.warning(f"Could not initialize Azure OpenAI client: {str(e)}")
                self.azure_openai_client = None
        return self.azure_openai_client
    def _create_azure_openai_client(self):
        from openai import AzureOpenAI
        tenant_id = os.getenv("TENANT_ID")
        client_id = os.getenv("CLIENT_ID")
        client_secret = os.getenv("CLIENT_SECRET")
        ssl_cert_path = os.getenv("SSL_CERT_PATH", "./RedactionService/ADP_Internal_Root_CA_GN2.pem")
        
        # ssl_cert_path = "./RedactionService/ADP_Internal_Root_CA_GN2.pem"
        # print("pathh&&&&",os.path.abspath(ssl_cert_path))
        # print("TENANT_ID", os.getenv("TENANT_ID"))
        # print("CLIENT_ID", os.getenv("CLIENT_ID"))
        # print("CLIENT_SECRET", os.getenv("CLIENT_SECRET"))
        # print("SSL_CERT_PATH", os.getenv("SSL_CERT_PATH"))
        # print("AZURE_OPENAI_ENDPOINT", os.getenv("AZURE_OPENAI_ENDPOINT"))
        # if not all([tenant_id, client_id, client_secret]):
        #     logger.warning("Azure credentials not found, skipping Azure OpenAI client initialization")
        #     return None
        client_credential = ClientSecretCredential(
            tenant_id=tenant_id, 
            client_id=client_id,
            client_secret=client_secret
        )
        
        token1 = client_credential.get_token("https://cognitiveservices.azure.com/.default")
        token = token1.token
        print("**********HERE 1**********")
        if os.path.exists(ssl_cert_path):
            http_client = httpx.Client(verify=ssl_cert_path)
        else:
            logger.warning(f"SSL certificate not found at {ssl_cert_path}, using default verification")
            import certifi
            http_client = httpx.Client(verify=certifi.where())
        client = AzureOpenAI(
            api_version=self.api_version,
            azure_endpoint=self.azure_endpoint,
            api_key=token,
            http_client=http_client
        )
        print("**********HERE 2**********", client)
        return client
    
    
if __name__ == "__main__":
    client = AzureOpenaiClient()
    azure_client = client.get_azure_openai_client()
    print("Azure client instance:", azure_client)