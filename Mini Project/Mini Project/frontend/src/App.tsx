import React, { useState, useRef } from 'react';
import './index.css';

interface Entity {
  type: string;
  text: string;
}

interface ReportMetadata {
  filename: string;
  language: string;
  date: string;
  keyword: string;
}

interface ReportData {
  metadata: ReportMetadata;
  extracted_text: string;
  translated_text: string;
  sentiment: string;
  entities: Entity[];
  clippings: string[];
}

// Strip HTML tags for display in the web card
function stripHtml(html: string): string {
  return html
    .replace(/<br\s*\/?>/gi, '\n')
    .replace(/<b>(.*?)<\/b>/gi, '$1')
    .replace(/<i>(.*?)<\/i>/gi, '$1')
    .replace(/<[^>]+>/g, '')
    .trim();
}

// Language badge color map
const langBadgeStyle: Record<string, React.CSSProperties> = {
  Hindi:   { background: 'linear-gradient(135deg,#f97316,#ea580c)', color: '#fff' },
  Marathi: { background: 'linear-gradient(135deg,#8b5cf6,#7c3aed)', color: '#fff' },
  English: { background: 'linear-gradient(135deg,#2563eb,#1d4ed8)', color: '#fff' },
};

function App() {
  const [file, setFile] = useState<File | null>(null);
  const [keyword, setKeyword] = useState('');
  const [isDragging, setIsDragging] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [reportData, setReportData] = useState<ReportData | null>(null);
  const [fileId, setFileId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = () => {
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFileSelection(e.dataTransfer.files[0]);
    }
  };

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files.length > 0) {
      handleFileSelection(e.target.files[0]);
    }
  };

  const handleFileSelection = (selectedFile: File) => {
    setError(null);
    if (selectedFile.type !== 'application/pdf') {
      setError('Please upload a valid PDF file.');
      return;
    }
    setFile(selectedFile);
  };

  const processDocument = async () => {
    if (!file || !keyword) {
      setError('Please provide both the PDF file and a target keyword/person.');
      return;
    }
    setIsProcessing(true);
    setError(null);

    const formData = new FormData();
    formData.append('file', file);
    formData.append('keyword', keyword);

    try {
      const response = await fetch('http://127.0.0.1:8000/upload', {
        method: 'POST',
        body: formData,
      });
      if (!response.ok) {
        throw new Error(`Server responded with ${response.status}`);
      }
      const data = await response.json();
      setReportData(data.data);
      setFileId(data.file_id);
    } catch (err: any) {
      setError(err.message || 'An error occurred during processing.');
    } finally {
      setIsProcessing(false);
    }
  };

  const handleDownload = () => {
    if (fileId) {
      window.open(`http://127.0.0.1:8000/download-report/${fileId}`, '_blank');
    }
  };

  const resetUpload = () => {
    setFile(null);
    setKeyword('');
    setReportData(null);
    setFileId(null);
    setError(null);
  };

  const detectedLang   = reportData?.metadata.language ?? 'English';
  const isIndic        = detectedLang === 'Hindi' || detectedLang === 'Marathi';
  const badgeStyle     = langBadgeStyle[detectedLang] ?? langBadgeStyle['English'];

  return (
    <div className="app-container animate-fade-in">
      <header style={{ textAlign: 'center', marginBottom: '3rem' }}>
        <h1 className="h1 text-gradient">Luminix Media Intelligence</h1>
        <p className="text-sub">Targeted AI extraction &amp; Summary Reports from multilingual e-Papers</p>
        <div style={{ marginTop: '0.75rem', display: 'flex', justifyContent: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
          {['English', 'Hindi', 'Marathi'].map(lang => (
            <span
              key={lang}
              style={{
                ...langBadgeStyle[lang],
                padding: '2px 12px',
                borderRadius: '999px',
                fontSize: '0.78rem',
                fontWeight: 600,
                letterSpacing: '0.03em',
              }}
            >
              {lang}
            </span>
          ))}
        </div>
      </header>

      {!reportData ? (
        <div className="glass-card" style={{ maxWidth: '800px', margin: '0 auto' }}>
          <h2 className="h2" style={{ textAlign: 'center' }}>Targeted Analysis</h2>
          
          {/* Language hint */}
          <div style={{
            marginBottom: '1.25rem',
            padding: '0.75rem 1rem',
            borderRadius: '10px',
            background: 'rgba(37,99,235,0.08)',
            border: '1px solid rgba(37,99,235,0.2)',
            fontSize: '0.875rem',
            color: 'var(--text-secondary)',
          }}>
            💡 <strong>Multilingual:</strong> The document's language is auto-detected. 
            If you upload a <strong>Hindi (हिंदी)</strong> or <strong>Marathi (मराठी)</strong> newspaper, English keywords are automatically translated to match!
          </div>

          <div style={{ marginBottom: '1.5rem' }}>
            <label style={{ display: 'block', marginBottom: '0.5rem', color: 'var(--text-secondary)' }}>
              Target Keyword or Person:
            </label>
            <input 
              type="text" 
              className="keyword-input" 
              placeholder="e.g. Minister | मंत्री | मंत्री" 
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
            />
          </div>

          <div 
            className={`upload-zone ${isDragging ? 'drag-active' : ''}`}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={() => fileInputRef.current?.click()}
          >
            <div className="upload-icon">📄</div>
            <h3 style={{ fontSize: '1.25rem', marginBottom: '0.5rem' }}>
              {file ? file.name : 'Click to upload or drag and drop'}
            </h3>
            <p className="text-sub" style={{ margin: 0, fontSize: '0.875rem' }}>
              Supported: PDF (English · Hindi · Marathi)
            </p>
            <input 
              type="file" 
              accept=".pdf" 
              ref={fileInputRef} 
              style={{ display: 'none' }} 
              onChange={handleFileInput}
            />
          </div>

          {error && (
            <div style={{ color: 'var(--warning-color)', textAlign: 'center', marginBottom: '1rem' }}>
              {error}
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'center' }}>
            <button 
              className="btn btn-primary" 
              onClick={(e) => { e.stopPropagation(); processDocument(); }}
              disabled={!file || !keyword || isProcessing}
              style={{ opacity: (!file || !keyword || isProcessing) ? 0.6 : 1 }}
            >
              {isProcessing ? 'Analyzing…' : 'Generate Research Report'}
            </button>
          </div>
        </div>
      ) : (
        <div className="animate-fade-in">
          {/* Header row */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem', flexWrap: 'wrap', gap: '1rem' }}>
            <div>
              <h2 className="h2 text-gradient" style={{ margin: 0 }}>Intelligence Summary Report</h2>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem', marginTop: '0.5rem', flexWrap: 'wrap' }}>
                <p style={{ color: 'var(--text-secondary)', margin: 0 }}>
                  Keyword: <strong>{reportData.metadata.keyword}</strong>
                </p>
                {/* Language badge */}
                <span style={{
                  ...badgeStyle,
                  padding: '2px 14px',
                  borderRadius: '999px',
                  fontSize: '0.8rem',
                  fontWeight: 700,
                  letterSpacing: '0.04em',
                }}>
                  🌐 {detectedLang}
                </span>
              </div>
            </div>
            <div style={{ display: 'flex', gap: '1rem' }}>
              <button className="btn btn-primary" onClick={handleDownload}>
                Download PDF Report
              </button>
              <button className="btn" onClick={resetUpload} style={{ background: 'rgba(255,255,255,0.1)', color: '#fff' }}>
                New Search
              </button>
            </div>
          </div>

          <div className="dashboard-grid">
            {/* LEFT COLUMN */}
            <div className="glass-card" style={{ display: 'flex', flexDirection: 'column', gap: '2rem' }}>

              {/* Original text (Hindi/Marathi shown as-is) */}
              <div>
                <h3 style={{ marginBottom: '0.5rem', color: 'var(--accent-primary)' }}>
                  {isIndic ? `Original Text (${detectedLang})` : 'Targeted Synopsis'}
                </h3>
                <div className="doc-preview" style={{
                  fontFamily: isIndic ? "'Noto Sans Devanagari', 'Mangal', sans-serif" : 'inherit',
                  lineHeight: isIndic ? 1.9 : 1.6,
                  fontSize: isIndic ? '1rem' : '0.95rem',
                }}>
                  {stripHtml(reportData.extracted_text)}
                </div>
              </div>

              {/* English translation panel — only shown for Hindi/Marathi */}
              {isIndic && (
                <div>
                  <h3 style={{ marginBottom: '0.5rem', color: 'var(--accent-primary)' }}>
                    🔤 English Translation
                  </h3>
                  <div className="doc-preview" style={{
                    background: 'rgba(37,99,235,0.06)',
                    borderLeft: '3px solid var(--accent-primary)',
                    paddingLeft: '1rem',
                    lineHeight: 1.7,
                    fontSize: '0.95rem',
                  }}>
                    {stripHtml(reportData.translated_text)}
                  </div>
                </div>
              )}

              {/* Sentiment */}
              <div>
                <h3 style={{ marginBottom: '1rem' }}>Sentiment Analysis</h3>
                <div className={`sentiment-badge sentiment-${reportData.sentiment}`}>
                  {reportData.sentiment === 'Good'    && '😊 '}
                  {reportData.sentiment === 'Bad'     && '😡 '}
                  {reportData.sentiment === 'Neutral' && '😐 '}
                  {reportData.sentiment}
                </div>
                <p className="text-sub" style={{ marginTop: '1rem', fontSize: '0.9rem' }}>
                  {isIndic
                    ? `Sentiment computed after translating ${detectedLang} text to English.`
                    : `A value derived from the tonality of extracted snippets regarding "${reportData.metadata.keyword}".`
                  }
                </p>
              </div>
            </div>

            {/* RIGHT COLUMN */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '2rem' }}>
              <div className="glass-card">
                <h3 style={{ marginBottom: '1rem' }}>Metadata</h3>
                <ul style={{ listStyle: 'none' }}>
                  <li style={{ marginBottom: '0.5rem' }}>
                    <span style={{ color: 'var(--text-secondary)' }}>File: </span>
                    {reportData.metadata.filename}
                  </li>
                  <li style={{ marginBottom: '0.5rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <span style={{ color: 'var(--text-secondary)' }}>Language: </span>
                    <span style={{
                      ...badgeStyle,
                      padding: '1px 10px',
                      borderRadius: '999px',
                      fontSize: '0.78rem',
                      fontWeight: 600,
                    }}>
                      {detectedLang}
                    </span>
                  </li>
                  <li style={{ marginBottom: '0.5rem' }}>
                    <span style={{ color: 'var(--text-secondary)' }}>Date: </span>
                    {reportData.metadata.date}
                  </li>
                </ul>
              </div>

              <div className="glass-card">
                <h3 style={{ marginBottom: '1rem' }}>Identified Topics</h3>
                <div className="entities-container">
                  {reportData.entities.map((entity, idx) => (
                    <span 
                      key={idx} 
                      className={`entity-chip entity-${entity.type.toLowerCase()}`}
                    >
                      {entity.type === 'PERSON'   && '👤'}
                      {entity.type === 'LOCATION' && '📍'}
                      {entity.type === 'SCHEME'   && '📑'}
                      {' '}{entity.text}
                    </span>
                  ))}
                </div>
              </div>

              <div className="glass-card">
                <h3 style={{ marginBottom: '1rem' }}>Document Snapshots</h3>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                  {reportData.clippings && reportData.clippings.length > 0 ? (
                    reportData.clippings.map((snap, i) => (
                      <div key={i} style={{ borderRadius: '8px', overflow: 'hidden', border: '1px solid var(--border-color)' }}>
                        <img
                          src={`http://127.0.0.1:8000/${snap}`}
                          alt={`Snapshot ${i}`}
                          style={{ width: '100%', display: 'block' }}
                        />
                      </div>
                    ))
                  ) : (
                    <div style={{
                      width: '100%', height: '150px',
                      background: 'rgba(0,0,0,0.3)', borderRadius: '8px',
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      border: '1px dashed var(--border-color)'
                    }}>
                      <span style={{ color: 'var(--text-secondary)' }}>
                        Live Snapshot of "{reportData.metadata.keyword}"
                      </span>
                    </div>
                  )}
                  <p className="text-sub" style={{ fontSize: '0.8rem', marginTop: '0.5rem', fontStyle: 'italic' }}>
                    * Snapshots clipped from source document pages.
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
