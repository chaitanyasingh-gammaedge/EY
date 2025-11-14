from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPBearer
from auth import authorize_user
from fastapi.security import HTTPAuthorizationCredentials


async def authDependency(request:Request):
    logger = None
    print("auth_dependency function called")  
    token = request.headers.get("authorization")  
    # print("Token received:", token)  
    if not token:
        raise HTTPException(status_code=401, detail="Unauthorized: Missing Authorization header")

    # Validate the token using authorize_user
    authorization_status, request_context = authorize_user(input_token=token, logger=logger)
    print("Authorization Status:", authorization_status)
    print("Request Context:", request_context) 

    if authorization_status != "Allow":
        raise HTTPException(status_code=403, detail="Forbidden: Invalid or expired token")
    return True

# from fastapi import Request
# from fastapi.responses import JSONResponse

# async def auth_middleware(request: Request, call_next):
#     """
#     Middleware to validate the Authorization header for all requests.
#     """
#     try:
#         # Extract the Authorization header
#         authorization = request.headers.get("authorization")
#         # if not authorization or not authorization.startswith("Bearer "):
#         #     return JSONResponse(
#         #         status_code=401,
#         #         content={"detail": "Unauthorized: Missing or invalid Authorization header"},
#         #     )

#         # Extract the token
#         token = authorization

#         # Validate the token
#         logger = None  # Replace with your logger instance if needed
#         authorization_status, _ = authorize_user(input_token=token, logger=logger)
#         if authorization_status != "Allow":
#             return JSONResponse(
#                 status_code=403,
#                 content={"detail": "Forbidden: Invalid or expired token"},
#             )

#         # Proceed to the next middleware or endpoint
#         response = await call_next(request)
#         return response

#     except Exception as e:
#         return JSONResponse(
#             status_code=500,
#             content={"detail": f"Internal Server Error: {str(e)}"},
#         )