from dotenv import load_dotenv
load_dotenv()

import boto3
import json
import time
import os
import logging
import uuid
import asyncio
from aiobotocore.session import get_session
# from AWS_Token import get_aws_token
from AWS.AWS_Token import get_aws_token
from typing import Optional,Dict,Tuple,List

from textractcaller.t_call import call_textract, Textract_Features, QueriesConfig, Query
import trp as textract_parser
import trp.trp2 as textract_parser_v2
from botocore.config import Config

import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


logger=logging.getLogger()
logging.basicConfig(level=logging.INFO)

proxy_configuration = {'https':os.getenv("PROXY_HTTPS"),'http':os.getenv("PROXY_HTTP")}
config = Config(proxies=proxy_configuration, retries={'max_attempts': 10, 'mode': 'standard'},connect_timeout=50, read_timeout=60)


creds=get_aws_token()
aws_access_key_id=creds['token']['Credentials']['AccessKeyId']
aws_secret_access_key=creds['token']['Credentials']['SecretAccessKey']
aws_session_token=creds['token']['Credentials']['SessionToken']
class AWSTextractService:
    def __init__(self,s3_bucket=os.getenv("s3_bucket_name"), region_name="eu-west-3"):
        self.s3_bucket =s3_bucket
        self.region_name=region_name
    
    async def retry_async(self,func,retries=3,delay=5,*args, **kwargs):
        for attempt in range(retries):
            try:
                return await func(*args,**kwargs)
            except Exception as e:
                if attempt < retries -1:
                    logger.warning(f"Retry {attempt+1}/{retries} after error: {e}")
                    await asyncio.sleep(delay)
                else: 
                    logger.error(f"All retries failed: {e}")
                    raise
           
    async def upload_file(self,file_path:str)-> Optional[Tuple[str,str]]:
        file_extension = file_path.split('.')[-1].lower()
        obj_name = f"{format(uuid.uuid4())}.{file_extension}"
        session = get_session()
        async with session.create_client(
                's3',
                region_name=self.region_name,
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
                aws_session_token=aws_session_token,
                verify=False,
                config=config
            ) as s3_client:
            
            try:      
                with open(file_path, "rb") as f:
                    file_bytes = f.read()
                    await s3_client.put_object(Bucket=self.s3_bucket, Key=obj_name, Body=file_bytes)
                logger.info(f"Uploaded {file_path} to s3://{self.s3_bucket}/{obj_name}")
                # print("obj_name :",obj_name)
                # print("file_extension :",file_extension)
                return obj_name,file_extension
            except Exception as e:
                logger.error(f"Error uploading file to S3: {e}")
                return None
            
    async def delete_file_s3(self,obj_name:str):
        session=get_session()
        async with session.create_client(
            's3',
            region_name=self.region_name,
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
                aws_session_token=aws_session_token,
                verify=False,
                config=config
            ) as s3_client:
            try:
                await s3_client.delete_object(Bucket=self.s3_bucket, Key=obj_name)
                logger.info(f"Deleted {obj_name} from s3:// {self.s3_bucket}")
            except Exception as e:
                logger.warning(f"Could not delete {obj_name} from s3:{e}")
        

    async def extract_text(self, file_path:str) -> str:
        obj_name=None
        try:
            
            result=await self.upload_file(file_path)
            # print("result",result)
            # print("S3 bucket:", self.s3_bucket)
            # print("Region:", self.region_name)

            if not result:
                return json.dumps({
                    "filename": os.path.basename(file_path),
                    "total_pages": 0,
                    "pages": []
                })
            obj_name,file_extension=result
            session = get_session()
            async with session.create_client(
                'textract',
                region_name=self.region_name,
                aws_access_key_id=aws_access_key_id,
                aws_secret_access_key=aws_secret_access_key,
                aws_session_token=aws_session_token,
                verify=False,  
                config=config
            ) as textract_client: 
                if file_extension in ["pdf","tiff"]:   
                    start_time=time.time()

                    print("file extension",file_extension)    

                    try:
                        print("before response")
                        
                        response = await self.retry_async(textract_client.start_document_text_detection,retries=3,
                        delay=5,DocumentLocation={'S3Object': {"Bucket":self.s3_bucket,"Name":obj_name}})
                        # response=call_textract(input_document=f"s3://{self.s3_bucket}/{obj_name}",features=[],
                        #                       boto3_textract_client=textract_client,
                        #                       force_async_api=".pdf" in file_path.lower(),
                        #                       job_done_polling_interval=0.3,queries_config=None
                        #                       )
                        # print("response",response)
                        job_id=response['JobId']
                        print("jobis",job_id)
                        logger.info(f"Started Textract job:{job_id}")

                        
                        while True:
                            result=await textract_client.get_document_text_detection(JobId=job_id)
                            # print("resultdata:",result)
                            status=result["JobStatus"]
                            print(f"Job staus:{status}")
                            print("nexttoken",result.get("NextToken", None))

                            if status =="SUCCEEDED":
                                blocks=result.get("Blocks",[])
                                next_token=result.get("NextToken",None)
                                while next_token:
                                    next_result=await self.retry_async(textract_client.get_document_text_detection,retries=5,delay=10,JobId=job_id, NextToken=next_token)
                                    blocks.extend(next_result.get("Blocks",[]))
                                    next_token=next_result.get("NextToken",None)
                                page_lines = {}
                                for block in blocks:
                                    if block["BlockType"]=='LINE':
                                        page_num=block.get("Page",1)
                                        if page_num not in page_lines:
                                            page_lines[page_num]=[]
                                        page_lines[page_num].append(block["Text"])
                                if not page_lines:
                                    logger.warning(f"No LINE blocks found for {file_path}")
                                    await self.delete_file_s3(obj_name)
                                    return json.dumps({
                                        "filename": os.path.basename(file_path),
                                        "total_pages": 0,
                                        "pages": []
                                    })
                                document = [
                                    {
                                        "page_number": page_num,
                                        "text": "\n".join(lines)
                                    }
                                    for page_num, lines in sorted(page_lines.items())
                                ]
                                page_count = len(document)
                                await self.delete_file_s3(obj_name)
                                print("processing time for textract:",time.time()-start_time)
                                return json.dumps({
                                    "filename": os.path.basename(file_path),
                                    "total_pages": page_count,
                                    "pages": document
                                })

                            elif status=="FAILED":
                                logger.error(f"Textract job {job_id} failed")
                                await self.delete_file_s3(obj_name)
                                return json.dumps({
                                    "filename": os.path.basename(file_path),
                                    "total_pages": 0,
                                    "pages": []
                                })
                            elif time.time() - start_time>300:
                                logger.error(f"textract job {job_id} timed out")
                                await self.delete_file_s3(obj_name)
                                return json.dumps({
                                    "filename": os.path.basename(file_path),
                                    "total_pages": 0,
                                    "pages": []
                                })
                            await asyncio.sleep(0.5)                      
                    except Exception as e:
                        logger.error(f"Error extracting text from PDF/TIFF: {e}")
                        if obj_name:
                            await self.delete_file_s3(obj_name)
                        return json.dumps({
                            "filename": os.path.basename(file_path),
                            "total_pages": 0,
                            "pages": []
                        })

                elif file_extension in ["jpg", "jpeg", "png"]:
                    try:
                        with open(file_path, "rb") as f:
                            image_bytes = f.read()
                        response = await self.retry_async(textract_client.detect_document_text,retries=3,
                            delay=10,Document={'Bytes': image_bytes})
                        page_content = ""
                        for block in response.get('Blocks', []):
                            # print("block",block)
                            if block['BlockType'] == 'LINE':
                                page_content += block['Text'] + "\n"
                        print("text length",len(page_content))
                        # print("text----------",text)
                        await self.delete_file_s3(obj_name)
                        return json.dumps({
                            "filename": os.path.basename(file_path),
                            "total_pages": 1,
                            "pages": [
                                {
                                    "page_number": 1,
                                    "text": page_content.strip()
                                }
                            ]
                        } )
                    except Exception as e:
                        logger.error(f"Error extracting text from image: {e}")
                        if obj_name:
                            await self.delete_file_s3(obj_name)
                        return json.dumps({
                            "filename": os.path.basename(file_path),
                            "total_pages": 0,
                            "pages": []
                        })
                else:
                    logger.error("Unsupported file type for Textract.")
                    if obj_name:
                        await self.delete_file_s3(obj_name)
                    return json.dumps({
                        "filename": os.path.basename(file_path),
                        "total_pages": 0,
                        "pages": []
                    })
        except Exception as e:
            logger.error(f"Unexpected error in extract_text: {e}")
            if obj_name:
                await self.delete_file_s3(obj_name)
            return json.dumps({
                "filename": os.path.basename(file_path),
                "total_pages": 0,
                "pages": []
            })
        
   
    async def extract_files_text(self,file_paths:List[str])->List[dict]:
        
        tasks=[self.extract_text(file_path) for file_path in file_paths]
        results=await asyncio.gather(*tasks)
        return results
    

async def main():
    service=AWSTextractService()
    SAMPLE_FILES=[r"C:/Users/uprevika/Downloads/C-10549980463.pdf"]
    # SAMPLE_FILES=[r"C:\Users\ESkardekas\Documents\olympus\Samples\Sample_PS.pdf",r"C:/Users/uprevika/Downloads/C-10549980463.pdf"]
    text=await service.extract_files_text(SAMPLE_FILES)
if __name__ == "__main__":
    asyncio.run(main())