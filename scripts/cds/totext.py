"""Text of one downloaded CDS file: <file>.plumber.txt (pdfplumber, for the parser) and <file>.pypdf.txt
(pypdf layout text, for the AI reader). Excel files are dumped row by row (tab-separated cells)."""

import sys

path = sys.argv[1]
if path.endswith(".pdf"):
    import pdfplumber
    from pypdf import PdfReader

    pages = []
    with pdfplumber.open(path) as pdf:
        for i, page in enumerate(pdf.pages[:120]):
            pages.append(page.extract_text(layout=False) or "")
    open(path + ".plumber.txt", "w").write("\n\f".join(pages))
    try:
        reader = PdfReader(path)
        ptxt = []
        for page in reader.pages[:120]:
            try:
                ptxt.append(page.extract_text(extraction_mode="layout") or "")
            except Exception:
                ptxt.append(page.extract_text() or "")
        open(path + ".pypdf.txt", "w").write("\n\f".join(ptxt))
    except Exception:
        open(path + ".pypdf.txt", "w").write("")
else:
    rows = []
    if path.endswith(".xlsx"):
        import openpyxl

        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        for ws in wb.worksheets:
            rows.append(f"=== SHEET {ws.title}")
            for row in ws.iter_rows(values_only=True):
                cells = ["" if c is None else str(c).strip() for c in row]
                while cells and not cells[-1]:
                    cells.pop()
                if any(cells):
                    rows.append("\t".join(cells))
    else:
        import xlrd

        wb = xlrd.open_workbook(path)
        for ws in wb.sheets():
            rows.append(f"=== SHEET {ws.name}")
            for r in range(ws.nrows):
                cells = [str(c).strip() for c in ws.row_values(r)]
                while cells and not cells[-1]:
                    cells.pop()
                if any(cells):
                    rows.append("\t".join(cells))
    t = "\n".join(rows)
    open(path + ".plumber.txt", "w").write(t)
    open(path + ".pypdf.txt", "w").write(t)
