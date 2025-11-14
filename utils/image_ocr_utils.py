from datetime import datetime
from crewai.tools import tool
# from aws_lambda_powertools import Logger
import os
import json
from PIL import Image
import io
import shortuuid
import base64
from pdf2image import convert_from_path
import boto3
import time
import pytesseract
from collections import defaultdict
from utils.util import get_ai_client
def upload_file_to_s3(bucket_name, file_name, file_content):
    now_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    file_key = f'{now_str}_{file_name}'
    s3 = boto3.client('s3', region_name='eu-west-3')
    s3.put_object(Bucket=bucket_name, Key=file_key, Body=file_content)

    return f's3://{bucket_name}/{file_key}', file_key

def wait_for_job_completion(job_id):
    next_token= None
    all_blocks=[]
    while True:
        textract = boto3.client('textract', region_name='eu-west-3')
        if next_token:
            response = textract.get_document_text_detection(JobId=job_id,NextToken=next_token)
        else:
            response = textract.get_document_text_detection(JobId=job_id)


        status = response['JobStatus']
        if status in ['SUCCEEDED', 'FAILED']:
            if status=='SUCCEEDED':
                all_blocks.extend(response.get('Blocks',[]))
                while 'NextToken' in response:
                    next_token = response['NextToken']
                    response=textract.get_document_text_detection(JobId=job_id,NextToken=next_token)
                    all_blocks.extend(response.get('Blocks',[]))
            break
        
        next_token= response.get('NextToken')
        time.sleep(2)
    return all_blocks


def extract_text_from_blocks(blocks):
    pages=defaultdict(list)
    for block in blocks:
      page_num = block.get('Page')
      if page_num:
          pages[page_num].append(block)
   
    return pages

# for single page pdf and image
def extract_text_img_aws(textract, file_content: bytes) -> str:
    # logger.debug("Extracting text from AWS Textract")
    textract_data = textract.detect_document_text(Document={'Bytes': file_content})
    # logger.debug("Textract Data", extra={"textract_data": textract_data})
    extracted_text = "\n".join([block['Text'] for block in textract_data['Blocks'] if block['BlockType'] == 'LINE'])
    # logger.debug("Extracted Text", extra={"extracted_text": extracted_text})
    return extracted_text

def extract_text_aws(textract, bucket_name, file_key):
    response = textract.start_document_text_detection(
        DocumentLocation={'S3Object':{
                'Bucket': bucket_name,
                'Name':file_key
        }},
        )
    return response['JobId']


@tool("aws_extractor", result_as_answer=True)
def aws_extractor(folder_path: str,file_type: str):
    """
    Extracts text from images or scanned pdf present in a folder and returns chunked results.
    """
    print("folder_path in aws extractor--->", folder_path)
    print("file_type in aws extractor--->", file_type)
    chunks_page=1
    textract = boto3.client('textract', region_name='eu-west-3')
    bucket_name = "dev-paras-llmocrdocstore-e923eda0"
    images_bytes = []
    file_list = []  
    if os.path.isdir(folder_path):
        file_list = [os.path.join(folder_path, f) for f in os.listdir(folder_path)
                    if os.path.isfile(os.path.join(folder_path, f))]
    else:
        file_list = [folder_path]
    pages_in_chunk = []
    i=0
    all_chunks = {}
    if file_type=="image":
        print("entering image condition")
        entity_map_all = {}
        for img in file_list:
            with open(img,"rb") as f:
                file_content = f.read()
            file_base64 = base64.b64encode(file_content).decode('utf-8')
            file_name= os.path.basename(folder_path)
            extracted_text= extract_text_img_aws(textract,file_content)
            
            #masking of text using DocumentRedactionService
            from redaction_service import DocumentRedactionService
            
            redaction_service = DocumentRedactionService()
            redacted_text, entity_map = redaction_service.redact_text(extracted_text, language="fr")
            
            # Merge entity maps from all pages
            for key, value in entity_map.items():
                if key in entity_map_all:
                    if isinstance(entity_map_all[key], list):
                        entity_map_all[key].append(value)
                    else:
                        entity_map_all[key] = [entity_map_all[key], value]
                else:
                    entity_map_all[key] = value
            
            #masking Till here 
            # pages_in_chunk.append(redacted_text)
            
            i = i+1
             
            all_chunks[i] = redacted_text
            
            print("Pages in chunk: ", all_chunks)
        # all_chunk = json.loads(all_chunks)
        output = {"all_chunks":[all_chunks],
              "entity_maps":entity_map_all}
    # return [all_chunks, entity_map_all, redactor]
        return output
        # return pages_in_chunk
    else:
        folder_path = file_list[0]
        with open(folder_path,"rb") as f:
            file_content=f.read()
        file_base64 = base64.b64encode(file_content).decode('utf-8')
        file_name= os.path.basename(folder_path)


        # S3 File Upload Function Call
        output_s3_path, file_key = upload_file_to_s3(bucket_name, file_name, file_content)        
        suffix = shortuuid.ShortUUID().random(length=8)
        doc_id = f"{file_name}-{suffix}"
        job_id = extract_text_aws(textract, bucket_name, file_key)
        job_result = wait_for_job_completion(job_id)
        entity_map_all = {}
        if job_result:
            extracted_text_blocks = extract_text_from_blocks(job_result)
            page_numbers = sorted(extracted_text_blocks.keys())
            total_pages = len(page_numbers)
            
            for i in range(0, total_pages, chunks_page):
                group = page_numbers[i:i + chunks_page]  # Get n pages at a time
                group_text=[]
                for page in group:
                    for b in extracted_text_blocks[page]:
                        if b['BlockType'] == 'LINE':
                            group_text.append(b['Text'])
                            
                # Apply redaction using DocumentRedactionService
                from redaction_service import DocumentRedactionService
                
                redaction_service = DocumentRedactionService()
                redacted_text, entity_map = redaction_service.redact_text(str(group_text)[1:-1], language="fr")
                
                # Merge entity maps from all chunks
                for key, value in entity_map.items():
                    if key in entity_map_all:
                        if isinstance(entity_map_all[key], list):
                            entity_map_all[key].append(value)
                        else:
                            entity_map_all[key] = [entity_map_all[key], value]
                    else:
                        entity_map_all[key]=value
                pages_in_chunk.append(" ".join(redacted_text))
                
                i = i+1
            
                all_chunks[i] = redacted_text
        # return pages_in_chunk
        # all_chunk = json.loads(all_chunks)
        output = {"all_chunks":[all_chunks],
              "entity_maps":entity_map_all}
    # return [all_chunks, entity_map_all, redactor]
        return output


@tool("python_extractor", result_as_answer=True)
def python_extractor(folder_path: str, file_type:str):
    """
    Extracts text from images or scanned pdf present in a folder and returns chunked results.
    """
    images_bytes = []
    result=[]
    lang:str="eng"
    dpi:int=300
    image_format ="png"
    i=0
    all_chunks = {}
    if file_type=="image":
        file_list=[]
        if os.path.isdir(folder_path):
            file_list=[os.path.join(folder_path,f) for f in os.listdir(folder_path) if os.path.isfile(os.path.join(folder_path,f))]
        else:
            file_list= [folder_path]
        entity_map_all = {}
        for f in file_list:
            with open(f, "rb") as img_file:
                img = Image.open(io.BytesIO(img_file.read()))
                text = pytesseract.image_to_string(img,lang=lang)
                print(text)
                
                logger = Logger()
                entity_map = dict()
                redaction_engine, redactor = get_ai_client(logger) 
                redacted_text, entity_map = redaction_engine.redact_text(text=text, custom_redactor=redactor, language="fr")
                redactor.entity_map = entity_map
                # entity_map_all.update(entity_map)
                for key, value in entity_map.items():
                    if key in entity_map_all:
                        if isinstance(entity_map_all[key], list):
                            entity_map_all[key].append(value)
                        else:
                            entity_map_all[key] = [entity_map_all[key], value]
                    else:
                        entity_map_all[key]=value
                
                result.append(redacted_text)
                i = i+1
             
                all_chunks[i] = redacted_text
            
        print("Pages in chunk: ", all_chunks)
        # all_chunk = json.loads(all_chunks)
        output = {"all_chunks":[all_chunks],
              "entity_maps":entity_map_all}
        # output = {"all_chunks":result,
        #       "entity_maps":entity_map_all}

            
    elif file_type == "pdf_scanned":
        file_list=[]
        print("-Entering Pdf Scanned")
        if os.path.isdir(folder_path):
            file_list=[os.path.join(folder_path,f) for f in os.listdir(folder_path) if os.path.isfile(os.path.join(folder_path,f))]
        else:
            file_list= [folder_path]
        entity_map_all = {}
        for pdf_file in file_list:    
            pages= convert_from_path(pdf_file,dpi=dpi)
            for img in pages:
                bytes_io = io.BytesIO()
                img.save(bytes_io,format=image_format)
                images_bytes.append(bytes_io)
                text = pytesseract.image_to_string(img,lang=lang)
                print(text)
                
                logger = Logger()
                entity_map = dict()
                redaction_engine, redactor = get_ai_client(logger) 
                redacted_text, entity_map = redaction_engine.redact_text(text=text, custom_redactor=redactor, language="fr")
                redactor.entity_map = entity_map
                # entity_map_all.update(entity_map)
                for key, value in entity_map.items():
                    if key in entity_map_all:
                        if isinstance(entity_map_all[key], list):
                            entity_map_all[key].append(value)
                        else:
                            entity_map_all[key] = [entity_map_all[key], value]
                    else:
                        entity_map_all[key]=value
                result.append(redacted_text)
                i = i+1
             
                all_chunks[i] = redacted_text
            
        print("Pages in chunk: ", all_chunks)
        # all_chunk = json.loads(all_chunks)
        output = {"all_chunks":[all_chunks],
              "entity_maps":entity_map_all}
        # output = {"all_chunks":result,
        #       "entity_maps":entity_map_all}
    return output



"""
Authenticate with AD credentials to generate AWS credentials to use with
AWS CLI or other applications that require non interactive logins.  Choose region
and use a local table to show friendly account names
"""
import logging
import re
import sys
import getpass
import configparser
import base64
import xml.etree.ElementTree as ET
from os.path import expanduser
from pathlib import Path
import datetime
from datetime import datetime, timezone
import urllib3
from bs4 import BeautifulSoup
import boto3
import requests
from botocore.config import Config

def start_logging():
    """
    Set logging parameters for the script
    """
    #Choose a log destination and level. Then begin logging
    log_destination = 'terminal'
    if log_destination == 'file':
        logging.basicConfig(level='DEBUG',\
        format='%(asctime)s-%(levelname)s-%(funcName)s()-%(message)s',
        filename='logs/wxc_convert.log'
        )
    else:
        logging.basicConfig(level='INFO',\
        format='%(asctime)s-%(levelname)s-%(funcName)s()-%(message)s'
        )

    #Write all timestamps in UTC.  There has to be a better way to this that is understandable.
    logging.Formatter.formatTime = (lambda self, record,
        datefmt=None: datetime.fromtimestamp(record.created, timezone.utc).isoformat())

def choose_region():
    """
    Choose an AWS region that gets written into the credentials file
    """
    regions = [
        'us-west-2',
        'us-east-1',
        'eu-west-1',
        'other'
    ]
    print(f'Choose a region')
    for count, i in enumerate(regions):
        print(f'[{count}]  {i}')

    selection = input(f'Selection: ')

    try:
        selection = int(selection)
        while True:
            if selection in range(0, len(regions) - 2):
                region = regions[selection]
                break
            elif selection == len(regions) - 1:
                region = input(f'Type the region: ')
                break

            selection = int(input(f'Selection: '))
    except:
        logging.error('Invalid choice')
        sys.exit(0)

    logging.info('Using region: %s', region)
    return region

def get_friendly_name(account_id):
    """
    Return the friendly name of an account based on the number.
    """
    #Put your list here
    account_list = [
        ['aws-scnext-voicearch-nonprod','814370241451'],
        ['aws-scnext-gaisvc-sandbox-nonprod','941546616548']
    ]

    friendly_name = 'unknown'
    for i in account_list:
        if account_id == i[1]:
            friendly_name = i[0]

    return friendly_name

def aws_auth(region_choice):
    """
    Authenticate
    """
    #Hide SSL verification warnings from display
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    #Allow untrusted certs in path (ADP proxy) not to break script
    sslverification = False

    # Default AWS region written to config file
    region = region_choice
    logging.debug('region: %s', region)

    #Expires in 1hr
    expire_in_seconds = 3600

    #default cli output
    outputformat = 'json'

    #The file where this script will store the temp credentials
    awsconfigfile = '/.aws/credentials'

    #The initial URL that starts the authentication process.
    idp_url = 'https://ssov4.adpcorp.com/adfs/ls/IdpInitiatedSignOn?loginToRp=urn:amazon:webservices'
    # idp_url = 'https://ssov3.adpcorp.com/adfs/ls/IdpInitiatedSignOn?loginToRp=urn:amazon:webservices'

    # Get the AD credentials from the user.
    username = input('username: ')
    password = getpass.getpass(prompt='password: ')

    #Append domain if not present
    if '@' not in username and False:
        username += '@esi.ad.adp.com'

    # Initiate session handler
    # session = requests.Session()

    session = requests.Session()
    session.trust_env = False
    session.proxies = None
    formresponse = session.get(idp_url, verify=False)

    #Get the IDP login page
    #formresponse = session.get(idp_url, verify=sslverification)
    # print(formresponse.text)
    formsoup = BeautifulSoup(formresponse.text, 'html.parser')
    payload = {}
    for inputtag in formsoup.find_all(re.compile('(INPUT|input)')):
        name = inputtag.get('name', '')
        value = inputtag.get('value', '')
        if 'user' in name.lower():
            # Make an educated guess that this is the right field for the username
            payload[name] = username
        elif 'email' in name.lower():
            # Some IdPs also label the username field as 'email'
            payload[name] = username
        elif 'pass' in name.lower():
            # Make an educated guess that this is the right field for the password
            payload[name] = password
        else:
            # Simply populate the parameter with the existing value
            payload[name] = value

    #This needs to be set for ssov4 URL to work
    payload['AuthMethod'] = 'FormsAuthentication'

    logging.debug('formresponse.text: %s', formresponse.text)

    #Get the URL target for the POST
    for form_tag in formsoup.find_all('form', {'method': "post"}):
        idpauthformsubmiturl = form_tag['action']
        logging.debug('idpauthformsubmiturl: %s', idpauthformsubmiturl)

    #Submit the credentials to the IDP page and store the response
    logging.info('Before firing ssov4')
    session = requests.Session()
    session.trust_env = False
    session.proxies = None
    response = session.post(idpauthformsubmiturl, data=payload,
                            verify=False)

    logging.info('after firing ssov4')
    logging.debug('Identity response: %s', response.text)

    #Decode the response and extract the SAML assertion
    soup = BeautifulSoup(response.text, features='html.parser')
    assertion = ''

    #Look for the SAMLResponse attribute of the input tag
    for inputtag in soup.find_all('input'):
        # print(inputtag.get('name'))
        if inputtag.get('name') == 'SAMLResponse':
            # print(inputtag.get('value'))
            assertion = inputtag.get('value')

    if assertion == '':
        logging.error('Response did not contain a valid SAML assertion')
        sys.exit(0)

    print('')
    logging.debug('base64 assertion: %s', base64.b64decode(assertion))

    # Parse the returned assertion and extract the authorized roles
    awsroles = []
    root = ET.fromstring(base64.b64decode(assertion))

    for saml2attribute in root.iter('{urn:oasis:names:tc:SAML:2.0:assertion}Attribute'):
        if saml2attribute.get('Name') == 'https://aws.amazon.com/SAML/Attributes/Role':
            for saml2attributevalue in saml2attribute.iter('{urn:oasis:names:tc:SAML:2.0:assertion}AttributeValue'):
                awsroles.append(saml2attributevalue.text)

    # Note the format of the attribute value should be role_arn,principal_arn
    # but lots of blogs list it as principal_arn,role_arn so let's reverse
    # them if needed
    for awsrole in awsroles:
        chunks = awsrole.split(',')
        if 'saml-provider' in chunks[0]:
            newawsrole = chunks[1] + ',' + chunks[0]
            index = awsroles.index(awsrole)
            awsroles.insert(index, newawsrole)
            awsroles.remove(awsrole)

    #Choose a role if more than one exists
    account_selection = False
    if len(awsroles) > 1:
        i = 0
        print('Choose a role')
        for awsrole in awsroles:
            role = awsrole.split(',')[0]
            account = role.split('/')[0].split(':')[4]
            friendly = get_friendly_name(account)
            privelege = role.split('/')[1]
            #print('[', i, ']: ', account, friendly, privelege)
            print('[{:<2s}] {:<14s} {:<34s} {}'.format(str(i),account,friendly,privelege))
            i += 1

        if account_selection is False:
            selectedroleindex = input('Selection: ')
        else:
            selectedroleindex = account_selection

        # Basic sanity check of input
        if int(selectedroleindex) > (len(awsroles) - 1):
            logging.error('You selected an invalid role index. Exiting.')
            sys.exit(0)

        role_arn = awsroles[int(selectedroleindex)].split(',')[0]
        principal_arn = awsroles[int(selectedroleindex)].split(',')[1]

    else:
        role_arn = awsroles[0].split(',')[0]
        principal_arn = awsroles[0].split(',')[1]


    #A proxy should not be needed for this
    proxy_definitions = {}
    #Use the assertion to get an AWS STS token using Assume Role with SAML
    my_config = Config(region_name=region, signature_version='v4',
                    proxies=proxy_definitions)
    conn = boto3.client('sts', verify=True, config=my_config)
    token = conn.assume_role_with_saml(RoleArn=role_arn,
                                    PrincipalArn=principal_arn,
                                    SAMLAssertion=assertion,
                                    DurationSeconds=expire_in_seconds)

    # Write the AWS STS token into the AWS credential file
    home = expanduser("~")
    filename = home + awsconfigfile

    # Create .aws folder if not available
    Path(home + '/.aws').mkdir(parents=True, exist_ok=True)
    logging.debug(f"creds will be in {Path(home + '/.aws')}")
    
    #Make a new config parser object
    config = configparser.ConfigParser()

    #Fill the default section with the new values
    config.add_section('default')
    config.set('default', 'output', outputformat)
    config.set('default', 'region', region)
    config.set('default', 'aws_access_key_id', token['Credentials']['AccessKeyId'])
    config.set('default', 'aws_secret_access_key', token['Credentials']['SecretAccessKey'])
    config.set('default', 'aws_session_token', token['Credentials']['SessionToken'])

    # Write the updated config file
    with open(filename, 'w+', encoding="UTF-8") as configfile:
        config.write(configfile)

    logging.info('AWS token created. Expires at %s', token['Credentials']['Expiration'])
    credential_expires = token['Credentials']['Expiration']

    return config

def main():
    """
    Run the script
    """
    start_logging()
    region = choose_region()
    aws_auth(region)

if __name__ == "__main__":
    main()
