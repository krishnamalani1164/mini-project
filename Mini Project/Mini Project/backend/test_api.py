import asyncio
from main import app, extract_snapshots, process_document, generate_pdf_report
import os

pdf_path = "uploads/e12447c6-9042-4664-abdf-ace0fa593798_FE - Mumbai  - 19-09-2025.pdf"
kw = "PM Narendra Modi his nepal counterpart shushila karki polls with remain topmost priority of INTERIM"

def test():
    try:
        print("Extracting snapshots...")
        snapshots, match_text = extract_snapshots(pdf_path, kw, "snapshots")
        print(f"Snapshots: {snapshots}")
        print("Processing document...")
        results = process_document(pdf_path, "FE - Mumbai.pdf", kw, match_text)
        results["clippings"] = snapshots
        print("Generating PDF...")
        generate_pdf_report("reports/test_report.pdf", results, kw)
        print("Success!")
    except Exception as e:
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test()
