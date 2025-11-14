from dotenv import load_dotenv
load_dotenv()

from hashlib import sha1
import requests
import boto3
import time
import json
import jwt
import os

from datetime import datetime, timedelta
from jwt.algorithms import RSAAlgorithm
from jwt import (
    InvalidIssuerError,
    ExpiredSignatureError,
    ImmatureSignatureError,
    InvalidAudienceError,
    InvalidSignatureError,
    DecodeError,
)

from typing import Optional
#from ..models.users import User
#from .base import BaseService, log_operation
from  services.base import BaseService, log_operation

#PRIVILEGED_GROUPS = [role.strip() for role in os.environ['PrivilegedRoles'].split(',')]
#NON_PRIVILEGED_GROUPS = [role.strip() for role in os.environ['NonPrivilegedRoles'].split(',')]
#REQUIRED_GROUPS = PRIVILEGED_GROUPS + NON_PRIVILEGED_GROUPS
#REQUIRED_GROUPS = [role + " " if role=="ESI_ChatADP_User_Stg" else role for role in REQUIRED_GROUPS]

class TokenService(BaseService):
    def __init__(self, token_cache_table, logger=None):
        super().__init__(logger=logger)
        self.dynamodb = boto3.resource("dynamodb")
        self.tokens_table = self.dynamodb.Table(token_cache_table)
        self.default_jwks_url = (
            f"https://login.microsoftonline.com/common/discovery/v2.0/keys"
        )

    # @log_operation
    def compress_token(self, token: str) -> str:
        "Compresses the token"
        compressed = sha1(token.encode("utf-8")).hexdigest()
        return compressed

    # @log_operation
    def cache_token(
        self, user_id: str, token: str, email: str, expires_on: int, opt_in: bool = True
    ):
        compressed_token = self.compress_token(token)
        response = self.tokens_table.put_item(
            # todo: make model
            Item={
                "user_id": user_id,
                "auth_token": compressed_token,
                "email": email,
                "expires_on": expires_on,
                "opt_in": opt_in,
            }
        )
        self.logger.debug(
            "Cache token response", extra={"resp": response, "table": self.tokens_table}
        )
        if response["ResponseMetadata"]["HTTPStatusCode"] == 200:
            return compressed_token
        else:
            raise Exception(
                f"Unexpected status code when inserting item: {response['responseMetadata']['HTTPStatusCode']}"
            )

    # @log_operation
    def invalidate_cache_token(
        self, user_id: str
    ):
        ddb_key = { "user_id": user_id }
        response = self.tokens_table.delete_item(
            # todo: make model
            Key=ddb_key
        )
        self.logger.debug(
            "Invalidate Cache response", extra={"resp": response, "table": self.tokens_table}
        )
        if response["ResponseMetadata"]["HTTPStatusCode"] == 200:
            return True
        else:
            raise Exception(
                f"Unexpected status code when inserting item: {response['responseMetadata']['HTTPStatusCode']}"
            )


    # @log_operation
    def verify_cached_token(self, user_id: str, token: str):
        compressed_token = self.compress_token(token)
        try:
            ddb_key = {"user_id": user_id}
            response = self.tokens_table.get_item(Key=ddb_key)
            self.logger.debug(
                "Get Cached token response",
                extra={"resp": response, "table": self.tokens_table, "key": ddb_key},
            )
            if "Item" not in response:
                return False
            else:
                item = response["Item"]
                if (
                    item["auth_token"] == compressed_token
                    and item["expires_on"] > time.time()
                ):
                    return True
                else:
                    return False
        except Exception as e:
            self.logger.debug(f"Error getting cached token {str(e)}")
            return False

    # @log_operation
    def validate_jwt(self, token, jwks=None, custom_issuer_list=None, jwt_options=None):
        try:
            if not jwks:
                jwks = self.get_azure_ad_keys()
            if not jwt_options:
                jwt_options = {
                    "verify_signature": False,
                    "verify_exp": True,
                    "verify_nbf": True,
                    "verify_iat": True,
                    "verify_aud": False,
                }
            # Get kid
            unverified_header = jwt.get_unverified_header(token)
            rsa_key = {}

            # Get matching public key
            for key in jwks:
                if key["kid"] == unverified_header["kid"]:
                    rsa_key = RSAAlgorithm.from_jwk(json.dumps(key))
                    break
            else:
                raise Exception("No key found")

            if rsa_key:
                # pyj = PyJWS()
                payload = jwt.decode(
                    token, rsa_key, algorithms=["RS256"], options=jwt_options
                )
                if custom_issuer_list:
                    if payload["iss"] not in custom_issuer_list:
                        raise InvalidIssuerError
                return payload
        except (
            InvalidIssuerError,
            ExpiredSignatureError,
            ImmatureSignatureError,
            InvalidAudienceError,
            InvalidSignatureError,
            DecodeError,
        ) as e:
            self.logger.debug(f"JWT Validation failed: {str(e)}")
        except Exception as e:
            self.logger.exception(f"Unexpected exception: {str(e)}", stack_info=True)
            raise

    def get_azure_ad_keys(self, jwks_url=None):
        jwks_url = self.default_jwks_url or jwks_url
        response = requests.get(jwks_url)
        response.raise_for_status()
        jwks = response.json()
        return jwks["keys"]


class MSGraphService(BaseService):

    def __init__(self, logger=None):
        super().__init__(logger=logger)
        self.graph_base_url = "https://graph.microsoft.com/v1.0"
        self.user_general_details = [
            "displayName",
            "country",
            "department",
            "jobTitle",
            "extension_f576871ecb464dddac4aaa3f63497619_aDPDepartment2SN",
            "extension_f576871ecb464dddac4aaa3f63497619_aDPFunction2LN",
        ]

    # @log_operation
    def make_graph_api_call(self, route: str, headers: dict, params: dict = None):
        url = f"{self.graph_base_url}/{route}"
        self.logger.debug("calling graph api", extra={"url": url})
        resp = requests.get(url, headers=headers, params=params)
        resp.raise_for_status()
        return resp.json()

    # @log_operation
    def get_general_user_details(self, access_token: str, user_email: str):
        route = f"users/{user_email}"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        params = {"$select": ",".join(self.user_general_details)}
        gen_details = self.make_graph_api_call(
            route=route, headers=headers, params=params
        )
        if "@odata.context" in gen_details:
            del gen_details["@odata.context"]
        return gen_details

    # @log_operation
    def get_user_group_details(self, access_token: str, user_email: str):
        route = f"users/{user_email}/memberOf/microsoft.graph.group"
        self.logger.debug("calling user groups", extra={"route": route})
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
            "consistencylevel": "eventual"
        }
        params = {
            "$count": "true",
            # "$filter": "displayName in ['ESI_Agent_Assist_Privileged_User','ESI_Agent_Assist_User']"
            "$filter": f"displayName in {REQUIRED_GROUPS}"
        }
        group_details = self.make_graph_api_call(
            route=route,
            headers=headers,
            params=params
        )
        if "@odata.context" in group_details:
            del group_details["@odata.context"]
        return [group["displayName"].strip() for group in group_details["value"]]

    # @log_operation
    def verify_token(self, access_token: str, user_email: str) -> dict:
        try:
            # General details
            gen_details = self.get_general_user_details(access_token, user_email)
            # print("general details")
            # Group memberships
            group_details = self.get_user_group_details(access_token, user_email)
            # print("group details")
            user_details = {
                "general": gen_details,
                "groups": group_details,
            }
            return user_details
        except Exception as e:
            self.logger.exception(f"Unexpected exception: {str(e)}", stack_info=True)
            return False


# def authorize_user(input_token: str, logger=None) -> tuple:

#     authorization = "Deny"
#     request_context = None

#     # Initialize service
#     token_service = TokenService(logger=logger, token_cache_table=validationTable)
#     graph_service = MSGraphService(logger=logger)
#     user_service = UserService(logger=logger, users_table=usersTable)
#     if logger: logger.debug("Instantiated services")
#     # Validate and extract the token payload
#     try:
#         payload = token_service.validate_jwt(input_token)
#         if not payload:
#             if logger: logger.debug(f"Invalid Token no payload parsed")
#             return authorization, request_context
#         username = payload['upn']
#         username = username.split('@')[0]
#         user_id = username.lower() 
#         email = payload['upn']
#         expires_on = payload['exp']
#         if not user_id or not email or not expires_on:
#             if logger: logger.debug("Malformed token rejecting")
#             return authorization, request_context
#         if logger: logger.debug("Extracted email and username", extra={"username": username, "email": email})
#     except Exception as e:
#         if logger: logger.exception(f"Error occurred while validation JWT. Invalid Token. Error: {str(e)}", stack_info=True)
#         return authorization, request_context
#     # Check if there is a user with the parse details
#     user = user_service.get_user(user_id, email)
#     # Check if the token is already in cache
#     if token_service.verify_cached_token(user_id, input_token):
#         # metrics.add_metric(
#         #     name="AuthCacheHitCount",
#         #     unit=MetricUnit.Count,
#         #     value=1
#         # )
#         if not user:
#             # User in cache but not in Uses table?
#             if logger: logger.info("User in cache but not in Users table, rejecting", extra={"user_id": user_id, "user_email": email})
#             return authorization, request_context
#         else:
#             # user is present in the table
#             authorization = "Allow"
#             request_context = {
#                 'username': user.user_id,
#                 'email': user.user_email,
#                 'opt_in': user.opt_in,
#                 'date_created': user.date_created,
#                 'privileged': user.privileged
#                 }
#             try:
#                 token_service.cache_token(
#                     user_id=user.user_id,
#                     token=input_token,
#                     email=user.user_email,
#                     expires_on=expires_on,
#                     opt_in=user.opt_in
#                 )
#             except Exception as e:
#                 if logger: logger.warning("Unable to cache token")

#             if logger: logger.debug("User in cache and in Users table, accepting", extra={"user_id": user_id, "user_email": email})
#             return authorization, request_context
#     # Token is not in cache, verify with MS Graph
#     else:
#         # metrics.add_metric(
#         #     name="AuthCacheMissCount",
#         #     unit=MetricUnit.Count,
#         #     value=1
#         # )
#         try:
#             if logger: logger.debug("User details available for: ", extra={"user_id": user_id})
#             if user and user_id.lower() in ["ssvc1",
#                                             "esibpmtest2",
#                                             "esibpmtest7",
#                                             "pcsbpmtest1"]: #Need to parametrize Service Account IDs
#                 if logger: logger.debug("Caching the Service Account token")
#                 try:
#                     token_service.cache_token(
#                         user_id=user.user_id,
#                         token=input_token,
#                         email=user.user_email,
#                         expires_on=expires_on,
#                         opt_in=user.opt_in
#                     )
#                 except Exception as e:
#                     if logger: logger.warning("Unable to cache token")
#                 # All Checks passed, approve
#                 authorization = "Allow"
#                 request_context = {
#                     'username': user.user_id,
#                     'email': user.user_email,
#                     'opt_in': user.opt_in,
#                     'date_created': user.date_created,
#                     'privileged': user.privileged
#                 }

#                 return authorization, request_context
                
#             try:
#                 # Get the user claims from Graph
#                 graph_start_time = perf_counter()
#                 claims = graph_service.verify_token(access_token=input_token, user_email=email)
#                 graph_end_time = perf_counter()
#                 graph_execution_time = (graph_end_time - graph_start_time) * 1000
#                 # metrics.add_metric(
#                 #     name="MSGraphExecutionTimeMs",
#                 #     unit=MetricUnit.Milliseconds,
#                 #     value=graph_execution_time
#                 # )          
#                 if not claims:
#                     if logger: logger.info("could not verify claims using Graph, rejecting", extra={"user_id": user_id, "user_email": email})
#                     return authorization, request_context
#             except Exception as e:
#                 if logger: logger.exception(f"Error occurred while checking with MS Graph. Error: {str(e)}", stack_info=True)
#                 return authorization, request_context
#             # Check membership in required group
#             if not any(group in REQUIRED_GROUPS for group in claims["groups"]):
#                 # User is not a member of any group
#                 if logger: logger.info("User is not a member of any required group", extra={"user_id": user_id, "user_email": email, "claims": claims})
#                 return authorization, request_context
#             if logger: logger.debug("User is a member atleast one required group")
#             claims["business_vertical"] = claims["groups"][0].split("_")[0]
#             privileged = False
#             # If user is not present in db, create
#             if not user:
#                 if logger: logger.debug("User is not in users db")
#                 user_details = {
#                     "user_id": user_id, 
#                     "user_email": email,
#                     "details": claims,
#                     "opt_in": True,
#                     "privileged": privileged,
#                     "notice_read": False,
#                     "notice_last_read_at": None
#                 }
#                 # If the user is in any privileged groups, default opt_in
#                 if any(group in PRIVILEGED_GROUPS for group in claims["groups"]):
#                     user_details["opt_in"] = False
#                     user_details["privileged"] = not privileged

#                     if logger: logger.debug("User is default opt out because of membership")
#                 if logger: logger.debug("Valid from Graph API, but not in user table", extra={"user": user_details})
#                 user = user_service.create_or_update_user(user_details)
#                 # if user.opt_in:
#                 #     # metrics.add_metric(
#                 #     #     name="NewNormalUserCount",
#                 #     #     unit=MetricUnit.Count,
#                 #     #     value=1
#                 #     # )
#                 # else:
#                 #     # metrics.add_metric(
#                 #     #     name="NewPrivilegedUserCount",
#                 #     #     unit=MetricUnit.Count,
#                 #     #     value=1
#                 #     # )
#             # todo: What if user is present but details changes (how to keep latest data)
#             # Cache the current token
#             if logger: logger.debug("Caching the token")
#             try:
#                 token_service.cache_token(
#                     user_id=user.user_id,
#                     token=input_token,
#                     email=user.user_email,
#                     expires_on=expires_on,
#                     opt_in=user.opt_in
#                 )
#             except Exception as e:
#                 if logger: logger.warning("Unable to cache token")
#             # All Checks passed, approve
#             authorization = "Allow"
#             request_context = {
#               'username': user.user_id,
#               'email': user.user_email,
#               'opt_in': user.opt_in,
#               'date_created': user.date_created,
#               'privileged': privileged
#             }
#             if logger: logger.debug("Token not in cache but valid from graph, accepting", extra={"user_id": user_id, "user_email": email})
#             return authorization, request_context
#         except Exception as e:
#             if logger: logger.exception(f"Error occurred while cache miss workflow. Error: {str(e)}", stack_info=True)
#             return authorization, request_context


def authorize_user(input_token: str, logger=None) -> tuple:

    authorization = "Deny"
    request_context = None
    validationTable = os.getenv("VALIDATION_TABLE_ARN")
    # Initialize service
    token_service = TokenService(logger=logger, token_cache_table=validationTable)
    graph_service = MSGraphService(logger=logger)
    #user_service = UserService(logger=logger, users_table=usersTable)
    if logger: logger.debug("Instantiated services")
    # Validate and extract the token payload
    try:
        payload = token_service.validate_jwt(input_token)
        # print("payload",payload)
        if not payload:
            if logger: logger.debug(f"Invalid Token no payload parsed")
            return authorization, request_context
        # username = payload['upn']
        # username = username.split('@')[0]
        # user_id = username.lower() 
        # email = payload['upn']
        # expires_on = payload['exp']
        # if not user_id or not email or not expires_on:
        #     if logger: logger.debug("Malformed token rejecting")
        #     return authorization, request_context
        # if logger: logger.debug("Extracted email and username", extra={"username": username, "email": email})
        authorization="Allow"
        return authorization,request_context
    except Exception as e:
        if logger: logger.exception(f"Error occurred while validation JWT. Invalid Token. Error: {str(e)}", stack_info=True)
        return authorization, request_context
    # Check if there is a user with the parse details
    #user = user_service.get_user(user_id, email)
    # user = None
    # if user:
    #     # Check current user role validity
    #         # Check priviledge 
    #             # Update opt in
    #                 # update_user
    #                 # update vlaidationTable
    #     pass
    # else:
    #     # Check current user role validity
    #         # Check priviledge 
    #             # Select opt in
    #                 # create_user
    #                 # create vlaidationTable
    #     pass


bearer_token=""
result = authorize_user(input_token=bearer_token)

# print(result)