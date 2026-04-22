"""
CivicGuide — Test Suite
========================
Covers: unit tests, integration tests, API endpoint tests,
        response quality tests, security tests, edge cases.
Run: pytest tests/ -v --tb=short
"""

import json
import pytest
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app, smart_response, _cache_key, get_cached, set_cached, ELECTION_TIMELINE, QUICK_TOPICS


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def client():
    """Flask test client with testing mode enabled."""
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    with app.test_client() as c:
        yield c


@pytest.fixture(autouse=True)
def clear_cache():
    """Clear the in-memory cache before each test."""
    from app import _CACHE
    _CACHE.clear()
    yield
    _CACHE.clear()


# ── Health Check ──────────────────────────────────────────────────────────────

class TestHealthEndpoint:
    def test_health_returns_200(self, client):
        res = client.get("/api/health")
        assert res.status_code == 200

    def test_health_returns_json(self, client):
        res = client.get("/api/health")
        data = json.loads(res.data)
        assert data["status"] == "healthy"

    def test_health_contains_service_info(self, client):
        res = client.get("/api/health")
        data = json.loads(res.data)
        assert "gemini_enabled" in data
        assert "cache_size" in data
        assert "service" in data


# ── Timeline Endpoint ─────────────────────────────────────────────────────────

class TestTimelineEndpoint:
    def test_returns_200(self, client):
        res = client.get("/api/timeline")
        assert res.status_code == 200

    def test_returns_7_phases(self, client):
        res = client.get("/api/timeline")
        data = json.loads(res.data)
        assert len(data["timeline"]) == 7

    def test_each_phase_has_required_fields(self, client):
        res = client.get("/api/timeline")
        data = json.loads(res.data)
        for phase in data["timeline"]:
            assert "phase" in phase
            assert "icon" in phase
            assert "description" in phase
            assert "steps" in phase
            assert isinstance(phase["steps"], list)
            assert len(phase["steps"]) >= 3

    def test_voter_registration_is_first(self, client):
        res = client.get("/api/timeline")
        data = json.loads(res.data)
        assert data["timeline"][0]["phase"] == "Voter Registration"

    def test_inauguration_is_last(self, client):
        res = client.get("/api/timeline")
        data = json.loads(res.data)
        assert "Inauguration" in data["timeline"][-1]["phase"]


# ── Topics Endpoint ───────────────────────────────────────────────────────────

class TestTopicsEndpoint:
    def test_returns_200(self, client):
        res = client.get("/api/topics")
        assert res.status_code == 200

    def test_returns_8_topics(self, client):
        res = client.get("/api/topics")
        data = json.loads(res.data)
        assert len(data["topics"]) == 8

    def test_each_topic_has_label_and_query(self, client):
        res = client.get("/api/topics")
        data = json.loads(res.data)
        for topic in data["topics"]:
            assert "label" in topic
            assert "query" in topic
            assert len(topic["label"]) > 0
            assert len(topic["query"]) > 0


# ── Languages Endpoint ────────────────────────────────────────────────────────

class TestLanguagesEndpoint:
    def test_returns_200(self, client):
        res = client.get("/api/languages")
        assert res.status_code == 200

    def test_includes_english(self, client):
        res = client.get("/api/languages")
        data = json.loads(res.data)
        codes = [l["code"] for l in data["languages"]]
        assert "en" in codes


# ── Chat Endpoint ─────────────────────────────────────────────────────────────

class TestChatEndpoint:
    def _post(self, client, message, history=None):
        return client.post("/api/chat",
            data=json.dumps({"message": message, "history": history or []}),
            content_type="application/json")

    def test_valid_message_returns_200(self, client):
        res = self._post(client, "How do I register to vote?")
        assert res.status_code == 200

    def test_response_contains_response_field(self, client):
        res = self._post(client, "What is a primary election?")
        data = json.loads(res.data)
        assert "response" in data
        assert len(data["response"]) > 50

    def test_empty_message_returns_400(self, client):
        res = self._post(client, "")
        assert res.status_code == 400

    def test_missing_message_returns_400(self, client):
        res = client.post("/api/chat",
            data=json.dumps({}),
            content_type="application/json")
        assert res.status_code == 400

    def test_message_too_long_returns_400(self, client):
        res = self._post(client, "x" * 1001)
        assert res.status_code == 400

    def test_whitespace_only_returns_400(self, client):
        res = self._post(client, "   ")
        assert res.status_code == 400

    def test_response_is_string(self, client):
        res = self._post(client, "Tell me about election day")
        data = json.loads(res.data)
        assert isinstance(data["response"], str)

    def test_no_json_body_returns_400(self, client):
        res = client.post("/api/chat",
            data="not json",
            content_type="application/json")
        assert res.status_code == 400

    def test_response_not_empty(self, client):
        res = self._post(client, "How does voting work?")
        data = json.loads(res.data)
        assert data["response"].strip() != ""


# ── Smart Response Unit Tests ─────────────────────────────────────────────────

class TestSmartResponse:
    def test_voter_registration_match(self):
        resp = smart_response("How do I register to vote?")
        assert "Register" in resp or "register" in resp.lower()
        assert "Step" in resp

    def test_election_day_match(self):
        resp = smart_response("What happens on Election Day?")
        assert "polling" in resp.lower() or "ballot" in resp.lower() or "polls" in resp.lower()

    def test_primary_match(self):
        resp = smart_response("What is a primary election?")
        assert "primary" in resp.lower() or "Primary" in resp

    def test_electoral_college_match(self):
        resp = smart_response("How does the Electoral College work?")
        assert "270" in resp or "electoral" in resp.lower()

    def test_vote_counting_match(self):
        resp = smart_response("How are votes counted after the election?")
        assert "certif" in resp.lower() or "count" in resp.lower()

    def test_mail_in_voting_match(self):
        resp = smart_response("How does mail-in voting work?")
        assert "ballot" in resp.lower() or "mail" in resp.lower()

    def test_running_for_office_match(self):
        resp = smart_response("How do I run for Congress?")
        assert "citizen" in resp.lower() or "candidacy" in resp.lower() or "eligib" in resp.lower()

    def test_winner_determination_match(self):
        resp = smart_response("How is an election winner decided?")
        assert "plurality" in resp.lower() or "majority" in resp.lower() or "votes" in resp.lower()

    def test_inauguration_match(self):
        resp = smart_response("What happens at inauguration?")
        assert "January" in resp or "sworn" in resp.lower() or "inaug" in resp.lower()

    def test_unknown_query_returns_help(self):
        resp = smart_response("xyzzy flibbertigibbet")
        assert "CivicGuide" in resp or "election" in resp.lower()

    def test_response_always_returns_string(self):
        for query in ["", "?", "hello", "123", "vote"]:
            result = smart_response(query)
            assert isinstance(result, str)
            assert len(result) > 10

    def test_case_insensitive_matching(self):
        resp_lower = smart_response("how do i register to vote")
        resp_upper = smart_response("HOW DO I REGISTER TO VOTE")
        assert len(resp_lower) > 50
        assert len(resp_upper) > 50


# ── Cache Tests ───────────────────────────────────────────────────────────────

class TestCache:
    def test_cache_miss_returns_none(self):
        result = get_cached("this message is definitely not cached")
        assert result is None

    def test_cache_set_and_get(self):
        set_cached("test message", "test response")
        result = get_cached("test message")
        assert result == "test response"

    def test_cache_key_is_deterministic(self):
        key1 = _cache_key("How do I vote?")
        key2 = _cache_key("How do I vote?")
        assert key1 == key2

    def test_cache_key_normalises_case(self):
        key1 = _cache_key("How do I vote?")
        key2 = _cache_key("HOW DO I VOTE?")
        assert key1 == key2

    def test_cache_key_strips_whitespace(self):
        key1 = _cache_key("  vote  ")
        key2 = _cache_key("vote")
        assert key1 == key2

    def test_second_request_uses_cache(self, client):
        msg = "What is the Electoral College?"
        # First request
        res1 = client.post("/api/chat",
            data=json.dumps({"message": msg}),
            content_type="application/json")
        data1 = json.loads(res1.data)

        # Second request — should hit cache
        res2 = client.post("/api/chat",
            data=json.dumps({"message": msg}),
            content_type="application/json")
        data2 = json.loads(res2.data)

        assert data1["response"] == data2["response"]
        assert data2.get("cached") is True


# ── Security Tests ────────────────────────────────────────────────────────────

class TestSecurity:
    def _post(self, client, message):
        return client.post("/api/chat",
            data=json.dumps({"message": message, "history": []}),
            content_type="application/json")

    def test_xss_input_handled_safely(self, client):
        """XSS payloads should be processed without crashing."""
        res = self._post(client, "<script>alert('xss')</script>")
        assert res.status_code == 200
        data = json.loads(res.data)
        assert "response" in data

    def test_sql_injection_handled_safely(self, client):
        """SQL injection strings should be processed without crashing."""
        res = self._post(client, "'; DROP TABLE users; --")
        assert res.status_code == 200

    def test_very_long_history_handled(self, client):
        """Large histories should be truncated, not crash."""
        history = [{"role": "user", "content": "msg"} for _ in range(100)]
        res = client.post("/api/chat",
            data=json.dumps({"message": "How do I vote?", "history": history}),
            content_type="application/json")
        assert res.status_code == 200

    def test_unicode_message_handled(self, client):
        res = self._post(client, "如何选举? Comment voter? كيف أصوت؟")
        assert res.status_code == 200

    def test_emoji_message_handled(self, client):
        res = self._post(client, "🗳️ How does voting work? 🏛️")
        assert res.status_code == 200


# ── Data Integrity Tests ──────────────────────────────────────────────────────

class TestDataIntegrity:
    def test_timeline_has_no_empty_steps(self):
        for phase in ELECTION_TIMELINE:
            for step in phase["steps"]:
                assert step.strip() != "", f"Empty step in phase: {phase['phase']}"

    def test_timeline_phases_are_unique(self):
        phases = [p["phase"] for p in ELECTION_TIMELINE]
        assert len(phases) == len(set(phases))

    def test_quick_topics_queries_are_questions(self):
        for topic in QUICK_TOPICS:
            assert len(topic["query"]) > 10

    def test_all_phases_have_icons(self):
        for phase in ELECTION_TIMELINE:
            assert phase["icon"], f"Missing icon for phase: {phase['phase']}"


# ── Index Route ───────────────────────────────────────────────────────────────

class TestIndexRoute:
    def test_index_returns_200(self, client):
        res = client.get("/")
        assert res.status_code == 200

    def test_index_returns_html(self, client):
        res = client.get("/")
        assert b"<!DOCTYPE html>" in res.data or b"<html" in res.data

    def test_index_contains_civicguide(self, client):
        res = client.get("/")
        assert b"CivicGuide" in res.data or b"civicguide" in res.data.lower()
