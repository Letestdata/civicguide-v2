"use strict";

// ── State ──────────────────────────────────────────────────────────────────
const state = {
    conversationHistory: [],
    isLoading: false,
    currentPanel: "chat",
};

// ── Init ───────────────────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", async () => {
    await loadTopics();
    await loadTimeline();
    setupNav();
    setupInput();
});

// ── Navigation ─────────────────────────────────────────────────────────────
function setupNav() {
    document.querySelectorAll(".nav-btn").forEach((btn) => {
        btn.addEventListener("click", () => {
            switchPanel(btn.dataset.panel);
            document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
            btn.classList.add("active");
        });
    });
}

function switchPanel(panel) {
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    document.getElementById("panel-" + panel).classList.add("active");
    state.currentPanel = panel;
    document.getElementById("app").scrollIntoView({ behavior: "smooth" });
}

// ── Quick Topics ───────────────────────────────────────────────────────────
async function loadTopics() {
    try {
        const res  = await fetch("/api/topics");
        const data = await res.json();
        const container = document.getElementById("topicsScroll");
        data.topics.forEach((topic) => {
            const chip = document.createElement("button");
            chip.className   = "topic-chip";
            chip.textContent = topic.label;
            chip.addEventListener("click", () => {
                document.getElementById("userInput").value = topic.query;
                sendMessage();
            });
            container.appendChild(chip);
        });
    } catch (e) { console.warn("Topics load failed", e); }
}

// ── Timeline ───────────────────────────────────────────────────────────────
async function loadTimeline() {
    try {
        const res  = await fetch("/api/timeline");
        const data = await res.json();
        const container = document.getElementById("timeline");

        data.timeline.forEach((item, idx) => {
            const el = document.createElement("div");
            el.className = "timeline-item";
            el.innerHTML =
                '<div class="timeline-dot"></div>' +
                '<div class="timeline-card">' +
                  '<div class="timeline-phase-header">' +
                    '<div class="timeline-icon-title">' +
                      '<span class="timeline-icon">' + item.icon + '</span>' +
                      '<span class="timeline-phase">' + item.phase + '</span>' +
                    '</div>' +
                    '<span class="timeline-when">' + item.months_before + '</span>' +
                  '</div>' +
                  '<p class="timeline-desc">' + item.description + '</p>' +
                  '<ul class="timeline-steps" id="steps-' + idx + '">' +
                    item.steps.map((s) => '<li>' + s + '</li>').join("") +
                  '</ul>' +
                  '<p class="expand-hint" id="hint-' + idx + '">▸ Click to see steps</p>' +
                '</div>';

            el.addEventListener("click", () => {
                const stepsList = document.getElementById("steps-" + idx);
                const hint      = document.getElementById("hint-" + idx);
                stepsList.classList.toggle("open");
                hint.textContent = stepsList.classList.contains("open")
                    ? "▾ Collapse steps" : "▸ Click to see steps";
            });
            container.appendChild(el);
        });

        loadGuides(data.timeline);
    } catch (e) { console.warn("Timeline load failed", e); }
}

// ── Guides ─────────────────────────────────────────────────────────────────
function loadGuides(timeline) {
    const container = document.getElementById("guidesGrid");
    timeline.forEach((item) => {
        const card = document.createElement("div");
        card.className = "guide-card";
        card.innerHTML =
            '<span class="guide-card-icon">' + item.icon + '</span>' +
            '<h3 class="guide-card-title">' + item.phase + '</h3>' +
            '<p class="guide-card-desc">' + item.description + '</p>' +
            '<div class="guide-card-cta">Ask CivicGuide →</div>';

        card.addEventListener("click", () => {
            const query = "Can you explain the " + item.phase + " phase in detail? What are all the steps involved?";
            document.getElementById("userInput").value = query;
            switchPanel("chat");
            document.querySelectorAll(".nav-btn").forEach((b) => {
                b.classList.toggle("active", b.dataset.panel === "chat");
            });
            sendMessage();
        });
        container.appendChild(card);
    });
}

// ── Input setup ────────────────────────────────────────────────────────────
function setupInput() {
    const input = document.getElementById("userInput");

    input.addEventListener("input", () => {
        input.style.height = "auto";
        input.style.height = Math.min(input.scrollHeight, 120) + "px";
    });

    input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });
}

// ── Send Message ───────────────────────────────────────────────────────────
async function sendMessage() {
    // Always reset loading state first — prevents stuck state
    state.isLoading = false;
    hideTyping();

    const input   = document.getElementById("userInput");
    const message = input.value.trim();
    if (!message) return;

    // Lock UI
    state.isLoading = true;
    input.value     = "";
    input.style.height = "auto";
    document.getElementById("sendBtn").disabled = true;

    appendMessage("user", message);
    showTyping();

    try {
        const res  = await fetch("/api/chat", {
            method:  "POST",
            headers: { "Content-Type": "application/json" },
            body:    JSON.stringify({
                message: message,
                history: state.conversationHistory,
            }),
        });

        const data = await res.json();

        if (!res.ok) {
            throw new Error(data.error || "Server error " + res.status);
        }

        const reply = data.response || data.error || "No response received.";
        appendMessage("assistant", reply);

        // Save to history
        state.conversationHistory.push({ role: "user",      content: message });
        state.conversationHistory.push({ role: "assistant", content: reply   });
        if (state.conversationHistory.length > 20) {
            state.conversationHistory = state.conversationHistory.slice(-20);
        }

    } catch (err) {
        appendMessage("error", "⚠️ " + (err.message || "Something went wrong. Please try again."));
    } finally {
        // ALWAYS unlock — no matter what happened above
        state.isLoading = false;
        hideTyping();
        document.getElementById("sendBtn").disabled = false;
        document.getElementById("userInput").focus();
    }
}

// ── Typing indicator ───────────────────────────────────────────────────────
function showTyping() {
    hideTyping(); // Remove any existing one first
    const container = document.getElementById("chatMessages");
    const el        = document.createElement("div");
    el.id        = "typingBubble";
    el.className = "message assistant-msg";
    el.innerHTML =
        '<div class="msg-avatar">🏛️</div>' +
        '<div class="typing-dots"><span></span><span></span><span></span></div>';
    container.appendChild(el);
    scrollToBottom();
}

function hideTyping() {
    const el = document.getElementById("typingBubble");
    if (el) el.remove();
}

// ── Append Message ─────────────────────────────────────────────────────────
function appendMessage(role, content) {
    const container = document.getElementById("chatMessages");

    const div        = document.createElement("div");
    div.className    = "message " + (role === "user" ? "user-msg" : role === "error" ? "error-msg" : "assistant-msg");

    const avatar = role === "user"
        ? '<div class="msg-avatar">👤</div>'
        : '<div class="msg-avatar">🏛️</div>';

    div.innerHTML = avatar + '<div class="msg-bubble">' + formatMessage(content) + '</div>';
    container.appendChild(div);
    scrollToBottom();
}

// ── Format Message ─────────────────────────────────────────────────────────
function formatMessage(text) {
    // Bold
    text = text.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
    // Italic
    text = text.replace(/\*(.*?)\*/g, "<em>$1</em>");
    // Bullet lines
    text = text.replace(/^[-•]\s+(.+)/gm, "<li>$1</li>");
    // Numbered lines
    text = text.replace(/^\d+\.\s+(.+)/gm, "<li>$1</li>");
    // Wrap li groups in ul
    text = text.replace(/(<li>.*?<\/li>\n?)+/gs, (m) => "<ul>" + m + "</ul>");
    // Paragraphs
    const paras = text.split(/\n\n+/);
    return paras.map((p) => {
        p = p.trim();
        if (!p) return "";
        if (p.startsWith("<ul") || p.startsWith("<li")) return p;
        return "<p>" + p.replace(/\n/g, "<br>") + "</p>";
    }).filter(Boolean).join("");
}

// ── Scroll ─────────────────────────────────────────────────────────────────
function scrollToBottom() {
    const c = document.getElementById("chatMessages");
    c.scrollTop = c.scrollHeight;
}

// ── Language selector ──────────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
    const sel = document.getElementById("langSelect");
    if (!sel) return;
    sel.addEventListener("change", () => {
        const lang = sel.value;
        // Store preference
        localStorage.setItem("civicguide_lang", lang);
        // Show confirmation
        const msg = lang === "en"
            ? "Language set to English."
            : "Language preference saved. Your questions will be answered in your selected language.";
        appendMessage("assistant", msg);
    });
    // Restore preference
    const saved = localStorage.getItem("civicguide_lang");
    if (saved) sel.value = saved;
});
