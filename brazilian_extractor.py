import re
from datetime import datetime

def extract_brazil_fields(text):
    """
    Extract key fields from Brazilian documents (CPF, RG, DOB, Issuing Authority, Name)
    """
    results = {}

    # CPF (Brazilian taxpayer number)
    cpf_pattern = r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"
    cpfs = re.findall(cpf_pattern, text)
    if cpfs:
        results["CPF"] = list(set(cpfs))

    # RG (Registro Geral - general ID)
    rg_pattern = r"\b\d{2}\.?\d{3}\.?\d{3}-?\d\b"
    rgs = re.findall(rg_pattern, text)
    if rgs:
        results["RG"] = list(set(rgs))

    # Date of Birth (DD/MM/YYYY or DD-MM-YYYY)
    dob_pattern = r"\b\d{2}[/-]\d{2}[/-]\d{4}\b"
    dobs = re.findall(dob_pattern, text)
    if dobs:
        results["Date_of_Birth"] = list(set(dobs))

    #Issuing Authority
    authority_keywords = [
        "SSP", "DETRAN", "IFP", "MINISTÉRIO", "POLÍCIA FEDERAL",
        "INSS", "SSP-SP", "SSP-RJ", "SSP-BA", "SSP-MG"
    ]
    
    authorities = [word for word in authority_keywords if word in text.upper()]
    if authorities:
        results["Issuing_Authority"] = list(set(authorities))

    # Name extraction (simple heuristic)
    # Look for patterns like "Nome:", "Nome do Titular:", "Nome Completo:"
    name_pattern = r"(?:Nome|Nome do Titular|Nome Completo)\s*[:\-]\s*([A-Z][A-Za-zÀ-ÿ\s]+)"
    names = re.findall(name_pattern, text)
    if names:
        results["Name"] = [n.strip() for n in names]

    return results

def validate_brazil_data(fields):
    """
    Validate extracted fields according to Brazilian document rules.
    """
    validation = {}

    #Validate CPF
    def is_valid_cpf(cpf):
        cpf = re.sub(r"[^0-9]", "", cpf)
        if len(cpf) != 11 or cpf == cpf[0] * 11:
            return False
        for i in range(9, 11):
            value = sum(int(cpf[num]) * ((i + 1) - num) for num in range(0, i))
            check = ((value * 10) % 11) % 10
            if check != int(cpf[i]):
                return False
        return True

    if "CPF" in fields:
        validation["CPF"] = [cpf for cpf in fields["CPF"] if is_valid_cpf(cpf)]

    # Validate RG format (basic length check)
    if "RG" in fields:
        validation["RG"] = [rg for rg in fields["RG"] if len(re.sub(r"\D", "", rg)) >= 7]

    # Validate Date of Birth (real calendar date)
    if "Date_of_Birth" in fields:
        valid_dobs = []
        for dob in fields["Date_of_Birth"]:
            try:
                datetime.strptime(dob, "%d/%m/%Y")
                valid_dobs.append(dob)
            except ValueError:
                try:
                    datetime.strptime(dob, "%d-%m-%Y")
                    valid_dobs.append(dob)
                except ValueError:
                    continue
        validation["Date_of_Birth"] = valid_dobs

    # Issuing authority is keyword-based (already trusted)
    if "Issuing_Authority" in fields:
        validation["Issuing_Authority"] = fields["Issuing_Authority"]

    # Name validation (not empty and longer than 3 chars)
    if "Name" in fields:
        validation["Name"] = [n for n in fields["Name"] if len(n) > 3]

    return validation
