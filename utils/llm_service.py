import requests, boto3, json, httpx
from typing import List, Dict
import os
import instructor

from abc import abstractmethod, ABC

from .base import BaseService, log_operation


from utils.llm import Usage, Content, LLMResponse, ClassificationLLMResponse, ClassificationContent
from utils.aigw_utils import (
    get_AIGW_secrets,
    get_bearer_token,
    get_openai_client,
    get_embeddings_with_retry,
)

AIGW_SECRET_ARN = os.environ["AIGW_SECRET_ARN"]
OPENAI_API_VERSION = os.getenv('OPENAI_API_VERSION')

MAX_TOKENS = 7000
TEMPERATURE = 0

TENANT_ID, CLIENT_ID, CLIENT_SECRET, _ = get_AIGW_secrets(secret_arn=AIGW_SECRET_ARN)



class LLMService(BaseService, ABC):
    @abstractmethod
    def completion(self, messages: List, system_prompt: str):
        pass


class AnthropicService(LLMService):
    def __init__(self, aigw_endpoint: str, model: str, ssl_context: str, logger=None):
        super().__init__(logger=logger)
        # self.client = client
        # self.token = token
        self.requested_model = model
        self.aigw_endpoint = aigw_endpoint
        self.ssl_context = ssl_context
        self.body = {
            "inferenceConfig": {
                "maxTokens": MAX_TOKENS,
                "temperature": TEMPERATURE
            }
        }
    
    def get_claude_msg_format(self, messages: List):
        new_message = [{"role": msg['role'], "content": [{"text": msg["content"]}]} for msg in messages]
        return new_message
    
    @log_operation
    def completion(self, messages: List, system_prompt: str) -> LLMResponse:
        """
        Invoke a specified AWS Bedrock model through the AI gateway.  Use python requests to send
        a POST with authentication included in the header and some friendly defaults for timeouts.
        Trust the default certificate store unless directed otherwise.
        """
        url = f"{self.aigw_endpoint}/model/{self.requested_model}/converse"
        # [{"role": "system", "content": system_prompt}]
        messages = self.get_claude_msg_format(messages)
        self.body["system"] = [{"text": system_prompt}]
        self.body["messages"] = messages
        token = get_bearer_token(
            client_id=CLIENT_ID,
            tenant_id=TENANT_ID,
            client_secret=CLIENT_SECRET)

        headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Acccept": "application/json"
        }

        try:
            with httpx.Client(headers=headers, verify=self.ssl_context) as client:
                r = client.post(url, data=json.dumps(self.body), timeout=120)
                response = r.json()
            if r.status_code != 200:
                raise Exception("Cannot create response")
        except Exception as error:
            raise error
        
        
        return LLMResponse(
            content=response["output"]["message"]["content"][0]["text"],
            usage=Usage(
                total_tokens=response["usage"]["totalTokens"],
                input_tokens=response["usage"]["inputTokens"],
                completion_tokens=response["usage"]["outputTokens"]
            )
        )


class OpenAIService(LLMService):
    def __init__(self, aigw_endpoint, model, ssl_context, logger=None):
        super().__init__(logger=logger)
        
        self.model = model
        token = get_bearer_token(
            client_id=CLIENT_ID,
            tenant_id=TENANT_ID,
            client_secret=CLIENT_SECRET)
        self.client = instructor.from_openai(get_openai_client(
            token=token,
            api_version=OPENAI_API_VERSION,
            azure_endpoint=aigw_endpoint,
            ssl_context=ssl_context))
    
    @log_operation
    def completion(self, messages: List, system_prompt: str, functions, task:str='summarization') -> LLMResponse:
        messages.insert(0, {"role": "system", "content": system_prompt})
        struct_op, response = self.client.chat.completions.create_with_completion(
            model=self.model,
            messages=messages,
            response_model= functions,
            temperature=TEMPERATURE,
            max_tokens=MAX_TOKENS
            )
        response_dict = response.to_dict()
        choices = response_dict.get('choices', [])
        if choices:
            message = choices[0].get('message', {})
            tool_calls = message.get('tool_calls', [])

            if tool_calls:
                function_param = tool_calls[0].get('function', {})
                arguments = function_param.get('arguments', {})
                parsed_data = json.loads(arguments)

                if task=='classification':
                    ticket_category = parsed_data.get('ticket_category', None)
                    ticket_subcategory = parsed_data.get('ticket_subcategory', None)
                else:
                    issueSummary = parsed_data.get('issueSummary', None)
                    keyActivitiesPerformed = parsed_data.get("keyActivitiesPerformed", None)
                    openPointsandObstacles = parsed_data.get("openPointsandObstacles", None)

            else:
                if task=='classification':
                    ticket_category, ticket_subcategory = None, None
                else:
                    issueSummary, keyActivitiesPerformed, openPointsandObstacles = None, None, None

        else:
            if task=='classification':
                ticket_category, ticket_subcategory = None, None
            else:
                issueSummary, keyActivitiesPerformed, openPointsandObstacles = None, None, None

        usage = response_dict.get('usage', {})    

        if task=='classification':
            return ClassificationLLMResponse(
                content=ClassificationContent(
                    content="",
                    ticket_category = ticket_category,
                    ticket_subcategory = ticket_subcategory
                ),
                usage=Usage(
                    total_tokens=usage.get('total_tokens', None),
                    input_tokens=usage.get('prompt_tokens', None),
                    completion_tokens=usage.get('completion_tokens', None)
                )
            )
    
        return LLMResponse(
            content=Content(
                content="",
                issueSummary = issueSummary,
                keyActivitiesPerformed = keyActivitiesPerformed,
                openPointsandObstacles = openPointsandObstacles
            ),
            usage=Usage(
                total_tokens=usage.get('total_tokens', None),
                input_tokens=usage.get('prompt_tokens', None),
                completion_tokens=usage.get('completion_tokens', None)
            )
        )