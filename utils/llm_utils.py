from azure_client import getConnection
from crewai.tools import tool

# @tool("call_llm")
def call_llm(prompt:str):
    """
    Calls the llm by taking the structured prompt and return the llm output as per requested output_format. 
    """
    azure_client,_ = getConnection()  
    detection_response = azure_client.chat.completions.create(
                model="gpt-4o_2024-05-13-pgo-amrs",
                messages=[{"role": "system", "content": """
                    You are an intelligent document extractor.

                    You will receive a structured prompt that contains:
                    - A list of fields to extract
                    - The desired output format (e.g., JSON or Excel)
                    - List of Raw texts of payslip documents (usually extracted via OCR or PDF parsing)

                    Your task is to extract only the requested fields from each payslip content and return the data in the exact format requested (JSON or table-like string for Excel).
                    Do not miss any single payslip, because this is very important data and needs to be extracted from each available document.

                    Important rules:
                    - Do not include fields that were not requested.
                    - Always make sure to find the value of asked fields in document text, If a field is missing in the document, set its value to `null` or `"not found"`.
                    - Do not add any explanations or text around the output.
                    - Do not assume values that aren't clearly present.

                    Respond only with the clean json output — no introduction, no commentary, no ```json or backticks.

                    You will receive the full structured extraction instruction.
                           
                    Output MUST be strictly in JSON format.
                """},
                    {"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=4000
                )
            
    response = detection_response.choices[0].message.content.strip()
    return response