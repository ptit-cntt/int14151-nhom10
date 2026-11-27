"""Chụp ảnh màn hình giao diện DocQA, Grafana, MLflow cho báo cáo và slide.

Dùng Playwright điều khiển Microsoft Edge có sẵn trên Windows (không tải trình duyệt).
Mật khẩu Grafana đọc từ source/.env, không in ra.

Usage:
    python scripts/docs/take_screenshots.py [--base-url http://localhost:8020]
"""

from __future__ import annotations

import argparse
import base64
import sys
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from report_data import SCREENSHOTS_DIR, SOURCE_DIR  # noqa: E402

ANSWER_TIMEOUT_MS = 120_000
DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}
QUESTION_IN_SCOPE = "Sinh viên bị cảnh báo kết quả học tập trong những trường hợp nào?"
QUESTION_OUT_SCOPE = "Thời tiết Hà Nội tuần tới thế nào?"
QUESTION_MOBILE = "Thời gian tối đa để hoàn thành khóa học đại học chính quy là bao lâu?"


def read_env(name: str) -> str:
    for line in (SOURCE_DIR / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip()
    raise KeyError(f"Thiếu {name} trong .env")


def basic_auth(user: str, password: str) -> str:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return f"Basic {token}"


def ask(page: Page, question: str) -> None:
    """Gửi câu hỏi và chờ câu trả lời streaming hoàn tất (footer xuất hiện)."""
    before = page.locator("article.msg .msg-foot:not(:empty)").count()
    page.fill("#question", question)
    page.click("#send-btn")
    page.wait_for_function(
        "n => document.querySelectorAll('article.msg .msg-foot:not(:empty)').length > n",
        arg=before,
        timeout=ANSWER_TIMEOUT_MS,
    )
    page.wait_for_timeout(400)


def open_app(browser, base_url: str, viewport: dict) -> Page:
    page = browser.new_page(viewport=viewport, device_scale_factor=2)
    page.goto(base_url, wait_until="networkidle")
    page.wait_for_selector("#doc-list li:not(.muted)", timeout=30_000)
    return page


def shoot_app(browser, base_url: str) -> None:
    page = open_app(browser, base_url, DESKTOP)
    ask(page, QUESTION_IN_SCOPE)
    page.screenshot(path=SCREENSHOTS_DIR / "chat_answer.png")
    bot = page.locator("article.msg").last
    bot.locator("details").first.evaluate("el => el.open = true")
    bot.locator("details").nth(1).evaluate("el => el.open = true")
    bot.screenshot(path=SCREENSHOTS_DIR / "chat_sources.png")
    page.locator("#sidebar").screenshot(path=SCREENSHOTS_DIR / "documents_admin.png")
    page.close()

    page = open_app(browser, base_url, DESKTOP)
    ask(page, QUESTION_OUT_SCOPE)
    page.locator("#messages").screenshot(path=SCREENSHOTS_DIR / "chat_refusal.png")
    page.close()

    page = open_app(browser, base_url, MOBILE)
    ask(page, QUESTION_MOBILE)
    page.screenshot(path=SCREENSHOTS_DIR / "mobile.png")
    page.close()


def shoot_grafana(browser, grafana_url: str) -> None:
    # Basic auth ở tầng context: không phụ thuộc giao diện form đăng nhập
    context = browser.new_context(
        viewport={"width": 1600, "height": 1180},
        device_scale_factor=1.5,
        # Giao diện Grafana không trả 401 challenge nên phải gửi sẵn header Basic auth
        extra_http_headers={
            "Authorization": basic_auth("admin", read_env("GRAFANA_ADMIN_PASSWORD"))
        },
    )
    page = context.new_page()
    page.goto(
        f"{grafana_url}/d/docqa-overview?orgId=1&from=now-30m&to=now&kiosk",
        wait_until="networkidle",
    )
    page.wait_for_timeout(5_000)  # chờ các panel truy vấn Prometheus xong
    page.screenshot(path=SCREENSHOTS_DIR / "grafana.png")
    context.close()


def shoot_mlflow(browser, mlflow_url: str) -> None:
    page = browser.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=1.5)
    page.goto(mlflow_url, wait_until="networkidle")
    page.get_by_text("docqa-llm-comparison").first.click()
    page.wait_for_timeout(2_000)
    # Chế độ biểu đồ: thấy ngay chỉ số của từng LLM thay vì bảng run trống cột metric
    page.goto(f"{page.url.split('?')[0]}?compareRunsMode=CHART", wait_until="networkidle")
    page.wait_for_timeout(3_000)
    # Đóng popup gợi ý loại experiment (nếu có) để không che bảng run
    confirm = page.get_by_role("button", name="Confirm")
    if confirm.count():
        confirm.first.click()
    page.wait_for_timeout(1_000)
    page.screenshot(path=SCREENSHOTS_DIR / "mlflow.png")
    page.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8020")
    parser.add_argument("--grafana-url", default="http://localhost:3020")
    parser.add_argument("--mlflow-url", default="http://localhost:5020")
    parser.add_argument("--only", choices=["app", "grafana", "mlflow"])
    args = parser.parse_args()
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        try:
            if args.only in (None, "app"):
                shoot_app(browser, args.base_url)
            if args.only in (None, "grafana"):
                shoot_grafana(browser, args.grafana_url)
            if args.only in (None, "mlflow"):
                shoot_mlflow(browser, args.mlflow_url)
        finally:
            browser.close()
    print(f"Ảnh lưu tại {SCREENSHOTS_DIR}")


if __name__ == "__main__":
    main()
