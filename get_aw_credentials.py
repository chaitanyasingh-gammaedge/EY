"""
Authenticate with AD credentials to generate AWS credentials to use with
AWS CLI or other applications that require non interactive logins.  Choose region
and use a local table to show friendly account names
"""
from dotenv import load_dotenv 
import os

load_dotenv()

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


# aws_username = os.getenv("AWS_USERNAME")
aws_username = os.getenv("AWS_USERNAME")
aws_password = os.getenv("AWS_PASSWORD")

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
    # username = input('username: ')
    # password = getpass.getpass(prompt='password: ')
 
    username = os.getenv("AWS_USERNAME")
    password = os.getenv("AWS_PASSWORD")


    
    #Append domain if not present
    if '@' not in username and False:
        username += '@esi.ad.adp.com'

    session = requests.Session()
    session.trust_env = False
    session.proxies = None
    formresponse = session.get(idp_url, verify=False)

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
    account_selection = 1
    if len(awsroles) > 1:
        i = 0
        print('Aws Admins is the Choosen role')
        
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
    conn = boto3.client('sts', verify=False, config=my_config)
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
    # region = choose_region()
    region = "eu-west-3"
    aws_auth(region)

if __name__ == "__main__":
    main()
