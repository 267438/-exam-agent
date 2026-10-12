"""仅配合 serve_exam_preview.py + Next :3012，验证真实Cookie/BFF闭环。"""
import http.cookiejar
import json
from pathlib import Path
import urllib.error
import urllib.request

BASE = "http://localhost:3012"
PACKAGE = json.loads((Path(__file__).resolve().parents[2] / "docs/public-courses/henan-data-foundations/content.json").read_text(encoding="utf-8"))


def client():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def request(opener, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": "application/json"})
    try:
        response = opener.open(req, timeout=20)
    except urllib.error.HTTPError as response:
        return response.code, json.loads(response.read()), response.headers
    return response.status, json.loads(response.read()), response.headers


def main():
    a, b = client(), client()
    assert request(a, "/api/proxy/exam/catalog")[0] == 401
    status, _body, headers = request(a, "/api/auth/login", {"username": "exam-preview", "password": "ExamPreview123"})
    assert status == 200
    assert "HttpOnly" in headers.get("Set-Cookie", "")
    status, catalog, _headers = request(a, "/api/proxy/exam/catalog")
    assert status == 200 and catalog["available_questions"] == 60
    _, today, _ = request(a, "/api/proxy/exam/today")
    if not today["plan"]:
        target = {"exam": "河南省考", "daily_minutes": 60, "experience": "刚开始"}
        status, preview, _ = request(a, "/api/proxy/exam/plans/preview", target)
        assert status == 200 and '"answer"' not in json.dumps(preview)
        status, _plan, _ = request(a, "/api/proxy/exam/plans/confirm", {"target": target, "basis": preview["basis"], "idempotency_key": "bff-confirm-001"})
        assert status == 200
        _, today, _ = request(a, "/api/proxy/exam/today")
    task = next(t for t in today["tasks"] if t["kind"] == "practice")
    status, data, _ = request(a, f"/api/proxy/exam/tasks/{task['id']}/start", {})
    assert status == 200
    q = data["questions"][0]
    if not q.get("feedback"):
        assert '"answer"' not in json.dumps(data)
        answer = next(item["answer"] for item in PACKAGE["questions"] if item["id"] == q["id"])
        body = {"question_id": q["id"], "answer": answer, "submission_id": "bff-submit-001"}
        status, saved, _ = request(a, f"/api/proxy/exam/tasks/{task['id']}/attempts", body)
        assert status == 200 and saved["feedback"]["persisted"] and saved["feedback"]["correct"]
        status, retry, _ = request(a, f"/api/proxy/exam/tasks/{task['id']}/attempts", body)
        assert status == 200 and retry["feedback"]["submission_id"] == saved["feedback"]["submission_id"]
    assert request(b, "/api/auth/login", {"username": "exam-other", "password": "ExamPreview123"})[0] == 200
    assert request(b, f"/api/proxy/exam/tasks/{task['id']}")[0] == 404
    assert request(a, "/api/auth/logout", {})[0] == 200
    assert request(a, "/api/proxy/exam/today")[0] == 401
    print("exam BFF: Cookie authentication, proxy, confirmation, hidden answers, submission retry, A/B 404 and logout passed")


if __name__ == "__main__":
    main()
