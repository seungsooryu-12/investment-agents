"""
텔레그램 전송 테스트 스크립트
실행: python test_telegram.py
"""

import os
import json
import urllib.request

# .env 로드
def load_env(path=".env"):
    if not os.path.exists(path):
        print(f"❌ .env 파일이 없습니다: {path}")
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())

load_env()

TOKEN   = os.environ.get("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

if not TOKEN or not CHAT_ID:
    print("❌ TELEGRAM_BOT_TOKEN 또는 TELEGRAM_CHAT_ID가 .env에 없습니다.")
    exit(1)

print(f"봇 토큰: {TOKEN[:20]}...")
print(f"채팅 ID: {CHAT_ID}")

# ── 테스트 메시지 ────────────────────────────────────────────
TEST_MESSAGE = """📊 *Investment Agents 연결 테스트*

✅ 텔레그램 봇 연결 성공

🤖 에이전트 목록:
• 원자재(Commodities) 에이전트 준비 완료
• WTI, 금, 구리, 옥수수 등 18개 원자재 커버

⏰ 스케줄:
• 평일 07:00 → 일간 리포트
• 일요일 00:00 → 주간 요약

_이 메시지는 테스트용입니다._"""

def send_message(text: str, parse_mode: str = "Markdown") -> dict:
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    payload = json.dumps({
        "chat_id": CHAT_ID,
        "text": text,
        "parse_mode": parse_mode,
    }).encode()
    req = urllib.request.Request(
        url, data=payload,
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read())

# ── 전송 ────────────────────────────────────────────────────
print("\n메시지 전송 중...")
try:
    result = send_message(TEST_MESSAGE)
    if result.get("ok"):
        msg_id = result["result"]["message_id"]
        print(f"✅ 전송 성공! (메시지 ID: {msg_id})")
        print("   텔레그램을 확인해보세요.")
    else:
        print(f"❌ 전송 실패: {result}")
except Exception as e:
    print(f"❌ 오류: {e}")
