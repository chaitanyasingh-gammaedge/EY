import json
from datetime import datetime
from typing import Dict
import boto3
from botocore.exceptions import ClientError
from aws_lambda_powertools.utilities.parameters import get_secret

def get_Azure_token_secret(secret_arn, secrets_manager=None):
    """
    Gets the Azure token from the secrets manager.
    The Secret ARN should be in the Lambda Env variables from the definition
    """
    # if not secrets_manager:
    #     secrets_manager = boto3.client("secretsmanager")
    # logger.debug("Getting Response from secret manager")
    # response = secrets_manager.get_secret_value(SecretId=secret_arn)

    # logger.debug("Parsing secrets")
    secret_string = get_secret(secret_arn, max_age=119)
    secret_dict = json.loads(secret_string)
    auth_token = secret_dict.get("AUTH_TOKEN")
    expires_on = secret_dict.get("EXPIRES_ON")
    updated_at = secret_dict.get("UPDATED_AT")

    # logger.debug("Azure Token Secrets")
    return (
        auth_token,
        expires_on,
        updated_at,
    )

def update_Azure_token_secret(secret_arn, new_secret, secrets_manager=None):
    """
    Updates Azure token in the secrets manager.
    The Secret ARN should be in the Lambda Environment variables from the definition
    """
    try:
        response = secrets_manager.update_secret(SecretId=secret_arn,
                                                       SecretString=json.dumps(new_secret))
        return response 
    except ClientError as e:
        raise Exception(e)
        
    # logger.debug("Returning AIGW Secrets")