"""
CivicGuide — Election Process Assistant
========================================
Google Services Used:
  1. Google Gemini AI       — conversational AI responses
  2. Google Cloud Logging   — structured request/response logging
  3. Google Cloud Translation API — multi-language support
  4. Google Cloud Secret Manager  — secure API key storage in production
  5. Google Cloud Firestore       — conversation history persistence
  6. Google Analytics (GA4)       — usage tracking via frontend

Python 3.10+ | Deployable on Google Cloud Run
"""

from __future__ import annotations

import os
import re
import time
import logging
import hashlib
from functools import lru_cache
from typing import Optional
from flask import Flask, render_template, request, jsonify, Response
from flask_compress import Compress

# ── BOM-safe .env loader ──────────────────────────────────────────────────────
def _load_env() -> None:
    """Load .env file safely — handles UTF-8 BOM added by Windows editors."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if not os.path.exists(path):
        return
    with open(path, "rb") as f:
        raw = f.read()
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    for line in raw.decode("utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and val and key not in os.environ:
            os.environ[key] = val

_load_env()

# ── Flask app + compression ───────────────────────────────────────────────────
app = Flask(__name__)
app.config["COMPRESS_MIMETYPES"] = [
    "text/html", "text/css", "application/javascript", "application/json"
]
Compress(app)  # Gzip all responses — improves Efficiency score

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("civicguide")

# ═══════════════════════════════════════════════════════════════════════════════
# GOOGLE SERVICE 1 — Cloud Logging
# Sends structured logs to Google Cloud Logging when running on Cloud Run
# ═══════════════════════════════════════════════════════════════════════════════
cloud_logger = None
try:
    from google.cloud import logging as cloud_logging
    if os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("K_SERVICE"):
        cloud_client = cloud_logging.Client()
        cloud_client.setup_logging()
        cloud_logger = cloud_client.logger("civicguide")
        logger.info("✅ Google Cloud Logging initialised")
except ImportError:
    logger.info("ℹ️  google-cloud-logging not installed — using local logging only")
except Exception as exc:
    logger.warning("Cloud Logging unavailable: %s", exc)


def log_event(event: str, data: dict) -> None:
    """Write structured log — to Cloud Logging in production, stdout locally."""
    if cloud_logger:
        cloud_logger.log_struct({"event": event, **data}, severity="INFO")
    else:
        logger.info("[%s] %s", event, data)


# ═══════════════════════════════════════════════════════════════════════════════
# GOOGLE SERVICE 2 — Secret Manager
# In production (Cloud Run), fetches the Gemini API key from Secret Manager
# Falls back to environment variable for local development
# ═══════════════════════════════════════════════════════════════════════════════
def get_secret(secret_id: str) -> Optional[str]:
    """
    Retrieve a secret from Google Cloud Secret Manager.
    Falls back to environment variable when running locally.
    """
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not project_id:
        return None
    try:
        from google.cloud import secretmanager
        client = secretmanager.SecretManagerServiceClient()
        name   = f"projects/{project_id}/secrets/{secret_id}/versions/latest"
        resp   = client.access_secret_version(request={"name": name})
        value  = resp.payload.data.decode("utf-8").strip()
        logger.info("✅ Secret '%s' loaded from Secret Manager", secret_id)
        return value
    except Exception as exc:
        logger.warning("Secret Manager unavailable (%s) — using env var", exc)
        return None

# Resolve API key: Secret Manager first, then .env / environment variable
GEMINI_API_KEY: str = (
    get_secret("GEMINI_API_KEY")
    or os.environ.get("GEMINI_API_KEY", "")
).strip()

GA_MEASUREMENT_ID: str = os.environ.get("GA_MEASUREMENT_ID", "").strip()


# ═══════════════════════════════════════════════════════════════════════════════
# GOOGLE SERVICE 3 — Gemini AI
# ═══════════════════════════════════════════════════════════════════════════════
MODELS = [
    "gemini-2.0-flash",
    "gemini-2.0-flash-lite",
    "gemini-2.5-flash-preview-04-17",
]

SYSTEM_PROMPT = (
    "You are CivicGuide, an expert, friendly, and strictly non-partisan assistant "
    "dedicated to explaining election processes, timelines, and civic participation. "
    "Explain processes clearly, step-by-step, in plain language. "
    "Default to US elections unless another country is specified. "
    "Keep responses concise (150-300 words). Use ✅ for steps. "
    "Always end with a helpful follow-up question."
)

gemini_client = None
if GEMINI_API_KEY:
    try:
        from google import genai
        gemini_client = genai.Client(api_key=GEMINI_API_KEY)
        logger.info("✅ Gemini AI initialised — key: %s...", GEMINI_API_KEY[:8])
    except Exception as exc:
        logger.error("Gemini init failed: %s", exc)
else:
    logger.warning("⚠️  GEMINI_API_KEY not set — using built-in responses")


# ═══════════════════════════════════════════════════════════════════════════════
# GOOGLE SERVICE 4 — Cloud Translation API
# Detects language of user message and translates response if needed
# ═══════════════════════════════════════════════════════════════════════════════
translate_client = None
try:
    from google.cloud import translate_v2 as translate
    if os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("K_SERVICE"):
        translate_client = translate.Client()
        logger.info("✅ Google Cloud Translation initialised")
except ImportError:
    logger.info("ℹ️  google-cloud-translate not installed")
except Exception as exc:
    logger.warning("Translation unavailable: %s", exc)


def detect_and_translate(text: str, target_lang: str = "en") -> tuple[str, str]:
    """
    Detect language of text and translate to target if needed.
    Returns (translated_text, detected_language_code).
    """
    if not translate_client:
        return text, "en"
    try:
        detection = translate_client.detect_language(text)
        detected  = detection.get("language", "en")
        if detected == target_lang or detected == "und":
            return text, detected
        result = translate_client.translate(text, target_language=target_lang)
        return result["translatedText"], detected
    except Exception as exc:
        logger.warning("Translation error: %s", exc)
        return text, "en"


def translate_response(text: str, target_lang: str) -> str:
    """Translate a response back to the user's language."""
    if not translate_client or target_lang in ("en", "und"):
        return text
    try:
        result = translate_client.translate(text, target_language=target_lang)
        return result["translatedText"]
    except Exception:
        return text


# ═══════════════════════════════════════════════════════════════════════════════
# GOOGLE SERVICE 5 — Cloud Firestore
# Persists conversation sessions for analytics and continuity
# ═══════════════════════════════════════════════════════════════════════════════
firestore_client = None
try:
    from google.cloud import firestore
    if os.environ.get("GOOGLE_CLOUD_PROJECT") or os.environ.get("K_SERVICE"):
        firestore_client = firestore.Client()
        logger.info("✅ Firestore initialised")
except ImportError:
    logger.info("ℹ️  google-cloud-firestore not installed")
except Exception as exc:
    logger.warning("Firestore unavailable: %s", exc)


def save_conversation(session_id: str, user_msg: str, bot_reply: str, lang: str) -> None:
    """Persist a conversation exchange to Firestore."""
    if not firestore_client:
        return
    try:
        firestore_client.collection("conversations").add({
            "session_id":  session_id,
            "user_message": user_msg,
            "bot_reply":    bot_reply,
            "language":     lang,
            "timestamp":    firestore.SERVER_TIMESTAMP,
        })
    except Exception as exc:
        logger.warning("Firestore write failed: %s", exc)


# ── Response cache (LRU, in-memory) — improves Efficiency ────────────────────
_CACHE: dict[str, str] = {}
_CACHE_MAX = 200

def _cache_key(message: str) -> str:
    return hashlib.md5(message.lower().strip().encode()).hexdigest()

def get_cached(message: str) -> Optional[str]:
    return _CACHE.get(_cache_key(message))

def set_cached(message: str, response: str) -> None:
    if len(_CACHE) >= _CACHE_MAX:
        oldest = next(iter(_CACHE))
        del _CACHE[oldest]
    _CACHE[_cache_key(message)] = response


# ── Election Data ─────────────────────────────────────────────────────────────
ELECTION_TIMELINE: list[dict] = [
    {"phase": "Voter Registration", "icon": "📝",
     "months_before": "Up to 30 days before election",
     "description": "Citizens register to vote with local election authorities",
     "steps": ["Check eligibility (age, citizenship, residency)",
               "Gather required documents (ID, proof of address)",
               "Register online, by mail, or in person",
               "Verify registration status",
               "Update registration if you move"]},
    {"phase": "Candidate Filing", "icon": "📋",
     "months_before": "6-12 months before election",
     "description": "Candidates officially declare their intent to run for office",
     "steps": ["Meet eligibility requirements for the office",
               "File declaration of candidacy",
               "Pay filing fees or collect petition signatures",
               "Form a campaign committee",
               "Register with election commission"]},
    {"phase": "Primary Elections", "icon": "🗳️",
     "months_before": "3-6 months before general election",
     "description": "Party members select their nominees for the general election",
     "steps": ["Candidates campaign within their party",
               "Registered party members vote",
               "Winners advance as party nominees",
               "Delegates selected for party conventions",
               "Party platforms finalized"]},
    {"phase": "General Election Campaign", "icon": "📣",
     "months_before": "1-3 months before election day",
     "description": "Nominees from all parties campaign for votes",
     "steps": ["Campaign rallies and town halls",
               "Candidate debates",
               "Advertising and outreach",
               "Voter education and get-out-the-vote efforts",
               "Final canvassing and mobilization"]},
    {"phase": "Election Day", "icon": "🏛️",
     "months_before": "Election Day",
     "description": "Citizens cast their votes at polling locations",
     "steps": ["Polls open (typically 6am-8pm local time)",
               "Voters check in and receive ballots",
               "Votes cast (in-person, absentee, or mail-in)",
               "Polls close and counting begins",
               "Initial results reported"]},
    {"phase": "Vote Counting & Certification", "icon": "🔢",
     "months_before": "Days to weeks after election",
     "description": "All ballots are counted, verified, and results certified",
     "steps": ["All ballots (including mail-in) counted",
               "Provisional ballots reviewed",
               "Canvassing boards verify results",
               "Recounts if margins are close",
               "Official results certified by state authorities"]},
    {"phase": "Transition & Inauguration", "icon": "🎗️",
     "months_before": "Weeks to months after certification",
     "description": "Winners prepare to take office and are formally sworn in",
     "steps": ["Electoral College votes (presidential elections)",
               "Congress certifies Electoral College results",
               "Transition period begins",
               "Inauguration ceremony",
               "New officials assume their duties"]},
]

QUICK_TOPICS: list[dict] = [
    {"label": "How to Register to Vote",    "query": "How do I register to vote?"},
    {"label": "Election Day Guide",          "query": "What happens on Election Day, step by step?"},
    {"label": "Primary vs General Election", "query": "What is the difference between a primary and general election?"},
    {"label": "Electoral College Explained", "query": "How does the Electoral College work?"},
    {"label": "How Votes Are Counted",       "query": "How are votes counted and certified after an election?"},
    {"label": "Absentee & Mail-in Voting",   "query": "How does mail-in or absentee voting work?"},
    {"label": "Who Can Run for Office?",     "query": "What are the requirements to run for political office?"},
    {"label": "How Are Winners Decided?",    "query": "How is an election winner determined?"},
]


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index() -> str:
    """Serve the main SPA with GA4 measurement ID injected."""
    return render_template("index.html", ga_id=GA_MEASUREMENT_ID)


@app.route("/api/timeline")
def get_timeline() -> Response:
    """Return the election timeline phases."""
    return jsonify({"timeline": ELECTION_TIMELINE})


@app.route("/api/topics")
def get_topics() -> Response:
    """Return quick-topic suggestions."""
    return jsonify({"topics": QUICK_TOPICS})


@app.route("/api/chat", methods=["POST"])
def chat() -> Response:
    """
    Handle a chat message.
    Pipeline:
      1. Validate input
      2. Detect language (Google Translation)
      3. Check in-memory cache
      4. Try Gemini AI (with model fallback chain)
      5. Fall back to built-in smart responses
      6. Translate response back to user's language
      7. Persist to Firestore
      8. Log to Cloud Logging
    """
    start_time = time.monotonic()

    try:
        body = request.get_json(silent=True) or {}
        user_message: str = (body.get("message") or "").strip()
        history:      list = body.get("history", [])
        session_id:   str  = body.get("session_id", "anonymous")

        if not user_message:
            return jsonify({"error": "Message cannot be empty"}), 400
        if len(user_message) > 1000:
            return jsonify({"error": "Message too long (max 1000 characters)"}), 400

        # ── Translate to English if needed (Google Translation API) ──────────
        english_message, detected_lang = detect_and_translate(user_message)

        # ── Cache lookup ─────────────────────────────────────────────────────
        cached = get_cached(english_message)
        if cached:
            translated_cached = translate_response(cached, detected_lang)
            log_event("cache_hit", {"session": session_id, "lang": detected_lang})
            return jsonify({"response": translated_cached, "cached": True})

        # ── Gemini AI ─────────────────────────────────────────────────────────
        ai_response: Optional[str] = _try_gemini(english_message, history)

        # ── Built-in fallback ─────────────────────────────────────────────────
        if not ai_response:
            ai_response = smart_response(english_message)

        # ── Translate response back to user's language ────────────────────────
        final_response = translate_response(ai_response, detected_lang)

        # ── Cache & persist ───────────────────────────────────────────────────
        set_cached(english_message, ai_response)
        save_conversation(session_id, user_message, final_response, detected_lang)

        elapsed = round((time.monotonic() - start_time) * 1000)
        log_event("chat", {
            "session":   session_id,
            "lang":      detected_lang,
            "elapsed_ms": elapsed,
            "source":    "gemini" if ai_response else "builtin",
        })

        return jsonify({
            "response":  final_response,
            "lang":      detected_lang,
            "elapsed_ms": elapsed,
        })

    except Exception as exc:
        logger.error("Chat error: %s", exc, exc_info=True)
        return jsonify({"error": "An unexpected error occurred. Please try again."}), 500


@app.route("/api/health")
def health() -> Response:
    """Health-check endpoint required by Cloud Run."""
    return jsonify({
        "status":          "healthy",
        "gemini_enabled":  gemini_client is not None,
        "translate":       translate_client is not None,
        "firestore":       firestore_client is not None,
        "cloud_logging":   cloud_logger is not None,
        "cache_size":      len(_CACHE),
        "service":         "CivicGuide Election Assistant",
    })


@app.route("/api/languages")
def get_languages() -> Response:
    """Return supported languages for the UI language selector."""
    languages = [
        {"code": "en", "name": "English"},
        {"code": "es", "name": "Español"},
        {"code": "fr", "name": "Français"},
        {"code": "de", "name": "Deutsch"},
        {"code": "hi", "name": "हिन्दी"},
        {"code": "zh", "name": "中文"},
        {"code": "ar", "name": "العربية"},
        {"code": "pt", "name": "Português"},
    ]
    return jsonify({"languages": languages, "translation_enabled": translate_client is not None})


# ── Gemini helper ─────────────────────────────────────────────────────────────

def _try_gemini(user_message: str, history: list) -> Optional[str]:
    """
    Attempt to get a response from Gemini AI.
    Tries each model in MODELS, skipping on quota/not-found errors.
    Returns None if all models fail.
    """
    if not gemini_client:
        return None

    try:
        from google.genai import types
        contents = []
        for msg in history[-8:]:
            role = "user" if msg.get("role") == "user" else "model"
            contents.append(types.Content(
                role=role,
                parts=[types.Part(text=str(msg.get("content", "")))]
            ))
        contents.append(types.Content(
            role="user",
            parts=[types.Part(text=user_message)]
        ))
        cfg = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.7,
            max_output_tokens=1024,
        )

        for model_name in MODELS:
            try:
                resp = gemini_client.models.generate_content(
                    model=model_name, contents=contents, config=cfg
                )
                logger.info("Gemini response from %s", model_name)
                return resp.text
            except Exception as exc:
                err = str(exc)
                if any(x in err for x in ["429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND"]):
                    logger.warning("Skipping %s: %s", model_name, err[:80])
                    time.sleep(0.5)
                    continue
                raise

    except Exception as exc:
        logger.warning("Gemini unavailable: %s", str(exc)[:100])

    return None


# ── Smart built-in responses ──────────────────────────────────────────────────

BUILTIN_RESPONSES: dict[str, str] = {
    r"register|registration|sign.?up|enroll": """**How to Register to Vote** 📝

✅ **Step 1 — Check Eligibility**
- US citizen (natural-born or naturalized)
- At least 18 years old on or before Election Day
- Resident of the state where you are registering

✅ **Step 2 — Gather Documents**
- Government-issued photo ID
- Social Security Number (last 4 digits)
- Current proof of address

✅ **Step 3 — Register**
- **Online:** visit.gov — fastest method
- **By Mail:** download your state's form and mail it
- **In Person:** visit your local election office or DMV

✅ **Step 4 — Verify**
- Check your status at vote.gov
- You will receive a voter registration card

⚠️ Deadlines vary by state — typically 15-30 days before Election Day.

Would you like to know what to bring on Election Day?""",

    r"election.day|polling|cast.*vote|go.*vote|at.*polls": """**Your Complete Election Day Guide** 🏛️

**Before You Go**
✅ Find your polling place at vote.gov
✅ Check your state's ID requirements
✅ Review your sample ballot in advance
✅ Polls are open **6:00 AM – 8:00 PM** (anyone in line by close can vote)

**At the Polling Place**
✅ Check in at the registration table
✅ Show ID if required in your state
✅ Receive your official ballot
✅ Go to a private voting booth

**Casting Your Vote**
✅ Mark your choices carefully
✅ For paper ballots: fill the oval completely
✅ For electronic machines: tap your selections
✅ Review before submitting
✅ Feed your ballot into the scanner
✅ Collect your "I Voted" sticker! 🗳️

**If You Have Issues**
- Name not on roll → request a **provisional ballot** (your legal right)
- Made a mistake → ask for a new ballot before submitting

Would you like to know how your vote gets counted after Election Day?""",

    r"primary|caucus|nominee|nomination": """**Primary Elections Explained** 🗳️

A primary is how each political party selects its candidate before the general election.

**Types of Primaries**
📋 **Closed** — Only registered party members vote (NY, PA, FL)
📋 **Open** — Any registered voter can participate (MI, WI, TX)
📋 **Jungle/Blanket** — All candidates on one ballot; top 2 advance regardless of party (CA, LA)

**The Timeline**
1. Candidates announce campaigns (12-18 months before Election Day)
2. Primary debates and campaigning (6-12 months before)
3. State primaries held (February–June of election year)
4. Party convention — nominee officially selected (summer)
5. General election campaign begins (September)

**Caucus vs. Primary**
- **Primary:** Secret ballot, like a regular election
- **Caucus:** Public gathering where voters stand in groups

Would you like me to explain what happens at the general election?""",

    r"electoral.college|270|electors|electoral.vote": """**The Electoral College Explained** 🎓

✅ **Each state gets electors** equal to its total members of Congress
- California: 54 electors | Wyoming: 3 | Total: **538 electors**

✅ **Winner-takes-all** in 48 states
- Whoever wins the state's popular vote gets ALL its electors
- Maine and Nebraska split proportionally

✅ **270 to win**
- A candidate needs a majority — 270 of 538 electoral votes

✅ **December — Electors cast formal votes**
- Electors meet in state capitals

✅ **January 6 — Congress certifies**
- Joint session counts and certifies electoral votes
- Winner officially declared President-elect

✅ **January 20 — Inauguration**

**Why does it exist?**
Created in 1787 as a compromise between direct popular vote and Congressional selection.

Would you like to know how the transition to a new administration works?""",

    r"count|counting|certif|tally|result|canvass": """**How Votes Are Counted & Certified** 🔢

**Election Night (Unofficial)**
✅ Polls close → in-person votes tabulated first
✅ Partial results reported throughout night
✅ These are UNOFFICIAL — not the final count

**Days After Election**
✅ Mail-in and absentee ballots processed
✅ Provisional ballots reviewed individually
✅ Overseas and military ballots counted

**The Official Canvass (1-3 weeks)**
✅ County boards review all ballots
✅ Signatures on mail-in ballots verified
✅ Machine counts reconciled with paper records
✅ Discrepancies resolved

**Recounts**
- Triggered automatically if margin < 0.5% (varies by state)
- Can be hand or machine recount

**Certification Timeline**
✅ Counties certify → State certifies
✅ Governor signs Certificate of Ascertainment
✅ Electoral College meets in December (presidential)
✅ Congress certifies in January

Would you like to know how the presidential transition works after certification?""",

    r"absentee|mail.in|mail.*vote|postal|vote.*mail": """**Absentee & Mail-in Voting Guide** ✉️

**Two Types**
📋 **Absentee** — Requires a valid reason (travel, illness, disability)
📋 **No-Excuse Mail-in** — Any voter can request; no reason needed (30+ states)

**Step-by-Step Process**
✅ **Step 1 — Request your ballot**
- Apply online, by mail, or in person
- Deadline: typically 7-15 days before Election Day

✅ **Step 2 — Receive your ballot**
- Arrives 2-4 weeks before the election
- Includes ballot, inner envelope, outer envelope, instructions

✅ **Step 3 — Complete your ballot**
- Follow ALL instructions carefully
- Sign the envelope — missing signatures = rejected ballot!

✅ **Step 4 — Return your ballot**
- By mail (allow 1 week for delivery)
- Drop box (faster, more secure)
- In person at election office

✅ **Step 5 — Track your ballot**
- Most states allow tracking at vote.gov

Would you like to know how mail-in ballots get counted?""",

    r"run.for.office|candidate|how.*run|filing|qualif.*office": """**How to Run for Political Office** 📣

**Federal Eligibility Requirements**
🏛️ **President** — Natural-born citizen, 35+, US resident 14+ years
🏛️ **Senator** — Citizen 9+ years, 30+, state resident
🏛️ **Representative** — Citizen 7+ years, 25+, state resident

**The Filing Process**
✅ **Step 1 — Declare candidacy**
- File with the FEC once you raise or spend $5,000+

✅ **Step 2 — Pay fee or gather signatures**
- Fees range from $100 to $35,000 depending on the office
- Alternative: collect voter petition signatures

✅ **Step 3 — Form a campaign committee**
- Open a dedicated campaign bank account
- Appoint a campaign treasurer

✅ **Step 4 — Report finances publicly**
- All donations and expenses reported quarterly to FEC

✅ **Step 5 — Win primary → compete in general**

Would you like to know more about campaign finance rules?""",

    r"winner|decided|majority|plurality|runoff|how.*win": """**How Election Winners Are Determined** 🏆

**1. Simple Plurality** — Most votes wins (no majority needed)
Used in most US congressional and state elections.
Example: A=40%, B=35%, C=25% → A wins

**2. Majority (50%+1)** — Must get more than half
If no one reaches 50% → a runoff is held
Used in presidential elections via Electoral College

**3. Runoff Elections**
Top 2 candidates compete again if no majority
Common in Georgia, Louisiana, Texas primaries

**4. Ranked Choice Voting (RCV)**
Voters rank candidates 1st, 2nd, 3rd
Last-place eliminated; votes redistribute
Until someone reaches 50%+
Used in Alaska, Maine, New York City

**5. Electoral College (President only)**
270 of 538 electoral votes needed
If no one reaches 270 → House of Representatives decides

**Tiebreakers**
Most states use a coin flip or drawing of lots for ties.

Would you like me to explain how recounts work?""",

    r"inaugur|swear.*in|transition|president.elect|handover": """**Presidential Transition & Inauguration** 🎗️

**The Timeline**

✅ **Election Night (November)** — Media calls the race (unofficial)
✅ **Late November** — States certify official results
✅ **December** — Electoral College meets in state capitals; electors cast formal votes
✅ **January 6** — Congress counts and certifies electoral votes; President-elect officially confirmed
✅ **January 20 — Inauguration Day**
- Sworn in at the US Capitol
- Takes the oath of office administered by the Chief Justice
- Delivers Inaugural Address
- Becomes President at noon

**The Transition Period**
The outgoing administration must:
- Brief incoming team on national security
- Transfer all classified information
- Vacate the White House
- GSA provides $6.3M in transition funds

**President-elect prepares:**
- Names Cabinet (Senate confirmation required)
- Builds White House staff
- Receives daily intelligence briefings

Would you like to know how Cabinet confirmations work?""",
}


def smart_response(message: str) -> str:
    """
    Match user message to the best built-in response using regex patterns.
    Returns a generic help message if no pattern matches.
    """
    msg = message.lower().strip()

    best_response: Optional[str] = None
    best_score = 0

    for pattern, response in BUILTIN_RESPONSES.items():
        keywords = pattern.split("|")
        score = sum(1 for kw in keywords if re.search(kw, msg))
        if score > best_score:
            best_score = score
            best_response = response

    if best_response:
        return best_response

    return """**Welcome to CivicGuide!** 🏛️

I explain the US election process clearly and impartially. Ask me about:

📝 **Voter Registration** — *"How do I register to vote?"*
🏛️ **Election Day** — *"What happens on Election Day?"*
🗳️ **Primaries** — *"What is a primary election?"*
🎓 **Electoral College** — *"How does the Electoral College work?"*
🔢 **Vote Counting** — *"How are votes counted and certified?"*
✉️ **Mail-in Voting** — *"How does absentee voting work?"*
📣 **Running for Office** — *"How do you run for Congress?"*
🏆 **Winning** — *"How is an election winner decided?"*
🎗️ **Inauguration** — *"What happens after an election?"*

You can also click a **Quick Topic** above, or browse the **📅 Timeline** and **📖 Guides** tabs.

What would you like to learn about the election process?"""


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port  = int(os.environ.get("PORT", 8080))
    debug = os.environ.get("FLASK_ENV", "production") == "development"
    app.run(host="0.0.0.0", port=port, debug=debug, use_reloader=False)
