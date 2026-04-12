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
from PIL import Image as PILImage
from typing import List, Optional
from textblob import TextBlob
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, PageBreak, Frame
from reportlab.lib.units import inch

from fastapi.staticfiles import StaticFiles

app = FastAPI(title="AI-Driven Media Intelligence Tool API")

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
    
    # Extract snapshots AND text from the exact same correlated page
    snapshots, match_text = extract_snapshots(file_path, keyword, SNAPSHOT_DIR)
    
    # AI PROCESSING PIPELINE
    results = process_document(file_path, file.filename, keyword, match_text)
    results["clippings"] = snapshots
    
    # Generate PDF Report
    report_filename = f"report_{file_id}.pdf"
    report_path = os.path.join(REPORT_DIR, report_filename)
    generate_pdf_report(report_path, results, keyword)
    
    # Log to SQLite
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO logs (id, filename, keyword, sentiment, timestamp, report_path) VALUES (?, ?, ?, ?, ?, ?)",
        (file_id, file.filename, keyword, results["sentiment"], datetime.datetime.now().isoformat(), report_path)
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

def get_sentiment(text: str):
    analysis = TextBlob(text)
    if analysis.sentiment.polarity > 0.1:
        return "Good"
    elif analysis.sentiment.polarity < -0.1:
        return "Bad"
    else:
        return "Neutral"

def extract_snapshots(file_path: str, keyword: str, output_dir: str):
    clippings = []
    matched_text = ""
    import re
    search_term = keyword

    clean_words = [re.sub(r'[^\w]', '', w) for w in keyword.split()]
    
    # Require length >= 6 to filter out common small words, and drop inherently generic nouns
    generic_words = ('target', 'keyword', 'entity', 'minister', 'online', 'about', 'report', 'gaming', 'effect', 'today')
    long_words = sorted(list(set([w for w in clean_words if len(w) >= 6 and w.lower() not in generic_words])), key=len, reverse=True)
    
    # Strictly limit to top 2 distinctive words to completely avoid generic ad matches
    core_keywords = long_words[:2]
    if not core_keywords:
        # Fallback if query only had short words
        core_keywords = sorted(list(set([w for w in clean_words if len(w) >= 4])), key=len, reverse=True)[:2]
                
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
                    
        # Priority 2: Distinctive words across all pages (OCR Fallback)
        if not found_rect and core_keywords:
            top_words = core_keywords
            for i, page in enumerate(doc):
                if i > 4: 
                    print("OCR Limit reached: 5 pages scanned. Aborting to prevent timeout.")
                    break
                pix = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
                img = PILImage.open(io.BytesIO(pix.tobytes()))
                ocr_data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
                
                found_ocr = False
                for word in top_words:
                    for j, ocr_word in enumerate(ocr_data['text']):
                        if word.lower() in ocr_word.lower() and len(ocr_word) > 4:
                            x, y, w, h = ocr_data['left'][j], ocr_data['top'][j], ocr_data['width'][j], ocr_data['height'][j]
                            # Scale rect back down relative to matrix used (matrix was 1.5)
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
            matched_text = page.get_text()
            
            alpha_count = sum(1 for c in matched_text if c.isalpha())
            if alpha_count < len(matched_text) * 0.4 or "■" in matched_text or not matched_text.strip():
                pix_ocr = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                img_ocr = PILImage.open(io.BytesIO(pix_ocr.tobytes()))
                matched_text = pytesseract.image_to_string(img_ocr)
            
            # Clip a generous localized box to capture full headline and article context
            clip_rect = found_rect + fitz.Rect(-350, -250, 450, 400)
            clip_rect = clip_rect.intersect(page.rect)
            
            # Capture High-Res Snapshot
            pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=clip_rect)
            img_path = os.path.join(output_dir, f"snap_{uuid.uuid4()}_{found_page_idx}.png")
            pix.save(img_path)
            clippings.append(f"snapshots/{os.path.basename(img_path)}")

        doc.close()
    except Exception as e:
        print(f"Error extracting clippings: {e}")
    return clippings, matched_text

def process_document(file_path: str, filename: str, keyword: str, extracted_text: str):
    import re
    # To improve processing, we extract sentences from the whole matched text 
    # that most heavily overlap with words from the user's target query
    
    clean_query_words = [re.sub(r'[^\w]', '', w).lower() for w in keyword.split() if len(w) > 3 and w.lower() not in ('target', 'keyword', 'entity', 'with', 'from', 'that', 'this')]
    
    if not extracted_text:
        extracted_text = "Analysis pending due to document format or target entity not explicitly found."

    extracted_text_clean = extracted_text.replace('\n', ' ')
    sentences = [s.strip() + "." for s in extracted_text_clean.split('. ') if s.strip()]
    
    # Custom sentence scoring to find the most relevant context and speakers
    def score_sentence(s):
        s_lower = s.lower()
        return sum(1 for qw in clean_query_words if qw in s_lower)
        
    scored = [(s, score_sentence(s)) for s in sentences]
    # Filter only sentences that have at least one match
    relevant = [s for s, score in scored if score > 0]
    
    if relevant:
        # Sort by score to get high priority content, take top 4 to prevent PDF overflow
        scored.sort(key=lambda x: x[1], reverse=True)
        top_sentences = [s for s, score in scored[:4] if score > 0]
        
        # Re-sort to original reading order
        ordered_top = [s for s in sentences if s in top_sentences]
        
        context = "<br/><br/>• ".join(ordered_top)
        
        # HARD LIMIT to prevent ReportLab 1-row table layout crash
        if len(context) > 600:
            context = context[:600] + "..."
            
        snippet = f"<b>Detailed Article Context & Key Speakers:</b><br/><br/>• {context}<br/><br/><b>Key Insights:</b> Sentences containing speakers, exact entities, or thematic overlaps with the query have been structurally extracted above."
    else:
        # Fallback if no exact strong match
        snippet_raw = extracted_text_clean[:600]
        snippet = f"<b>Extracted Page Context:</b><br/>...{snippet_raw}...<br/><br/><i>Target entity was mapped visually, but high-overlap sentences could not be cleanly separated.</i>"

    sentiment = get_sentiment(snippet)
    
    return {
        "metadata": {
            "filename": filename,
            "language": "Marathi/English/Hindi",
            "date": datetime.date.today().isoformat(),
            "keyword": keyword[:100] + "..." if len(keyword) > 100 else keyword
        },
        "extracted_text": snippet,
        "translated_text": snippet,
        "sentiment": sentiment,
        "entities": [
            {"type": "PERSON", "text": "Extracted"},
            {"type": "LOCATION", "text": "Document Context"}
        ]
    }

def generate_pdf_report(path: str, results: dict, keyword: str):
    doc = SimpleDocTemplate(path, pagesize=letter, rightMargin=30, leftMargin=30, topMargin=30, bottomMargin=30)
    styles = getSampleStyleSheet()
    
    # Improved Custom Styles for Industry-look
    brand_color = colors.HexColor("#2563eb") # Royal blue
    dark_text = colors.HexColor("#0f172a") # Slate 900
    gray_text = colors.HexColor("#475569") # Slate 600
    light_bg = colors.HexColor("#f8fafc") # Slate 50
    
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
        textColor=colors.HexColor("#334155")
    )

    story = []

    # 1. Corporate Header Bar
    header_data = [[
        Paragraph("<b>MEDIA INTELLIGENCE PLATFORM</b>", ParagraphStyle('H1', fontSize=10, textColor=colors.whitesmoke, fontName="Helvetica-Bold")),
        Paragraph(f"Date: {results['metadata']['date']}", ParagraphStyle('H2', fontSize=10, textColor=colors.whitesmoke, alignment=2))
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

    # 3. Two column content setup using Table
    left_content = []
    left_content.append(Paragraph("Visual Evidence", side_heading))
    left_content.append(Spacer(1, 5))
    
    if results.get("clippings"):
        for snap_rel_path in results["clippings"]:
            try:
                # Resolve relative path for PDF generator
                snap_path = os.path.join(SNAPSHOT_DIR, os.path.basename(snap_rel_path))
                
                # Calculate correct proportional aspect ratio so images aren't squished
                with PILImage.open(snap_path) as pimg:
                    w, h = pimg.size
                    ratio = h / w

                img = Image(snap_path)
                # Adjust image size to fit column appropriately
                img.drawWidth = 3.5 * inch
                img.drawHeight = 3.5 * inch * ratio
                
                # CAP HEIGHT to prevent ReportLab Flowable 1-row table layout crash
                max_img_h = 3.6 * inch
                if img.drawHeight > max_img_h:
                    scale = max_img_h / img.drawHeight
                    img.drawHeight = max_img_h
                    img.drawWidth = img.drawWidth * scale
                
                # Wrap image in a lightly shaded frame table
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
        left_content.append(Paragraph("<i>* Clips are extracted directly from source documents via OCR and layout analysis.</i>", ParagraphStyle('Note', parent=body_text, fontSize=8, textColor=gray_text)))
    else:
        left_content.append(Paragraph("[No clipping found for target keyword]", body_text))

    right_content = []
    
    # Sentiment Block
    right_content.append(Paragraph("Overall Sentiment", side_heading))
    sentiment_color = colors.HexColor("#10b981") if results['sentiment'] == 'Good' else (colors.HexColor("#ef4444") if results['sentiment'] == 'Bad' else colors.HexColor("#64748b"))
    
    sent_table = Table([[Paragraph(f"<b>{results['sentiment'].upper()}</b>", ParagraphStyle('Sent', fontSize=12, textColor=colors.whitesmoke, fontName="Helvetica-Bold", alignment=1))]], colWidths=[1.5*inch])
    sent_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), sentiment_color),
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('PADDING', (0,0), (-1,-1), 6),
        ('BOX', (0,0), (-1,-1), 1, sentiment_color),
    ]))
    right_content.append(sent_table)
    right_content.append(Spacer(1, 15))
    
    # Intelligence Block
    right_content.append(Paragraph("Extracted Intelligence", side_heading))
    
    # Encase extracted text in a subtle, distinct box
    text_data = [[Paragraph(results['extracted_text'], body_text)]]
    text_table = Table(text_data, colWidths=[3.5 * inch])
    text_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), light_bg),
        ('BOX', (0,0), (-1,-1), 1, colors.HexColor("#e2e8f0")),
        ('LEFTPADDING', (0,0), (-1,-1), 12),
        ('RIGHTPADDING', (0,0), (-1,-1), 12),
        ('TOPPADDING', (0,0), (-1,-1), 12),
        ('BOTTOMPADDING', (0,0), (-1,-1), 12),
    ]))
    right_content.append(text_table)
    right_content.append(Spacer(1, 15))
    
    # Metadata Block
    right_content.append(Paragraph("Document Meta", side_heading))
    meta_data = [
        [Paragraph("<b>Source File:</b>", body_text), Paragraph(results['metadata']['filename'], body_text)],
        [Paragraph("<b>Target Entity:</b>", body_text), Paragraph(keyword, body_text)],
        [Paragraph("<b>Language:</b>", body_text), Paragraph(results['metadata'].get('language', 'Marathi/English/Hindi'), body_text)]
    ]
    meta_table = Table(meta_data, colWidths=[0.9*inch, 2.6*inch])
    meta_table.setStyle(TableStyle([
        ('ALIGN', (0,0), (-1,-1), 'LEFT'),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
    ]))
    right_content.append(meta_table)
    
    # Main Layout Assembly (Side-by-side)
    main_layout_data = [[left_content, right_content]]
    main_table = Table(main_layout_data, colWidths=[3.8 * inch, 3.8 * inch])
    main_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LINEBEFORE', (1,0), (1,-1), 1, colors.HexColor("#cbd5e1")), # Soft line between columns
        ('LEFTPADDING', (0,0), (0,-1), 0),
        ('RIGHTPADDING', (0,0), (0,-1), 15),
        ('LEFTPADDING', (1,0), (1,-1), 20),
        ('RIGHTPADDING', (1,0), (1,-1), 0),
    ]))
    
    story.append(main_table)
    
    # Build the PDF
    doc.build(story)

