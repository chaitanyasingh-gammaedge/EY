# from db_utils.sqlite_utils import get_message_count, save_user_message
from db_utils.dynamo_utils import get_message_count, save_user_message

def handle_user_message(session_id, message, sender):
    # print("message----",message)
    # print("sender----",sender)
    print("calling handle user message function----------------------------", session_id, message, sender)
    last_count = get_message_count(session_id) if session_id else 0
    new_count = last_count + 1

    save_user_message(session_id, message, new_count, sender)

    return new_count