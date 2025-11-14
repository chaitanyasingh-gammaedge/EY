import boto3, json, requests, os
from typing import List
from azure.identity import ClientSecretCredential
from openai import AzureOpenAI
from openai import RateLimitError, InternalServerError, APIError, Timeout
import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

def get_AIGW_secrets(secret_arn, secrets_manager=None):
    """
    Gets the Azure secrets from the secrets manager.
    The Secret ARN should be in the Lambda Env variables from the definition
    """
    if not secrets_manager:
        secrets_manager = boto3.client("secretsmanager","eu-west-3",verify=False)
    # logger.debug("Getting Response from secret manager")
    response = secrets_manager.get_secret_value(SecretId=secret_arn)
    # logger.debug("Parsing secrets")
    secret_string = response["SecretString"]
    secret_dict = json.loads(secret_string)
    # logger.debug("Returning AIGW Secrets")
    return (
        secret_dict["OAI_TENANT_ID"],
        secret_dict["OAI_CLIENT_ID"],
        secret_dict["OAI_CLIENT_SECRET"],
        secret_dict["SCOPE"],
    )

def get_bearer_token(client_id, client_secret, tenant_id, issuer_url=None):
    # Get Azure Creds/Token
    client_credential = ClientSecretCredential(
        tenant_id=tenant_id,
        client_id=client_id,
        client_secret=client_secret,
    )
    if not issuer_url:
        issuer_url ="https://cognitiveservices.azure.com/.default"
    token = client_credential.get_token(issuer_url)
    return token.token

def get_openai_client(token, api_version=None, azure_endpoint=None, ssl_context=None):
    # if not ssl_context:
    #     # ssl_context = "/opt/data/ADP_Internal_Root_CA_GN2.pem"
    #     ssl_context = "ADP_Internal_Root_CA_GN2.pem"
    # if not api_version:
    #     api_version = "2023-03-15-preview"
    # if not azure_endpoint:
    #     azure_endpoint = "https://aigateway-emea-nonprod.oneadp.com/v0/r0"
    # httpx_client = httpx.Client(verify=ssl_context)

    # client = AzureOpenAI(
    #     api_version=api_version,
    #     azure_endpoint=azure_endpoint,
    #     api_key=token,
    #     http_client=httpx_client,
    # )
    token = get_bearer_token()
    ssl_context ="ADP_Internal_Root_CA_GN2.pem"
    httpx_asyncclient = httpx.AsyncClient(verify=ssl_context)
    httpx_client = httpx.Client(verify=ssl_context)
  
    aoai_endpoint = "https://aigateway-amrs-nonprod.oneadp.com/v0/r0"
    aoai_api_version = "2024-06-01"

    client = get_openai_client(
        token,httpx_asyncclient,
        httpx_client,
        api_version=aoai_api_version,
        azure_endpoint=aoai_endpoint,
    )
    model= "gpt-4o_2024-05-13-pgo-amrs"
    # return client
    return client

@retry(
    reraise=True,
    stop=stop_after_attempt(5),
    wait=wait_exponential(min=1, max=10),
    retry=retry_if_exception_type((
        RateLimitError,
        InternalServerError,
        Timeout
    ))
)
def get_embeddings_with_retry(embClient, input_text, embedding_model):
    """
    :param embClient: OpenAI Embedding Client
    :param input_text: str:  Input text
    :param embedding_model: str:  Embedding Model Name

    Returns: Embedding Vector and Total Tokens
    """
    client_response = embClient.embeddings.create(
        input=[input_text], model=embedding_model)
    embeddings = client_response.data[0].embedding
    total_tokens = client_response.usage.total_tokens
    return embeddings, total_tokens

@retry(reraise=True,
       stop=stop_after_attempt(5),
       wait=wait_exponential(min=1, max=10),
       retry=retry_if_exception_type((RateLimitError,
                                      InternalServerError,
                                      Timeout)))
def get_multiembeddings_with_retry(embClient, texts: List, embedding_model):
    """
    :param embClient: OpenAI Embedding Client
    :param texts: List[str]:  Input text
    :param embedding_model: str:  Embedding Model Name

    Returns: List of Embedding Vectors and Total Tokens
    """
    embedding_list = []
    client_response = embClient.embeddings.create(
        input=texts,
        model=embedding_model
        )
    embeddings = client_response.data

    for emb in embeddings:
        embedding_list.append(emb.embedding)
    total_tokens = client_response.usage.total_tokens
    
    return embedding_list, total_tokens