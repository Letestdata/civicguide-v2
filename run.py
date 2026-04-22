"""Local development runner."""
from app import app

if __name__ == "__main__":
    print("=" * 50)
    print("  CivicGuide — Election Assistant")
    print("  http://localhost:8080")
    print("=" * 50)
    app.run(host="0.0.0.0", port=8080, debug=False, use_reloader=False)
