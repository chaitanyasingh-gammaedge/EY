from dotenv import load_dotenv
load_dotenv()

import boto3
import os
import requests
import re
from bs4 import BeautifulSoup
import urllib.parse
import base64
from defusedxml.ElementTree import fromstring
from datetime import timedelta, datetime
from botocore.config import Config
# from flask import Flask, request, Response, make_response
# from flask_cors import CORS
from threading import Lock
import hashlib
from functools import lru_cache
from datetime import datetime
# from flask import stream_with_context
# from authenticate import check_jwt, validate_jwt


# app = Flask(__name__)
# CORS(app) # Allow CORS for all domains (or configure as needed)

# @app.after_request
def add_cors_headers(response):
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["access-control-allow-credentials"] = "true"
    return response

AWS_ACCESS_KEY_ID = 'YOUR_ACCESS_KEY_ID'
AWS_SECRET_ACCESS_KEY = 'YOUR_SECRET_ACCESS_KEY'
AWS_REGION = 'eu-central-1'  # region specific (should be selected what is selected in aws)
AWS_SESSION_TOKEN = ""
TOKEN_DURATION = os.getenv("TOKEN_DURATION")
ACCOUNT_ID = os.getenv("ACCOUNT_ID")
REGION = os.getenv("REGION")
PROXY_FOR_AWS = os.getenv("PROXY_FOR_AWS")

# Add this before your route definitions
# Cache for synthesized speech
speech_cache = {}
MAX_CACHE_SIZE = 100  # Adjust based on your memory constraints



proxy_configuration = {'https': PROXY_FOR_AWS,'http': PROXY_FOR_AWS}

config = Config(proxies=proxy_configuration)



def generate_token(username: str, password: str, duration: int = 1, p_role_arn: str = None, p_principal_arn: str = None,
                   filename: str = 'account_ids.txt') -> dict:
    sslverification = False
    if not username:
        print("User name required")
        exit(-1)
    session = requests.Session()
    formresponse = session.get('https://ssov4.adpcorp.com/adfs/ls/IdpInitiatedSignOn?loginToRp=urn:amazon:webservices', verify=False)
    idpauthformsubmiturl = formresponse.url
    formsoup = BeautifulSoup(formresponse.text, "lxml")
    payload = {}

    for inputtag in formsoup.find_all(re.compile('(INPUT|input)')):
        name = inputtag.get('name', '')
        value = inputtag.get('value', '')
        if "user" in name.lower():
            payload[name] = username
        elif "email" in name.lower():
            payload[name] = username
        elif "pass" in name.lower():
            payload[name] = password
        else:
            payload[name] = value
    payload["AuthMethod"] = "FormsAuthentication"

    for inputtag in formsoup.find_all(re.compile('(FORM|form)')):
        action = inputtag.get('action')

        loginid = inputtag.get('id')
        if (action and loginid == "loginForm"):
            parsedurl = urllib.parse.urlsplit('https://ssov4.adpcorp.com/adfs/ls/IdpInitiatedSignOn?loginToRp=urn:amazon:webservices')
            idpauthformsubmiturl = parsedurl.scheme + "://" + parsedurl.netloc + action

    # print(f"idpauthformsubmiturl:{idpauthformsubmiturl}")
    response = session.post(
        idpauthformsubmiturl, data=payload, verify=False)

    soup = BeautifulSoup(response.text, "lxml")
    assertion = ''
    for inputtag in soup.find_all('input'):
        if (inputtag.get('name') == 'SAMLResponse'):
            # print(inputtag.get('value'))
            assertion = inputtag.get('value')

    if (assertion == ''):
        print("Response did not contain a valid SAML assertion")
        return None

    awsroles = []
    root = fromstring(base64.b64decode(assertion))
    for saml2attribute in root.iter('{urn:oasis:names:tc:SAML:2.0:assertion}Attribute'):
        if (saml2attribute.get('Name') == 'https://aws.amazon.com/SAML/Attributes/Role'):
            for saml2attributevalue in saml2attribute.iter('{urn:oasis:names:tc:SAML:2.0:assertion}AttributeValue'):
                awsroles.append(saml2attributevalue.text)

    for awsrole in awsroles:
        chunks = awsrole.split(',')
        if 'saml-provider' in chunks[0]:
            newawsrole = chunks[1] + ',' + chunks[0]
            index = awsroles.index(awsrole)
            awsroles.insert(index, newawsrole)
            awsroles.remove(awsrole)

    if p_role_arn is None:
        if len(awsroles) > 1:
            i = 0
            print("Please choose the role you would like to assume:")
            for awsrole in awsroles:
                current_role = return_friendly_name_from_file(
                    awsrole.split(',')[0], filename)
                print('[', i, ']: ', current_role)
                i += 1
            print("Selection: ", end="")
            selectedroleindex = input()

            # Basic sanity check of input
            if int(selectedroleindex) > (len(awsroles) - 1):
                print('You selected an invalid role index, please try again')
                return None

            role_arn = awsroles[int(selectedroleindex)].split(',')[0]
            principal_arn = awsroles[int(selectedroleindex)].split(',')[1]
        else:
            role_arn = awsroles[0].split(',')[0]
            principal_arn = awsroles[0].split(',')[1]
    else:
        role_arn = p_role_arn.strip()
        principal_arn = p_principal_arn.strip()

    # Use the assertion to get an AWS STS token using Assume Role with SAML
    seconds = float(duration) * 3600
    conn = boto3.client('sts', verify=sslverification, config=config)

    token = conn.assume_role_with_saml(
        RoleArn=role_arn, PrincipalArn=principal_arn,
        SAMLAssertion=assertion, DurationSeconds=3600)
    return {'token': token, 'role_arn': role_arn, 'principal_arn': principal_arn, 'region': REGION,
            'account_id': ACCOUNT_ID}
    
    
def get_aws_token():
    # print("USERNAME", os.getenv("SAML_USERNAME"))
    token_config = generate_token(username=os.getenv("SAML_USERNAME"), password=os.getenv("SAML_PASSWORD"), p_principal_arn=os.getenv("SAML_PRINCIPAL_ARN"),
                                p_role_arn=os.getenv("SAML_ROLE_ARN"))

    return {**token_config, "validity": {
        "start": datetime.now(),
        "end":  datetime.now() + timedelta(0, 3600 - 120)
    }}
    
    
    
    

# These are for us english and available in aws


if __name__ == '__main__':
    data1 = get_aws_token()
    print(data1)
    # get_fresh_polly_client()
    # # print(data1)
    # AWS_ACCESS_KEY_ID = data1['token']['Credentials']['AccessKeyId']
    # AWS_SECRET_ACCESS_KEY = data1['token']['Credentials']['SecretAccessKey']
    # AWS_SESSION_TOKEN = data1['token']['Credentials']['SessionToken']
    # app.run(host="0.0.0.0", port=8080, debug=False, )


