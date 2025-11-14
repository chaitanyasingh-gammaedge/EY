from fastapi import  Request, HTTPException,FastAPI
from fastapi.responses import JSONResponse
from jose import jwt
import requests
import time
import os
import json
from jwt.algorithms import RSAAlgorithm
from jwt import (
    InvalidIssuerError,
    ExpiredSignatureError,
    ImmatureSignatureError,
    InvalidAudienceError,
    InvalidSignatureError,
    DecodeError,)

from logging_config import get_logger

logger = get_logger(__name__)
from dotenv import load_dotenv
load_dotenv()


TENANT_ID = os.getenv("TENANT_ID")
# JWKS_URL = f"https://login.microsoftonline.com/{TENANT_ID}/discovery/v2.0/keys"
JWKS_URL = f"https://login.microsoftonline.com/common/discovery/v2.0/keys"
ISSUER = f"https://login.microsoftonline.com/{TENANT_ID}/v2.0"
AUDIENCE = "https://graph.microsoft.com/v1.0"


# Simple in-memory cache for JWKS keys
_jwks_cache = {"keys": None, "fetched_at": 0}
JWKS_CACHE_TTL = 60 * 60  # 1 hour

def get_jwks():
    now = time.time()
    if _jwks_cache["keys"] and now - _jwks_cache["fetched_at"] < JWKS_CACHE_TTL:
        return _jwks_cache["keys"]
    try:
        resp = requests.get(JWKS_URL, timeout=5)
        resp.raise_for_status()
        keys = resp.json()["keys"]
        _jwks_cache["keys"] = keys
        _jwks_cache["fetched_at"] = now
        print("KEYS:",keys)
        return keys
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Unable to fetch JWKS keys: {str(e)}")


def get_signing_key(kid):
    """Find the signing key in JWKS using the 'kid'."""
    jwks = get_jwks()
    key = next((k for k in jwks if k["kid"] == kid), None)
    if not key:
        raise HTTPException(status_code=401, detail="Unable to find matching key in JWKS")
    print('keys:',key)
    return key

def verify_token(token: str, jwt_options=None, custom_issuer_list=None):
    """Verify the JWT token."""
    try:
        print("Fetching JWKS...")
        jwks = get_jwks()
        print("JWKS fetched:", jwks)

        if not jwt_options:
            jwt_options = {
                "verify_signature": False,
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iat": True,
                "verify_aud": False,
            }

        print("Token:", token)
        # Decode the token header to get the 'kid'
        unverified_header = jwt.get_unverified_header(token)
        print("Token header:", unverified_header)
        kid = unverified_header.get("kid")
        if not kid:
            raise HTTPException(status_code=401, detail="Missing 'kid' in token header")

        # Get the signing key
        print("Fetching signing key for kid:", kid)
        key = get_signing_key(kid)
        print("Signing key:", key)

        # Verify the token
        payload = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            options=jwt_options,
        )
        print("Decoded token:", payload)

        # Check custom issuer list if provided
        if custom_issuer_list and payload["iss"] not in custom_issuer_list:
            raise InvalidIssuerError

        return payload

    except HTTPException as e:
        print(f"HTTPException during token verification: {e.detail}")
        raise e
    except Exception as e:
        print(f"Unexpected error during token verification: {str(e)}")
        raise HTTPException(status_code=401, detail=f"Invalid token: {str(e)}")

async def auth_middleware(request: Request, call_next):
    """Authorization middleware to validate JWT tokens."""
    try:
        auth_header = request.headers.get("Authorization")
        if not auth_header:
            raise HTTPException(status_code=401, detail="Not Authorized")

        # Check if the Authorization header starts with 'Bearer'
        auth_type, _, token = auth_header.partition(" ")
        if auth_type.lower() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Not Authorized")

        # Verify the token
        try:
            verify_token(token)
        except HTTPException as e:
            logger.error(f"Token verification failed: {e.detail}")
            raise e
        except Exception as e:
            logger.error(f"Unexpected error during token verification: {str(e)}")
            raise HTTPException(status_code=500, detail="Internal server error during token verification")

        # Proceed to the next middleware or route handler
        response = await call_next(request)
        return response

    except HTTPException as e:
        logger.error(f"HTTPException raised: {e.detail}")
        raise e
    except Exception as e:
        logger.error(f"Unexpected error in middleware: {str(e)}")
        raise HTTPException(status_code=500, detail="Internal server error in middleware")
    

