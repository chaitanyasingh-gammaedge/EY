
import sqlite3

def init_db():
    conn = sqlite3.connect("agent_memory.db")
    c = conn.cursor()
    c.execute("""
    CREATE TABLE IF NOT EXISTS agent_conversations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        sender TEXT NOT NULL,
        content TEXT NOT NULL,
        meeting_id TEXT,
        user_email TEXT,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
    )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS user_conversations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        session_id TEXT NOT NULL,
        sender TEXT NOT NULL,
        message TEXT NOT NULL,
        message_count INTEGER NOT NULL,
        timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)
    """)
    conn.commit()
    conn.close()

# -----

def save_user_message(session_id, message, message_count, sender):
    conn = sqlite3.connect("agent_memory.db")
    c = conn.cursor()
    c.execute("INSERT INTO user_conversations (session_id, message, message_count, sender) VALUES (?, ?, ?, ?)",
              (session_id,message, message_count, sender))
    

    conn.commit()
    conn.close()

# -----

def get_message_count(session_id):
    conn = sqlite3.connect("agent_memory.db")
    c = conn.cursor()
    c.execute("SELECT MAX(message_count) FROM user_conversations WHERE session_id = ?",
              (session_id,))
    
    result = c.fetchone()
    conn.commit()
    conn.close()
    return result[0] if result[0] is not None else 0
# -----

def save_message(session_id, sender, content, meeting_id=None, user_email=None):
    conn = sqlite3.connect("agent_memory.db")
    c = conn.cursor()
    c.execute("INSERT INTO agent_conversations (session_id, sender, content, meeting_id, user_email) VALUES (?, ?, ?, ?, ?)",
              (session_id, sender, content, meeting_id, user_email))
    
    if meeting_id and user_email:
        c.execute("""
            UPDATE agent_conversations
            SET meeting_id = ? , user_email = ?
            WHERE session_id = ?
        """, (meeting_id, user_email, session_id))
    conn.commit()
    conn.close()

# ------

def get_last_agent_messages(session_id):
    conn = sqlite3.connect("agent_memory.db")
    c = conn.cursor()

    c.execute("""
        SELECT sender, content 
        FROM agent_conversations
        WHERE session_id = ? AND sender IN ('EntityExtractorAgent','IntentEntityAgent', 'ClarifierAgent','FormatterAgent')
        ORDER BY timestamp DESC
    """, (session_id,))

    rows = c.fetchall()
    conn.close()

    intent_msg = None
    entity_msg = None
    clarifier_msg = None
    formatter_agent_msg = None

    for sender, content in rows:
        if sender == "EntityExtractorAgent" and not entity_msg:
            entity_msg = content
        if sender == "IntentEntityAgent" and not intent_msg:
            intent_msg = content
        elif sender == "ClarifierAgent" and not clarifier_msg:
            clarifier_msg = content
        elif sender == "FormatterAgent" and not formatter_agent_msg:
            formatter_agent_msg = content

        # Exit early if all are found
        if entity_msg and intent_msg and clarifier_msg and formatter_agent_msg:
            break

    # Return only the non-None values
    # result = tuple(value for value in [entity_msg, intent_msg, clarifier_msg, formatter_agent_msg] if value is not None)
    
    return entity_msg, intent_msg, clarifier_msg, formatter_agent_msg

def fetch_user_message_history(session_id):
    """
    Fetches the entire user message history for the given session ID.

    Args:
        session_id (str): The session ID for which to fetch the message history.

    Returns:
        list[dict]: A list of messages containing message details such as message count, sender, and content.
    """
    conn = sqlite3.connect("agent_memory.db")
    c = conn.cursor()

    try:
        # Query the table for all messages with the given session ID and sender as "user"
        c.execute("""
            SELECT message_count, message, sender, timestamp
            FROM user_conversations
            WHERE session_id = ? AND sender = 'user'
            ORDER BY message_count ASC
        """, (session_id,))

        # Fetch all rows
        rows = c.fetchall()

        # Format the result as a list of dictionaries
        messages = [
            {
                "message_count": row[0],
                "message": row[1],
                "sender": row[2],
                "timestamp": row[3]
            }
            for row in rows
        ]

        return messages

    except Exception as e:
        print(f"Error fetching user message history for session_id {session_id}: {str(e)}")
        return []

    finally:
        conn.close()
 
