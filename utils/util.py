import os
from utils.redaction import RAGCustomRedactor  #To read
from utils.cloud_service import RedactionClient, LLMClient

def get_ai_client(logger):
    
    redaction_engine = RedactionClient.get_redaction_client(logger)
    # print("before")
    # # cert_path = os.path.join("/opt/data", "ADP_Internal_Root_CA_GN2.pem")
    # cert_path = os.path("ADP_Internal_Root_CA_GN2.pem")
    # aigw_client = LLMClient.get_llm_client(cert_path)
    # print("after")
    redactor = RAGCustomRedactor(
        redaction_config={
            "mask_character": "X",
            "confidence_threshold": 0.5,
        },
        entity_map=dict(),
    )
    
    # print("redactionengine- ", redaction_engine, "b",  redactor)
    return redaction_engine, redactor


