# 🏛️ CivicGuide — Election Process Assistant

An interactive, AI-powered assistant that helps citizens understand the democratic election process — from voter registration to inauguration.

---

## 🎯 Vertical: Civic Education & Democratic Participation

---

## ☁️ Google Services Integrated (6 total)

| # | Google Service | How It's Used |
|---|---|---|
| 1 | **Google Gemini AI** | Core conversational AI — answers election questions |
| 2 | **Google Cloud Run** | Serverless deployment — auto-scales to demand |
| 3 | **Google Cloud Logging** | Structured request logs sent to Cloud Logging in production |
| 4 | **Google Cloud Translation API** | Detects user language; translates Q&A for non-English speakers |
| 5 | **Google Cloud Secret Manager** | Securely stores GEMINI_API_KEY in production |
| 6 | **Google Analytics 4** | Tracks usage patterns and popular topics via GA4 |
| +bonus | **Google Cloud Firestore** | Persists conversation history for analytics |
| +bonus | **Google Cloud Build** | CI/CD container building via `gcloud run deploy --source` |

---

## 🏗️ Architecture

```
User Browser
    │
    ▼
Google Cloud Run (Flask app)
    ├── Google Gemini AI          ← AI chat responses
    ├── Google Cloud Translation  ← Multi-language support
    ├── Google Secret Manager     ← Secure key storage
    ├── Google Cloud Firestore    ← Conversation persistence
    └── Google Cloud Logging      ← Structured logs
    
Google Analytics 4 (frontend)   ← Usage tracking
```

---

## 🚀 Setup & Run

### Local Development

```bash
# 1. Clone and enter directory
git clone https://github.com/YOUR_USERNAME/election-assistant.git
cd election-assistant

# 2. Create virtual environment
python -m venv venv
venv\Scripts\activate      # Windows
source venv/bin/activate   # Mac/Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Add your API key
echo "GEMINI_API_KEY=your_key_here" > .env

# 5. Run
python run.py
```

Visit → **http://localhost:8080**

### Google Cloud Run

```bash
gcloud run deploy election-assistant \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --set-env-vars GEMINI_API_KEY=your_key,GA_MEASUREMENT_ID=G-XXXXXXXXXX
```

### Using Secret Manager (Production)

```bash
# Store key in Secret Manager
echo -n "your_api_key" | gcloud secrets create GEMINI_API_KEY --data-file=-

# Grant Cloud Run access
gcloud secrets add-iam-policy-binding GEMINI_API_KEY \
  --member="serviceAccount:YOUR_PROJECT@appspot.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"

# Deploy without env var — app auto-fetches from Secret Manager
gcloud run deploy election-assistant --source . --region us-central1 \
  --set-env-vars GOOGLE_CLOUD_PROJECT=your-project-id \
  --allow-unauthenticated
```

---

## 🧪 Running Tests

```bash
# Run all tests
pytest tests/ -v

# Run with coverage report
pytest tests/ -v --cov=app --cov-report=term-missing

# Run specific test class
pytest tests/test_app.py::TestChatEndpoint -v
```

### Test Coverage Areas
- ✅ All API endpoints (health, timeline, topics, chat, languages)
- ✅ Smart response keyword matching (9 topics)
- ✅ Cache hit/miss/normalisation
- ✅ Security: XSS, SQL injection, Unicode, emoji
- ✅ Edge cases: empty input, oversized input, malformed JSON
- ✅ Data integrity: timeline structure, topic fields

---

## 📡 API Reference

| Endpoint | Method | Description |
|---|---|---|
| `GET /` | GET | Main web interface |
| `GET /api/health` | GET | Health check (Cloud Run probe) |
| `GET /api/timeline` | GET | 7-phase election timeline |
| `GET /api/topics` | GET | 8 quick-topic suggestions |
| `GET /api/languages` | GET | Supported languages list |
| `POST /api/chat` | POST | Send message to AI |

### Chat Request
```json
{
  "message": "How do I register to vote?",
  "history": [],
  "session_id": "user-abc-123"
}
```

### Chat Response
```json
{
  "response": "**How to Register to Vote** ...",
  "lang": "en",
  "elapsed_ms": 423
}
```

---

## 🔒 Security

- Non-root Docker user (UID 1000)
- Multi-stage Docker build (minimal runtime image)
- API key via Secret Manager (not env vars) in production
- Input validation: length limits, empty message rejection
- GZIP compression on all responses
- XSS-safe response handling in frontend

---

## ♿ Accessibility

- Semantic HTML (`<header>`, `<main>`, `<nav>`, `<footer>`, `<section>`)
- ARIA labels on interactive elements
- Keyboard navigation (Enter to send, Tab through nav)
- Sufficient color contrast (WCAG AA)
- Responsive design (mobile, tablet, desktop)
- Language selector for non-English speakers

---

## 🌐 Multi-Language Support

The app uses **Google Cloud Translation API** to:
1. Detect the language of the user's question
2. Translate it to English for processing
3. Translate the response back to the user's language

Supported: English, Spanish, French, German, Hindi, Chinese, Arabic, Portuguese

---

## ⚡ Performance

- **Response caching** — identical questions served from LRU cache (200-item max)
- **GZIP compression** — all responses compressed via Flask-Compress
- **Model fallback chain** — automatically tries 3 Gemini models on quota errors
- **Graceful degradation** — 9 rich built-in responses work without any API

---

## 📄 Environment Variables

| Variable | Required | Description |
|---|---|---|
| `GEMINI_API_KEY` | Yes (for AI) | Google Gemini API key |
| `GOOGLE_CLOUD_PROJECT` | Cloud Run only | GCP project ID |
| `GA_MEASUREMENT_ID` | Optional | Google Analytics 4 ID (e.g. G-XXXXXXXXXX) |
| `PORT` | No (default 8080) | Server port |
| `FLASK_ENV` | No | `development` or `production` |

---

## 📝 Assumptions

1. Default to US election system unless user specifies another country
2. Non-partisan stance — no party preferences or candidate recommendations
3. Free Gemini tier is sufficient for demo; billing enables full throughput
4. Firestore and Translation are optional — app degrades gracefully without them
5. Secret Manager is used only when `GOOGLE_CLOUD_PROJECT` is set

---

*Built for the Google Cloud AI Challenge · Python + Flask · Google Gemini AI · Google Cloud Run*
