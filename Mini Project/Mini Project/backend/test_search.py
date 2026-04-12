import fitz
import sys
import io
import pytesseract
from PIL import Image as PILImage
import re

def test_search(pdf_path, keyword):
    print(f"Testing search on {pdf_path}")
    
    clean_words = [re.sub(r'[^\w]', '', w) for w in keyword.split()]
    # Require length >= 6 to filter out common small words
    long_words = sorted(list(set([w for w in clean_words if len(w) >= 6 and w.lower() not in ('target', 'keyword', 'entity', 'minister', 'online', 'about', 'report')])), key=len, reverse=True)
    
    # Strictly limit to top 2 to avoid generic false positives
    core_keywords = long_words[:2]
    print(f"Core Keywords: {core_keywords}")
    
    doc = fitz.open(pdf_path)
    found_rect = None
    found_page_idx = -1
    
    # Priority 0
    if len(keyword) < 50:
        for i, page in enumerate(doc):
            insts = page.search_for(keyword)
            if insts:
                found_rect = insts[0]
                found_page_idx = i
                print(f"Found Priority 0 FULL PHRASE on Page {i}")
                break
                
    # Priority 1: native text
    if not found_rect:
        for word in core_keywords:
            for i, page in enumerate(doc):
                insts = page.search_for(word)
                if insts:
                    found_rect = insts[0]
                    found_page_idx = i
                    print(f"Found Priority 1 TEXT MATCH for '{word}' on Page {i}")
                    break
            if found_rect: break
            
    # Priority 2: OCR
    if not found_rect:
        print("Falling back to OCR")
        for i, page in enumerate(doc):
            if i > 4: 
                print("OCR limit 5 pages")
                break
            pix = page.get_pixmap(matrix=fitz.Matrix(1.5,1.5))
            img = PILImage.open(io.BytesIO(pix.tobytes()))
            ocr_data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
            for word in core_keywords:
                for j, ocr_word in enumerate(ocr_data['text']):
                    if word.lower() in ocr_word.lower() and len(ocr_word) > 4:
                        print(f"Found Priority 2 OCR MATCH for '{word}' in '{ocr_word}' on Page {i}")
                        found_rect = fitz.Rect(ocr_data['left'][j]/1.5, ocr_data['top'][j]/1.5, (ocr_data['left'][j]+ocr_data['width'][j])/1.5, (ocr_data['top'][j]+ocr_data['height'][j])/1.5)
                        found_page_idx = i
                        break
                if found_rect: break
            if found_rect: break
            
    if found_rect:
        print(f"FINAL MATCH on Page {found_page_idx} with rect {found_rect}")
    else:
        print("No match found")
                    
if __name__ == "__main__":
    pdf = "uploads/e12447c6-9042-4664-abdf-ace0fa593798_FE - Mumbai  - 19-09-2025.pdf"
    kw = "Ashwini Vaishnaw - electronics and it minister tell about online gaming act to take effect from oct 1 : Vaishnaw"
    test_search(pdf, kw)
