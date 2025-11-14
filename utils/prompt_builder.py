def build_extraction_prompt(user_instruction_json, text_list):

    output_format = user_instruction_json.get('output_format',"json")

    if output_format.lower() == 'json':
        prompt_template = f"""Extract the following fields given by user: {user_instruction_json.get('fields_to_extract',["all possible fields"])}
                            Return the result strictly in JSON format only.

                            There can be any type of document text i.e. id card, liscense, payslip, etc. , you need to extract the fields which are given by user as above. 
                            
                            Only in case of Spanish Payslip, Structure your response like below example with only the fields given by user and use actual column names in place of column_name in example. :

                            [
                            {{
                                "employee_name": <value>,
                                "dni": <value>,
                                "period": <value>,
                                .,
                                .
                                "concepto":{{
                                    Salario Base: <value>,
                                    Plus Convenio: <value>,
                                    column_name: <value>,
                                    column_name: <value>,
                                    column_name: <value>,
                                    . ,
                                    . ,
                                    .,
                                    .
                                    }}
                             }}
                            ]

                            Otherwise provide output in json as per the given document text and fields to extract. 

                            Do not include explanations, backticks, or markdown. Only return clean JSON.

                        Text to process:
                        {text_list}"""
        
    else:
        prompt_template = f"""Extract the following fields: {user_instruction_json.get('fields_to_extract',["all possible fields"])}
                            Return the result strictly in JSON format only. Structure your response like this with the fields given by user and use actual column names in place of column_name in example.
                            
                            [
                            {{
                                "employee_name": <value>,
                                "dni": <value>,
                                "period": <value>,
                                .,
                                .   
                                 "concepto":{{
                                    Salario Base: <value>,
                                    Plus Convenio: <value>,
                                    column_name: <value>,
                                    column_name: <value>,
                                    column_name: <value>,
                                    . ,
                                    . ,
                                    .,
                                    .
                                    }}
                             }}
                            ]

                            Output must be always a flat json, should not have nested values.
                        Text to process:
                        {text_list}"""
    
    return prompt_template
    

# def build_extraction_prompt(user_instruction_json, text_list):
#     """
#     Builds the structured extraction prompt for LLM.
#     Handles both JSON and Excel requests, and enforces Concepto/Earnings table extraction.
#     """

#     output_format = user_instruction_json.get("output_format", "json").lower()
#     fields = user_instruction_json.get("fields_to_extract", ["all possible fields"])

#     # Common extraction rules
#     base_rules = """
#     Extraction rules:
#     - Always include all rows from salary/earnings tables.
#       * For Spanish payslips: use CONCEPTO / DEVENGOS / DEDUCCIONES
#       * For English payslips: use Description / Earnings / Deductions
#     - Preserve the exact row text (do not translate Concepto/Description).
#     - Do not skip rows; if a value is missing, return null.
#     - Numbers must be copied exactly as shown (e.g., keep commas, decimals).
#     - Always return 'conceptos' as an array of rows, even if empty.
#     """

#     if output_format == "json":
#         prompt_template = f"""
#         Extract the following fields: {fields}

#         {base_rules}

#         Return the result strictly in JSON format like this:
#         {{
#           "records": [
#             {{
#               "employee_name": string|null,
#               "dni": string|null,
#               "period": string|null,
#               "conceptos": [
#                 {{
#                   "concepto": string,
#                   "devengos": string|number|null,
#                   "deducciones": string|number|null
#                 }}
#               ]
#             }}
#           ]
#         }}

#         Do not include explanations, backticks, or markdown. Only return clean JSON.

#         Text to process:
#         {text_list}
#         """

#     else:  # Excel case
#         prompt_template = f"""
#         Extract the following fields: {fields}

#         {base_rules}

#         Return the result as a flat table that can be directly converted into a pandas DataFrame
#         and saved with pd.to_excel(). Each row should be a dictionary with consistent keys.

#         Example row:
#         {{
#           "employee_name": "...",
#           "dni": "...",
#           "period": "...",
#           "concepto": "...",
#           "devengos": "...",
#           "deducciones": "..."
#         }}

#         Text to process:
#         {text_list}
#         """

#     return prompt_template.strip()
