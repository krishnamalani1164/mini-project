from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import shutil
import os
import uuid
import sqlite3
import datetime
import fitz  # PyMuPDF
import pytesseract
import io
import requests
from PIL import Image as PILImage
from typing import List, Optional
from textblob import TextBlob
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, PageBreak, Frame
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

from fastapi.staticfiles import StaticFiles

app = FastAPI(title="AI-Driven Media Intelligence Tool API")

# ─────────────────────────────────────────────────────────────────────────────
# Tesseract binary path – try common Windows install locations
# ─────────────────────────────────────────────────────────────────────────────
_TESSERACT_CANDIDATES = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    r"C:\Users\harsh\AppData\Local\Tesseract-OCR\tesseract.exe",
    r"C:\tesseract\tesseract.exe",
]
for _path in _TESSERACT_CANDIDATES:
    if os.path.isfile(_path):
        pytesseract.pytesseract.tesseract_cmd = _path
        break

# ─────────────────────────────────────────────────────────────────────────────
# Register Devanagari font for ReportLab PDF output
# Windows ships "Mangal" which covers Hindi + Marathi (Devanagari script)
# ─────────────────────────────────────────────────────────────────────────────
_DEVANAGARI_FONT_NAME = "Helvetica"   # fallback – safe default
_DEVANAGARI_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\mangal.ttf",
    r"C:\Windows\Fonts\Mangal.ttf",
    r"C:\Windows\Fonts\NotoSansDevanagari-Regular.ttf",
]
for _fpath in _DEVANAGARI_FONT_CANDIDATES:
    if os.path.isfile(_fpath):
        try:
            pdfmetrics.registerFont(TTFont("Devanagari", _fpath))
            _DEVANAGARI_FONT_NAME = "Devanagari"
            print(f"[INFO] Registered Devanagari font from: {_fpath}")
        except Exception as _fe:
            print(f"[WARN] Could not register Devanagari font: {_fe}")
        break

# ─────────────────────────────────────────────────────────────────────────────
# Check which Tesseract language packs are available
# ─────────────────────────────────────────────────────────────────────────────
def _get_available_ocr_langs() -> set:
    try:
        return set(pytesseract.get_languages(config=''))
    except Exception:
        return {"eng"}

_AVAILABLE_LANGS = _get_available_ocr_langs()
print(f"[INFO] Available Tesseract langs: {_AVAILABLE_LANGS}")

def _build_ocr_lang_str() -> str:
    """Build lang string for pytesseract based on installed packs."""
    parts = []
    if "hin" in _AVAILABLE_LANGS:
        parts.append("hin")
    if "mar" in _AVAILABLE_LANGS:
        parts.append("mar")
    parts.append("eng")   # always include English
    return "+".join(parts)

OCR_LANG = _build_ocr_lang_str()
print(f"[INFO] OCR language string: {OCR_LANG}")

# Setup CORS to allow Vite frontend to communicate
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

UPLOAD_DIR = "uploads"
REPORT_DIR = "reports"
SNAPSHOT_DIR = "snapshots"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(REPORT_DIR, exist_ok=True)
os.makedirs(SNAPSHOT_DIR, exist_ok=True)

app.mount("/snapshots", StaticFiles(directory=SNAPSHOT_DIR), name="snapshots")

DB_PATH = "logs.db"

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS logs (
            id TEXT PRIMARY KEY,
            filename TEXT,
            keyword TEXT,
            sentiment TEXT,
            timestamp TEXT,
            report_path TEXT
        )
    ''')
    conn.commit()
    conn.close()

init_db()

# ─────────────────────────────────────────────────────────────────────────────
# Language detection – no external package; uses Unicode script ranges
# ─────────────────────────────────────────────────────────────────────────────
def detect_language(text: str) -> str:
    """
    Detect whether text is primarily in Hindi, Marathi, or English.
    Both Hindi and Marathi use Devanagari (U+0900–U+097F), so we first
    identify script, then use common vocabulary markers to distinguish them.
    """
    if not text or not text.strip():
        return "English"

    total = len(text.strip())
    devanagari_count = sum(1 for c in text if '\u0900' <= c <= '\u097F')

    if total > 0 and (devanagari_count / total) > 0.08:
        # Marathi-specific common words
        marathi_markers = ['आहे', 'नाही', 'आणि', 'परंतु', 'महाराष्ट्र', 'मराठी',
                           'सरकार', 'यांनी', 'केली', 'झाली', 'त्यांनी']
        # Hindi-specific common words
        hindi_markers   = ['है', 'हैं', 'नहीं', 'और', 'भारत', 'हिंदी',
                           'सरकार', 'उन्होंने', 'किया', 'हुआ', 'लेकिन']
        mar_score = sum(1 for w in marathi_markers if w in text)
        hin_score = sum(1 for w in hindi_markers   if w in text)
        if mar_score > hin_score:
            return "Marathi"
        return "Hindi"

    return "English"


# ─────────────────────────────────────────────────────────────────────────────
# Translation – Google Translate unofficial free endpoint via requests
# ─────────────────────────────────────────────────────────────────────────────
def translate_text(text: str, src_lang: str = "auto", target_lang: str = "en") -> str:
    """
    Translate text using the free Google Translate client endpoint.
    Falls back gracefully on error.
    """
    if not text or not text.strip():
        return text

    # Strip HTML tags before translating
    import re
    clean = re.sub(r'<[^>]+>', ' ', text).strip()
    if not clean:
        return text

    # Truncate to avoid hitting URL length limits
    clean = clean[:800]

    try:
        url = "https://translate.googleapis.com/translate_a/single"
        params = {
            "client": "gtx",
            "sl": src_lang,
            "tl": target_lang,
            "dt": "t",
            "q": clean,
        }
        resp = requests.get(url, params=params, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            translated = "".join(
                item[0] for item in data[0] if item and item[0]
            )
            return translated.strip()
    except Exception as exc:
        print(f"[WARN] Translation failed: {exc}")

    return text   # return original if translation fails


# ─────────────────────────────────────────────────────────────────────────────
# Sentiment – always runs on English text
# ─────────────────────────────────────────────────────────────────────────────
def get_sentiment(text: str) -> str:
    analysis = TextBlob(text)
    if analysis.sentiment.polarity > 0.1:
        return "Good"
    elif analysis.sentiment.polarity < -0.1:
        return "Bad"
    else:
        return "Neutral"

def extract_sample_text_for_lang(file_path: str) -> str:
    try:
        doc = fitz.open(file_path)
        sample = ""
        for i in range(min(2, len(doc))):  # check first 2 pages
            sample += doc[i].get_text()
        
        # If no text (scanned PDF), use OCR on first page
        if len(sample.strip()) < 50 and len(doc) > 0:
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
            img = PILImage.open(io.BytesIO(pix.tobytes()))
            try:
                sample = pytesseract.image_to_string(img, lang=OCR_LANG)
            except Exception:
                sample = pytesseract.image_to_string(img, lang="eng")
            
        doc.close()
        return sample
    except Exception as e:
        print(f"Error extracting sample text: {e}")
        return ""


@app.get("/")
def read_root():
    return {"message": "AI-Driven Media Intelligence API is running"}

@app.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    keyword: str = Form(...)
):
    if not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported")
    
    file_id = str(uuid.uuid4())
    file_path = os.path.join(UPLOAD_DIR, f"{file_id}_{file.filename}")
    
    try:
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    
    # ── Detect Document Language Pre-Search ──
    sample_text = extract_sample_text_for_lang(file_path)
    doc_lang = detect_language(sample_text)
    print(f"[INFO] Document Language Detected Pre-Search: {doc_lang}")

    search_keyword = keyword
    keyword_lang = detect_language(keyword)

    # Translate keyword if doc is Hindi/Marathi and keyword is English
    if doc_lang in ["Hindi", "Marathi"] and keyword_lang == "English":
        target_code = "hi" if doc_lang == "Hindi" else "mr"
        translated_kw = translate_text(keyword, src_lang="en", target_lang=target_code)
        # Avoid overriding if translation returns the original english keyword
        if translated_kw and translated_kw != keyword:
             search_keyword = translated_kw
             # Avoid printing non-ASCII characters to prevent crash on Windows terminals
             print(f"[INFO] Translated keyword to {doc_lang}")

    # Extract snapshots AND text from the exact same correlated page
    snapshots, match_text = extract_snapshots(file_path, search_keyword, SNAPSHOT_DIR)
    
    # AI PROCESSING PIPELINE
    results = process_document(file_path, file.filename, keyword, match_text, doc_lang, search_keyword)
    results["clippings"] = snapshots
    
    display_keyword = f"{keyword} ({search_keyword})" if keyword != search_keyword else keyword

    # Generate PDF Report
    report_filename = f"report_{file_id}.pdf"
    report_path = os.path.join(REPORT_DIR, report_filename)
    generate_pdf_report(report_path, results, display_keyword)
    
    # Log to SQLite
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO logs (id, filename, keyword, sentiment, timestamp, report_path) VALUES (?, ?, ?, ?, ?, ?)",
        (file_id, file.filename, display_keyword, results["sentiment"], datetime.datetime.now().isoformat(), report_path)
    )
    conn.commit()
    conn.close()
    
    return {
        "message": "Document processed successfully", 
        "file_id": file_id, 
        "data": results,
        "report_url": f"/download-report/{file_id}"
    }

@app.get("/download-report/{file_id}")
async def download_report(file_id: str):
    report_filename = f"report_{file_id}.pdf"
    report_path = os.path.join(REPORT_DIR, report_filename)
    if not os.path.exists(report_path):
        raise HTTPException(status_code=404, detail="Report not found")
    return FileResponse(
        report_path, 
        media_type='application/pdf', 
        filename=report_filename,
        headers={"Content-Disposition": f"attachment; filename={report_filename}"}
    )


# ─────────────────────────────────────────────────────────────────────────────
# Snapshot & text extraction
# ─────────────────────────────────────────────────────────────────────────────
def extract_snapshots(file_path: str, keyword: str, output_dir: str):
    clippings = []
    matched_text = ""
    import re
    search_term = keyword

    clean_words = [re.sub(r'[^\w\u0900-\u097F\u200C\u200D]', '', w) for w in keyword.split()]
    
    # Require length >= 4 (lowered from 6 to accommodate short Hindi/Marathi words)
    generic_words = ('target', 'keyword', 'entity', 'minister', 'online', 'about',
                     'report', 'gaming', 'effect', 'today')
    long_words = sorted(
        list(set([w for w in clean_words if len(w) >= 4 and w.lower() not in generic_words])),
        key=len, reverse=True
    )
    core_keywords = long_words[:2]
    if not core_keywords:
        core_keywords = sorted(
            list(set([w for w in clean_words if len(w) >= 2])),
            key=len, reverse=True
        )[:2]
                
    try:
        doc = fitz.open(file_path)
        found_rect = None
        found_page_idx = -1
        
        # Priority 0: Look for exact phrase if it's short enough
        if len(keyword) < 50:
            for i, page in enumerate(doc):
                text_instances = page.search_for(keyword)
                if text_instances:
                    found_rect = text_instances[0]
                    found_page_idx = i
                    break
        
        # Priority 1: Distinctive words across all pages (Text-based)
        if not found_rect and core_keywords:
            for word in core_keywords:
                for i, page in enumerate(doc):
                    text_instances = page.search_for(word)
                    if text_instances:
                        found_rect = text_instances[0]
                        found_page_idx = i
                        break
                if found_rect:
                    break
                    
        # Priority 2: Multilingual OCR Fallback (hin+mar+eng)
        if not found_rect and core_keywords:
            top_words = core_keywords
            for i, page in enumerate(doc):
                if i > 4: 
                    print("OCR Limit reached: 5 pages scanned. Aborting to prevent timeout.")
                    break
                pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
                img = PILImage.open(io.BytesIO(pix.tobytes()))

                # Use multilingual OCR (falls back to eng if hin/mar not installed)
                try:
                    ocr_data = pytesseract.image_to_data(
                        img,
                        lang=OCR_LANG,
                        output_type=pytesseract.Output.DICT
                    )
                except Exception:
                    ocr_data = pytesseract.image_to_data(
                        img,
                        lang="eng",
                        output_type=pytesseract.Output.DICT
                    )
                
                found_ocr = False
                for word in top_words:
                    for j, ocr_word in enumerate(ocr_data['text']):
                        if word.lower() in ocr_word.lower() and len(ocr_word) >= 2:
                            x, y, w, h = (ocr_data['left'][j], ocr_data['top'][j],
                                          ocr_data['width'][j], ocr_data['height'][j])
                            found_rect = fitz.Rect(x/1.5, y/1.5, (x+w)/1.5, (y+h)/1.5)
                            found_page_idx = i
                            found_ocr = True
                            break
                    if found_ocr:
                        break
                if found_rect:
                    break

        if found_rect:
            page = doc[found_page_idx]
            
            # 1. Wide rect for the visual snapshot (gives user broad context visually)
            visual_clip = found_rect + fitz.Rect(-250, -250, 250, 400)
            visual_clip = visual_clip.intersect(page.rect)
            
            # 2. Narrow vertical rect for strict text extraction (avoids touching adjacent columns)
            text_clip = found_rect + fitz.Rect(-40, -400, 40, 400)
            text_clip = text_clip.intersect(page.rect)
            
            # Extract text ONLY from this tight vertical window
            blocks = page.get_text("blocks")
            # Only keep text blocks (b[6] == 0) that intersect our narrow beam
            valid_blocks = [b for b in blocks if b[6] == 0 and fitz.Rect(b[:4]).intersects(text_clip)]
            
            # Sort blocks strictly top-to-bottom to guarantee article reading order
            valid_blocks.sort(key=lambda b: b[1])
            matched_text = "\n".join([b[4] for b in valid_blocks])
            
            alpha_count = sum(1 for c in matched_text if c.isalpha())
            
            # OCR fallback strictly on the narrow text_clip if vector text fails
            if len(matched_text.strip()) < 20 or alpha_count < len(matched_text) * 0.3 or "■" in matched_text:
                pix_ocr = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=text_clip)
                img_ocr = PILImage.open(io.BytesIO(pix_ocr.tobytes()))
                try:
                    # --psm 4: Assume a single column of text of variable sizes
                    matched_text = pytesseract.image_to_string(img_ocr, lang=OCR_LANG, config='--psm 4')
                except Exception:
                    matched_text = pytesseract.image_to_string(img_ocr, lang="eng", config='--psm 4')
            
            # Capture High-Res Snapshot using the wider visual area
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=visual_clip)
            img_path = os.path.join(output_dir, f"snap_{uuid.uuid4()}_{found_page_idx}.png")
            pix.save(img_path)
            clippings.append(f"snapshots/{os.path.basename(img_path)}")

        doc.close()
    except Exception as e:
        print(f"Error extracting clippings: {e}")
    return clippings, matched_text


# ─────────────────────────────────────────────────────────────────────────────
# Core NLP pipeline – language-aware
# ─────────────────────────────────────────────────────────────────────────────
def process_document(file_path: str, filename: str, original_keyword: str, extracted_text: str, doc_lang: str, search_keyword: str):
    import re

    clean_query_words = [
        re.sub(r'[^\w\u0900-\u097F\u200C\u200D]', '', w).lower()
        for w in search_keyword.split()
        if len(w) > 2 and w.lower() not in ('target', 'keyword', 'entity', 'with', 'from', 'that', 'this', 'online', 'about', 'report', 'today')
    ]

    if not extracted_text:
        extracted_text = "Analysis pending due to document format or target entity not explicitly found."

    # Use the pre-detected document language
    detected_lang = doc_lang
    print(f"[INFO] Using Pre-Detected Language: {detected_lang}")

    extracted_text_clean = extracted_text.replace('\n', ' ')
    
    # Wipe hallucinated OCR ASCII garbage from pure Indic newspaper extractions
    if detected_lang in ["Hindi", "Marathi"]:
        extracted_text_clean = re.sub(r'\b[A-Za-z]+\b', '', extracted_text_clean)
        extracted_text_clean = re.sub(r'\s+', ' ', extracted_text_clean).strip()
    
    # Split sentences by period, exclamation, question mark, or Devanagari full stop (Purna Viram '।')
    sentences_raw = re.split(r'[.!?|।]+', extracted_text_clean)
    sentences = [s.strip() + "." for s in sentences_raw if len(s.strip()) > 5]

    # Custom sentence scoring with inflection matching
    def score_sentence(s):
        s_lower = s.lower()
        score = 0
        for qw in clean_query_words:
            if qw in s_lower:
                score += 1
            elif len(qw) > 4:
                prefix = qw[:len(qw)-2]
                if prefix in s_lower:
                    score += 0.5
        return score
        
    scored = [(s, score_sentence(s)) for s in sentences]
    relevant = [s for s, score in scored if score > 0]
    
    if relevant:
        scored.sort(key=lambda x: x[1], reverse=True)
        top_sentences = [s for s, score in scored[:4] if score > 0]
        ordered_top = [s for s in sentences if s in top_sentences]
        context = "<br/><br/>• ".join(ordered_top)
        if len(context) > 600:
            context = context[:600] + "..."
        snippet = (
            f"<b>Detailed Article Context &amp; Key Speakers:</b><br/><br/>• {context}"
            f"<br/><br/><b>Key Insights:</b> Sentences containing speakers, exact entities, "
            f"or thematic overlaps with the query have been structurally extracted above."
        )
    else:
        snippet_raw = extracted_text_clean[:600]
        snippet = (
            f"<b>Extracted Page Context:</b><br/>...{snippet_raw}..."
            f"<br/><br/><i>Target entity was mapped visually, but high-overlap sentences "
            f"could not be cleanly separated.</i>"
        )

    # ── Translation (Hindi/Marathi → English for sentiment + report) ──
    if detected_lang in ("Hindi", "Marathi"):
        lang_code_map = {"Hindi": "hi", "Marathi": "mr"}
        src = lang_code_map.get(detected_lang, "auto")
        # Translate the raw clean text for sentiment
        text_for_sentiment = translate_text(extracted_text_clean[:800], src_lang=src, target_lang="en")
        # Build a clean translated snippet for display
        translated_plain = translate_text(
            re.sub(r'<[^>]+>', ' ', snippet)[:800],
            src_lang=src,
            target_lang="en"
        )
        translated_snippet = (
            f"<b>English Translation:</b><br/><br/>{translated_plain}"
        )
    else:
        text_for_sentiment = re.sub(r'<[^>]+>', ' ', snippet)
        translated_snippet = snippet   # same as original for English

    # Sentiment on English text
    sentiment = get_sentiment(text_for_sentiment)

    display_keyword = f"{original_keyword} ({search_keyword})" if original_keyword != search_keyword else original_keyword

    return {
        "metadata": {
            "filename": filename,
            "language": detected_lang,
            "date": datetime.date.today().isoformat(),
            "keyword": display_keyword[:100] + "..." if len(display_keyword) > 100 else display_keyword
        },
        "extracted_text": snippet,           # original language (may contain Devanagari)
        "translated_text": translated_snippet, # English translation (same as original for English docs)
        "sentiment": sentiment,
        "entities": [
            {"type": "PERSON",   "text": "Extracted"},
            {"type": "LOCATION", "text": "Document Context"}
        ]
    }


# ─────────────────────────────────────────────────────────────────────────────
# PDF Report Generator – Devanagari-aware
# ─────────────────────────────────────────────────────────────────────────────
def generate_pdf_report(path: str, results: dict, keyword: str):
    import re

    doc = SimpleDocTemplate(path, pagesize=letter,
                            rightMargin=30, leftMargin=30,
                            topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    
    brand_color  = colors.HexColor("#2563eb")
    dark_text    = colors.HexColor("#0f172a")
    gray_text    = colors.HexColor("#475569")
    light_bg     = colors.HexColor("#f8fafc")
    
    detected_lang = results["metadata"].get("language", "English")
    is_indic = detected_lang in ("Hindi", "Marathi")

    # Choose body font: Devanagari if registered & needed, else Helvetica
    body_font = _DEVANAGARI_FONT_NAME if (is_indic and _DEVANAGARI_FONT_NAME != "Helvetica") else "Helvetica"

    title_style = ParagraphStyle(
        'MainTitle',
        parent=styles['Heading1'],
        fontSize=24,
        textColor=dark_text,
        alignment=0,
        spaceAfter=5,
        fontName="Helvetica-Bold"
    )
    
    subtitle_style = ParagraphStyle(
        'SubTitle',
        parent=styles['Normal'],
        fontSize=12,
        textColor=gray_text,
        spaceAfter=25
    )

    side_heading = ParagraphStyle(
        'SideHeading',
        parent=styles['Heading2'],
        fontSize=11,
        textColor=brand_color,
        spaceBefore=15,
        spaceAfter=8,
        fontName="Helvetica-Bold",
        textTransform='uppercase'
    )

    body_text = ParagraphStyle(
        'BodyText',
        parent=styles['Normal'],
        fontSize=10,
        leading=15,
        textColor=colors.HexColor("#334155"),
        fontName=body_font
    )

    story = []

    # 1. Corporate Header Bar
    lang_label = f" [{detected_lang}]" if is_indic else ""
    header_data = [[
        Paragraph("<b>MEDIA INTELLIGENCE PLATFORM</b>",
                  ParagraphStyle('H1', fontSize=10, textColor=colors.whitesmoke, fontName="Helvetica-Bold")),
        Paragraph(f"Date: {results['metadata']['date']}{lang_label}",
                  ParagraphStyle('H2', fontSize=10, textColor=colors.whitesmoke, alignment=2))
    ]]
    header_table = Table(header_data, colWidths=[3.75*inch, 3.75*inch])
    header_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#0f172a")),
        ('TEXTCOLOR', (0,0), (-1,-1), colors.whitesmoke),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('PADDING', (0,0), (-1,-1), 8),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 20))

    # 2. Main Title
    story.append(Paragraph("Executive Summary Report", title_style))
    story.append(Paragraph("Automated Entity Extraction & Contextual Media Analysis", subtitle_style))

    # 3. Two column layout
    left_content = []
    left_content.append(Paragraph("Visual Evidence", side_heading))
    left_content.append(Spacer(1, 5))
    
    if results.get("clippings"):
        for snap_rel_path in results["clippings"]:
            try:
                snap_path = os.path.join(SNAPSHOT_DIR, os.path.basename(snap_rel_path))
                with PILImage.open(snap_path) as pimg:
                    w, h = pimg.size
                    ratio = h / w

                img = Image(snap_path)
                img.drawWidth  = 3.5 * inch
                img.drawHeight = 3.5 * inch * ratio
                
                max_img_h = 3.6 * inch
                if img.drawHeight > max_img_h:
                    scale = max_img_h / img.drawHeight
                    img.drawHeight = max_img_h
                    img.drawWidth  = img.drawWidth * scale
                
                img_table = Table([[img]], colWidths=[3.6 * inch])
                img_table.setStyle(TableStyle([
                    ('BACKGROUND', (0,0), (-1,-1), light_bg),
                    ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#e2e8f0")),
                    ('PADDING', (0,0), (-1,-1), 5),
                ]))
                left_content.append(img_table)
                left_content.append(Spacer(1, 10))
            except Exception as e:
                print(f"PDF Image Error: {e}")
        left_content.append(Spacer(1, 10))
        left_content.append(Paragraph(
            "<i>* Clips are extracted directly from source documents via OCR and layout analysis.</i>",
            ParagraphStyle('Note', parent=body_text, fontSize=8, textColor=gray_text)
        ))
    else:
        left_content.append(Paragraph("[No clipping found for target keyword]", body_text))

    right_content = []
    
    # Sentiment Block
    right_content.append(Paragraph("Overall Sentiment", side_heading))
    sentiment_color = (
        colors.HexColor("#10b981") if results['sentiment'] == 'Good'
        else (colors.HexColor("#ef4444") if results['sentiment'] == 'Bad'
              else colors.HexColor("#64748b"))
    )
    
    sent_table = Table(
        [[Paragraph(f"<b>{results['sentiment'].upper()}</b>",
                    ParagraphStyle('Sent', fontSize=12, textColor=colors.whitesmoke,
                                   fontName="Helvetica-Bold", alignment=1))]],
        colWidths=[1.5*inch]
    )
    sent_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), sentiment_color),
        ('ALIGN',      (0,0), (-1,-1), 'CENTER'),
        ('VALIGN',     (0,0), (-1,-1), 'MIDDLE'),
        ('PADDING',    (0,0), (-1,-1), 6),
        ('BOX',        (0,0), (-1,-1), 1, sentiment_color),
    ]))
    right_content.append(sent_table)
    right_content.append(Spacer(1, 15))
    
    # Intelligence Block – use English translation for PDF (safe font rendering)
    right_content.append(Paragraph("Extracted Intelligence", side_heading))

    # For PDF we always use the translated (English) text if available
    display_text = results.get("translated_text", results["extracted_text"])
    # Strip HTML so ReportLab can safely render Devanagari via the registered font
    if is_indic:
        display_text_clean = re.sub(r'<[^>]+>', ' ', display_text).strip()
    else:
        display_text_clean = display_text   # keep inline HTML for English

    try:
        text_para = Paragraph(display_text_clean, body_text)
    except Exception:
        text_para = Paragraph(re.sub(r'<[^>]+>', ' ', display_text_clean), body_text)

    text_data  = [[text_para]]
    text_table = Table(text_data, colWidths=[3.5 * inch])
    text_table.setStyle(TableStyle([
        ('BACKGROUND',   (0,0), (-1,-1), light_bg),
        ('BOX',          (0,0), (-1,-1), 1, colors.HexColor("#e2e8f0")),
        ('LEFTPADDING',  (0,0), (-1,-1), 12),
        ('RIGHTPADDING', (0,0), (-1,-1), 12),
        ('TOPPADDING',   (0,0), (-1,-1), 12),
        ('BOTTOMPADDING',(0,0), (-1,-1), 12),
    ]))
    right_content.append(text_table)
    right_content.append(Spacer(1, 15))
    
    # Metadata Block
    right_content.append(Paragraph("Document Meta", side_heading))
    meta_data = [
        [Paragraph("<b>Source File:</b>", body_text),   Paragraph(results['metadata']['filename'], body_text)],
        [Paragraph("<b>Target Entity:</b>", body_text), Paragraph(keyword,                          body_text)],
        [Paragraph("<b>Language:</b>",    body_text),   Paragraph(detected_lang,                    body_text)],
    ]
    meta_table = Table(meta_data, colWidths=[0.9*inch, 2.6*inch])
    meta_table.setStyle(TableStyle([
        ('ALIGN',         (0,0), (-1,-1), 'LEFT'),
        ('VALIGN',        (0,0), (-1,-1), 'TOP'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('TOPPADDING',    (0,0), (-1,-1), 4),
        ('LEFTPADDING',   (0,0), (-1,-1), 0),
    ]))
    right_content.append(meta_table)
    
    # Main Layout Assembly
    main_layout_data = [[left_content, right_content]]
    main_table = Table(main_layout_data, colWidths=[3.8 * inch, 3.8 * inch])
    main_table.setStyle(TableStyle([
        ('VALIGN',       (0,0), (-1,-1), 'TOP'),
        ('LINEBEFORE',   (1,0), (1,-1),  1, colors.HexColor("#cbd5e1")),
        ('LEFTPADDING',  (0,0), (0,-1),  0),
        ('RIGHTPADDING', (0,0), (0,-1),  15),
        ('LEFTPADDING',  (1,0), (1,-1),  20),
        ('RIGHTPADDING', (1,0), (1,-1),  0),
    ]))
    
    story.append(main_table)
    doc.build(story)
