from openpyxl import Workbook
from openpyxl.styles import NamedStyle, Font
from io import BytesIO
import pandas as pd

def json_list_to_excel_bytes_openpyxl(rows):
    print("coming in excel function")
    wb = Workbook()
    ws = wb.active
    ws.title = "extraction_data"
    df = pd.json_normalize(rows, sep=".").fillna("")

    # create style
    header_style = NamedStyle(name="header_style")
    header_style.font = Font(bold=True)
    if "header_style" not in wb.named_styles:
        wb.add_named_style(header_style)

    # write header
    ws.append(list(df.columns))
    for cell in ws[1]:
        cell.style = "header_style"

    # write rows
    for row in df.itertuples(index=False, name=None):
        ws.append(row)

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return buffer.getvalue() 