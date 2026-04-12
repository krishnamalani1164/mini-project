# AI-Driven Media Intelligence Tool

This project represents an AI-based system to analyze, extract, and compile targeted research from multilingual e-paper PDFs (Marathi, Hindi, English).

## Features
- **Targeted Research**: Extract snippets based on a specific keyword or person.
- **Sentiment Analysis**: Automatic tonality scoring (Good, Bad, or Neutral) via NLP.
- **SQLite Logging**: Persistent database logging for all research sessions.
- **PDF Export**: Dynamic generation of standardized research reports.
- **Premium UI**: Dark-themed, responsive dashboard with glassmorphism aesthetics.

## Project Structure
- `backend/`: Python FastAPI server with OCR/NLP pipelines.
- `frontend/`: React + Vite application with custom Vanilla CSS.

---

## How to Run

### 1. Prerequisites
- **Python 3.9+**
- **Node.js 20+**
- **Tesseract OCR** (For full OCR functionality, ensure `tesseract-ocr-mar` and `tesseract-ocr-hin` are installed on your Mac).

### 2. Setup Backend
1. Open a terminal in the project root.
2. Navigate to the backend folder:
   ```bash
   cd backend
   ```
3. Create and activate the virtual environment:
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```
4. Install dependencies:
   ```bash
   pip install fastapi uvicorn python-multipart pdf2image pytesseract Pillow reportlab textblob
   python3 -m textblob.download_corpora lite
   ```
5. Run the server:
   ```bash
   uvicorn main:app --reload --port 8000
   ```
The backend will be running at `http://127.0.0.1:8000`.

### 3. Setup Frontend
1. Open a NEW terminal in the project root.
2. Navigate to the frontend folder:
   ```bash
   cd frontend
   ```
3. Install dependencies:
   ```bash
   npm install
   ```
4. Start the development server:
   ```bash
   npm run dev
   ```
The frontend will be available at `http://localhost:5173`.

---

## Verification
- Once both are running, open `http://localhost:5173` in your browser.
- Enter a search keyword, upload any PDF, and click **Generate Research Report**.
- You can find the log history in `backend/logs.db` and the generated reports in `backend/reports/`.


Updated Readme


You will need to open two separate terminal windows (one for the backend, one for the frontend).

🖥️ Step 1: Start the Backend (FastAPI)
The backend handles processing the PDFs and generating the reports.

Open your first terminal and navigate to your backend folder by running:

cd "Mini Project/Mini Project/backend"

Activate the Python Virtual Environment. Since you are on Windows, we've set up a specific environment named win_venv. Run this command:

bash
.\win_venv\Scripts\activate

(You should see (win_venv) appear at the start of your terminal line, letting you know it's active).

Run the server using Uvicorn:

bash
python -m uvicorn main:app --reload --port 8000
(Wait until you see Application startup complete in the console. The backend is now successfully running on http://127.0.0.1:8000).

🎨 Step 2: Start the Frontend (React)
The frontend provides the user interface that you'll interact with in your browser.

Open a NEW terminal tab/window and navigate to your frontend folder by running:

bash
cd "Mini Project/Mini Project/frontend"
Start the development server. Since the NPM packages are already installed, you just need to start Vite:

bash
npm run dev
Open the App. The terminal will give you a local web link (usually http://localhost:5173/). You can Ctrl + Click that link or copy-paste it into your browser to view your project.