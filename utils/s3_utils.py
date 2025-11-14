# import os, json, boto3
# from datetime import datetime
# from typing import List, Dict, Any
# from fastapi import HTTPException
# # from aws_lambda_powertools.event_handler import Response

# class ReadS3Exception(Exception):
#     """
#     A custom error we when file cannot be downloaded
#     """


# class WriteS3Exception(Exception):
#     """
#     A custom error we when file cannot be put to s3
#     """

# def download_doc(key, local_folder_path, bucket, s3=None):
#     file_name_full = key.split("/")[-1]
#     if not os.path.exists(local_folder_path):
#         raise FileNotFoundError(f"The folder {local_folder_path} does not exist")
    
#     to_save_full_path = os.path.join(local_folder_path, file_name_full)
    
#     if os.path.exists(to_save_full_path):
#         os.remove(to_save_full_path)
    
#     if not s3:
#         s3 = boto3.client("s3")
#     try:
#         s3.download_file(bucket, key, to_save_full_path)
#         if os.path.exists(to_save_full_path):
#             return to_save_full_path
#         else:
#             raise ReadS3Exception("Could not save the s3 object to lambda temp directory")
#     except:
#         print("Unable to download the file from s3")
#         raise

# def upload_object_to_s3(key, chunk, bucket, s3=None):
    
#     if not s3:
#         s3 = boto3.client("s3")
#     try:
#         # logger.info("Uploading")
#         s3.put_object(Bucket=bucket, Key=key, Body=json.dumps(chunk))
#     except:
#         print("Unable to put the chunk to s3")
#         raise

# def upload_file_to_s3(bucket_name, file_name, file_content):
#     now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
#     file_key = f'{now_str}_{file_name}'
#     s3 = boto3.client('s3')
#     # Upload the file to S3
#     s3.put_object(Bucket=bucket_name, Key=file_key, Body=file_content)
#     # try:
#     # except Exception as e:
#         #return Response(status_code=500, content_type="application/json", body=json.dumps({"error": "Error uploading file to S3"}))

#     return f's3://{bucket_name}/{file_key}', file_key

import aiohttp
from fastapi import FastAPI, UploadFile, File, HTTPException
from typing import List, Dict, Any
import boto3, uuid, os

app = FastAPI()

class S3Uploader:
    def __init__(self, bucket_name: str, region: str):
        self.bucket_name = bucket_name
        self.s3_client = boto3.client('s3', region_name=region)

    def _generate_s3_key(self, filename: str) -> str:
        # Customize key generation as needed
        return f"{filename}_{uuid.uuid4()}"

    def _generate_presigned_url(self, key: str, expiration: int = 3600) -> str:
        try:
            url = self.s3_client.generate_presigned_url(
                ClientMethod='put_object',
                Params={
                    'Bucket': self.bucket_name,
                    'Key': key,
                },
                ExpiresIn=expiration
            )
            return url
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to generate presigned URL: {str(e)}")

    async def upload_file_to_s3(self, presigned_url: str, file: UploadFile) -> bool:
        # Upload file content to S3 using the presigned URL via HTTP PUT
        try:
            async with aiohttp.ClientSession() as session:
                file_content = await file.read()
                headers = {
                    'Content-Type': file.content_type or 'application/octet-stream'
                }
                async with session.put(presigned_url, data=file_content, headers=headers) as resp:
                    return resp.status == 200 or resp.status == 201
        except Exception:
            return False

    async def process_files(self, files: List[UploadFile]) -> List[Dict[str, Any]]:
        results = []
        for file in files:
            key = self._generate_s3_key(file.filename)
            presigned_url = self._generate_presigned_url(key)
            success = await self.upload_file_to_s3(presigned_url, file)
            results.append({
                "filename": file.filename,
                "s3_key": key,
                "upload_success": success
            })
        return results

# Instantiate uploader with your bucket and region
s3_uploader = S3Uploader(bucket_name=os.getenv("raw_documents"), region="eu-west-3")

@app.post("/upload-files")
async def upload_files(files: List[UploadFile] = File(...)):
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")

    upload_results = await s3_uploader.process_files(files)
    return {"uploadResults": upload_results}