from typing import List, Dict, Any
from io import BytesIO
import pandas as pd

def create_excel(rows):
    if not rows:
        rows=[{}]

    df = pd.json_normalize(rows, sep=".")

    df = df.where(pd.notnull(df), "")

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="xlsxwriter") as writer:

        df.to_excel(writer, index=False, sheet_name="extraction_data")
        wb = writer.book
        ws = writer.sheets['extraction_data']
        header_fmt = wb.ad