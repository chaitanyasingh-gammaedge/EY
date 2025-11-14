import boto3
from datetime import datetime, UTC
from boto3.dynamodb.conditions import Key

from services.encryption_service import process_chat_on_write, process_message_on_write

from decimal import Decimal
from dotenv import load_dotenv 
import os

load_dotenv()

CHATS_TABLE = os.getenv("CHATS_TABLE")
ENCRYPTED_CHATS_TABLE = os.getenv("ENCRYPTED_CHATS_TABLE")
MESSAGES_TABLE = os.getenv("MESSAGES_TABLE")
ENCRYPTED_MESSAGES_TABLE = os.getenv("ENCRYPTED_MESSAGES_TABLE")
AGENT_CONVERSATIONS_TABLE = os.getenv("AGENT_CONVERSATIONS_TABLE")
USER_CONVERSATIONS_TABLE = os.getenv("USER_CONVERSATIONS_TABLE")
USERS_TABLE = os.getenv("USERS_TABLE")

dynamodb = boto3.resource("dynamodb", region_name = 'eu-west-3')


def create_user_conversations_table():
    dynamodb.create_table(
        TableName = USER_CONVERSATIONS_TABLE,
        KeySchema = [
            {'AttributeName': 'session_id', 'KeyType':'HASH'},
            {'AttributeName': 'message_count', 'KeyType':'RANGE'}
        ],
        AttributeDefinitions = [
            {'AttributeName': 'session_id', 'AttributeType':'S'},
            {'AttributeName': 'message_count', 'AttributeType':'N'}
        ],
        ProvisionedThroughput = {
            'ReadCapacityUnits':10, 'WriteCapacityUnits':10
        }
    )

def create_agent_conversations_table():
    dynamodb.create_table(
        TableName = AGENT_CONVERSATIONS_TABLE,
        KeySchema = [
            {'AttributeName': 'session_id', 'KeyType':'HASH'},
            {'AttributeName': 'timestamp', 'KeyType':'RANGE'}
        ],
        AttributeDefinitions = [
            {'AttributeName': 'session_id', 'AttributeType':'S'},
            {'AttributeName': 'timestamp', 'AttributeType':'S'}
        ],
        ProvisionedThroughput = {
            'ReadCapacityUnits':10, 'WriteCapacityUnits':10
        }
    )

# create_user_conversations_table()
# create_agent_conversations_table()

# -------


def get_epoc_timestamp():
    now = datetime.now(UTC)
    timestamp = now.timestamp()
    return Decimal(str(timestamp))


def create_chat(session_id, user_id, opt_in):
    try:
        chat = {
            'chat_id': session_id,
            'folder_id': "",
            'turn_id': "",
            'user_id': user_id,
            "model_id": "q23w",
            "llm_name": "GPT-4o",
            'document_id': [],
            'chat_title': "Meeting Scheduler Agent",
            "messageCount": 1,
            'created_at': get_epoc_timestamp(),
            "is_favorite":False,
            "lastMessageAt": get_epoc_timestamp(),
            "last_updated_at": get_epoc_timestamp(),
            "opt_in":opt_in
        }

        if opt_in:
            table = dynamodb.Table(CHATS_TABLE)
            
        else:
            table = dynamodb.Table(ENCRYPTED_CHATS_TABLE)
            chat = process_chat_on_write(chat)
    
        table.put_item(Item=chat,
        ConditionExpression='attribute_not_exists(chat_id)'
        )
        print(f"Chat created for chat_id {session_id}")
    except Exception as e:
        print("Chat with this session_id already exists, Skipped Creation", str(e))

def update_chat_metadata(session_id, user_id, opt_in, new_message_count):
    print("update_chat_metadata called--------------------")
    if opt_in:
        table = dynamodb.Table(CHATS_TABLE)
    else:
        table = dynamodb.Table(ENCRYPTED_CHATS_TABLE)

    response = table.update_item(
        Key={
            'chat_id': session_id,
            'user_id': user_id
        },
        UpdateExpression="SET messageCount = :mc, lastMessageAt = :lma, last_updated_at = :lua",
        ExpressionAttributeValues={
            ':mc': Decimal(str(new_message_count)),
            ':lma': get_epoc_timestamp(),
            ':lua': get_epoc_timestamp()
        },
        ReturnValues="UPDATED_NEW"
    )

    return response

def create_message(session_id, message, message_count, sender, timestamp, user_email, opt_in, user_id):
    try:
        message = {
            'chat_id': session_id,
            "message_id": message_count,
            "aigw_response_time":0,
            "average_score":0,
            "client_acquire_time":0,
            "completion_time":0,
            "country":"",
            "department":"",
            "feedback_categories": [],
            "feedback_text": None,
            "group":[ "ESI_Agent_Assist_User"],
            "input_tokens":0,
            "job_id":None,
            "max_score":0,
            "message_related_document": None,
            "message_text":message,
            "min_score": 0,
            "output_tokens":0,
            "query_embedding_time":0,
            "query_redaction_time": 0,
            "retrieved_chunk_count":0,
            "sender": sender,
            "started_at":get_epoc_timestamp(),
            "timestamp": timestamp,
            "tokens_used":0,
            "total_processing_time":Decimal(str(1.097774982452392578125)),
            "turn_id": "3GqEc6M4rtjHAr4D4",
            "upvote": None,
            "user_email": user_email

        }
        if opt_in:
            table = dynamodb.Table(MESSAGES_TABLE)
        else:
            table = dynamodb.Table(ENCRYPTED_MESSAGES_TABLE)
            message = process_message_on_write(message, user_id)

        table.put_item(Item=message)

        print(f"Message created for chat_id {session_id}")
    except Exception as e:
        print("Chat with this session_id already exists, Skipped Creation", str(e))

# -------

def save_user_message(session_id, message, message_count, sender):
    table = dynamodb.Table(USER_CONVERSATIONS_TABLE)

    table.put_item(Item={
        'session_id': session_id,
        "message_count": message_count,
        'message': message,
        'sender': sender,
        'timestamp': datetime.now().isoformat()
    })

# -------

def save_message(session_id, sender, content, meeting_id=None, user_email=None):
    # print("function save_message called--->", session_id, sender, content)
    table = dynamodb.Table(AGENT_CONVERSATIONS_TABLE)

    table.put_item(Item={
        'session_id': session_id,
        'content': content,
        'sender': sender,
        'timestamp': datetime.now().isoformat(),
        'meeting_id': meeting_id or '',
        'user_email': user_email or ''
    })

# -------

def get_message_count(session_id):
    table = dynamodb.Table(USER_CONVERSATIONS_TABLE)

    response = table.query(
        KeyConditionExpression=Key('session_id').eq(session_id),
        ProjectionExpression='message_count'
    )
    items = response.get('Items', [])

    return max(item['message_count'] for item in items) if items else 0


# -------

def get_last_agent_messages(session_id):
    print("function get_last_agent_messages called--->", session_id)
    table = dynamodb.Table(AGENT_CONVERSATIONS_TABLE)

    intent_msg = None
    clarifier_msg = None
    entity_msg = None
    formatter_msg = None

    if session_id is not None:
        response = table.query(
        KeyConditionExpression=Key('session_id').eq(session_id),
        ScanIndexForward=False,
        Limit=10
        )
        rows = response.get('Items', [])
        for item in rows:
            sender = item.get('sender')
            content = item.get('content')

            if sender == "IntentEntityAgent" and not intent_msg:
                intent_msg = content
            elif sender == "ClarifierAgent" and not clarifier_msg:
                clarifier_msg = content
            if sender == "EntityExtractorAgent" and not entity_msg:
                entity_msg = content
            elif sender == "FormatterAgent" and not formatter_msg:
                formatter_msg = content

            # Exit early if both found
            if intent_msg and clarifier_msg and entity_msg and formatter_msg:
                break

    return intent_msg, clarifier_msg,entity_msg,formatter_msg

def fetch_user_message_history_old(session_id):
    """
    Fetches the entire user message history for the given session ID.

    Args:
        session_id (str): The session ID for which to fetch the message history.

    Returns:
        list[dict]: A list of messages containing message details such as message count, sender, and content.
    """
    table = dynamodb.Table(USER_CONVERSATIONS_TABLE)

    try:
        # Query the table for all messages with the given session ID and sender as "user"
        response = table.query(
            KeyConditionExpression=Key('session_id').eq(session_id) & Key('sender').eq('user'),
            ProjectionExpression='message_count, message, sender, timestamp',
            ScanIndexForward=True  # Fetch messages in ascending order of message_count
        )

        # Extract and return the items (messages)
        messages = response.get('Items', [])
        return messages

    except Exception as e:
        print(f"Error fetching user message history for session_id {session_id}: {str(e)}")
        return []

def fetch_user_message_history(session_id):
    print("session id -----",session_id)
    """
    Fetches the entire user message history for the given session ID.

    Args:
        session_id (str): The session ID for which to fetch the message history.

    Returns:
        list[dict]: A list of messages containing message details such as message count, sender, and content.
    """
    table = dynamodb.Table(USER_CONVERSATIONS_TABLE)

    try:
        # Use a scan to filter by session_id
        response = table.scan(
            FilterExpression=Key('session_id').eq(session_id)& Key('sender').eq('user'),
            ProjectionExpression='#mc, message, sender, #ts',
            ExpressionAttributeNames={
                '#mc': 'message_count',  # Alias for message_count
                '#ts': 'timestamp'      # Alias for timestamp
            }
        )

        # Extract and return the items (messages)
        # print(response)
        messages = response.get('Items', [])
        # print("user history fetched-----------------",messages)
        return messages

    except Exception as e:
        print(f"Error fetching user message history for session_id {session_id}: {str(e)}")
        return []
    


def get_optin_value(user_id: str, user_email: str) -> bool:
    table = dynamodb.Table(USERS_TABLE)
    try:
        response = table.get_item(Key={'user_id': user_id, "user_email": user_email})

        if "Item" not in response:
            print(f"User {user_id} not found.")
            return None

        return response["Item"].get("opt_in", None)
    except Exception as e:
        print(f"Error Fetching  opt_in for {user_id} : {e}")
        return None