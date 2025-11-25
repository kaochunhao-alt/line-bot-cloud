# cloud_bot.py
import os
import requests
from flask import Flask, request
from datetime import datetime

app = Flask(__name__)

LINE_ACCESS_TOKEN = os.environ.get("LINE_ACCESS_TOKEN")
LINE_REPLY_URL = "https://api.line.me/v2/bot/message/reply"

LOCAL_WORKER_URL = os.environ.get("LOCAL_WORKER_URL")
LOCAL_WORKER_SECRET = os.environ.get("LOCAL_WORKER_SECRET", "CHANGE_ME")

# user_id -> folder_name
user_folders = {}


@app.route("/webhook", methods=["POST"])
def webhook():
    data = request.json
    if not data or "events" not in data:
        return "OK"

    for event in data["events"]:
        if event.get("type") != "message":
            continue

        message = event["message"]
        message_type = message["type"]
        message_id = message["id"]
        user_id = event["source"]["userId"]
        reply_token = event["replyToken"]
        user_message = message.get("text", "") or ""

        # === 1. 處理文字訊息：只有「folder 指令」才會設定資料夾 ===
        if message_type == "text":
            text = user_message.strip()

            # 支援兩種寫法：folder: xxx / folder xxx（不分大小寫）
            lowered = text.lower()
            if lowered.startswith("folder:") or lowered.startswith("folder "):
                # 把 "folder" 後面取出當資料夾名稱
                # 例如：folder: 哈爾濱出差　/　folder 哈爾濱出差
                parts = text.split(None, 1)  # 以空白分成兩段
                folder_name = ""

                if lowered.startswith("folder:"):
                    # 直接拿冒號後面
                    folder_name = text.split(":", 1)[1].strip()
                elif len(parts) > 1:
                    folder_name = parts[1].strip()

                if not folder_name:
                    reply_message(reply_token, "資料夾名稱不能是空的，請輸入：\nfolder 出差照片\n或：folder: 出差照片")
                else:
                    user_folders[user_id] = folder_name
                    reply_message(reply_token, f"已設定資料夾名稱為：{folder_name}")
                continue

            # 其他一般聊天文字：不改資料夾，只簡單回覆（或你之後要接 GPT 也可以）
            reply_message(
                reply_token,
                "若要設定資料夾，請輸入：\nfolder 我的資料夾\n或：folder: 我的資料夾"
            )
            continue

        # === 2. 非文字訊息，先確認有沒有設定資料夾 ===
        if user_id not in user_folders:
            reply_message(
                reply_token,
                "請先設定資料夾名稱，例如：\nfolder 哈爾濱出差"
            )
            continue

        folder_name = user_folders[user_id]
        folder_with_date = f"{datetime.today().strftime('%Y-%m-%d')}/{folder_name}"

        # === 3. 把下載工作丟給本機 worker ===
        if message_type == "image":
            result = call_local_save_media(
                message_id=message_id,
                folder_with_date=folder_with_date,
                media_type="images"
            )
            if not result["success"] and result.get("already_exists"):
                reply_message(reply_token, "該照片已經存在，未儲存。")
            elif result["success"]:
                reply_message(reply_token, "照片已下載")
            else:
                reply_message(reply_token, "照片下載失敗，請稍後再試。")

        elif message_type == "video":
            result = call_local_save_media(
                message_id=message_id,
                folder_with_date=folder_with_date,
                media_type="videos"
            )
            if not result["success"] and result.get("already_exists"):
                reply_message(reply_token, "該影片已經存在，未儲存。")
            elif result["success"]:
                reply_message(reply_token, "影片已下載")
            else:
                reply_message(reply_token, "影片下載失敗，請稍後再試。")

        elif message_type == "file":
            file_name = message["fileName"]
            result = call_local_save_media(
                message_id=message_id,
                folder_with_date=folder_with_date,
                media_type="files",
                original_file_name=file_name,
            )
            if not result["success"] and result.get("already_exists"):
                reply_message(reply_token, "該文件已經存在，未儲存。")
            elif result["success"]:
                reply_message(reply_token, "文件已下載")
            else:
                reply_message(reply_token, "文件下載失敗，請稍後再試。")

    return "OK"


def call_local_save_media(message_id, folder_with_date, media_type, original_file_name=None):
    if not LOCAL_WORKER_URL:
        print("LOCAL_WORKER_URL 未設定")
        return {"success": False, "already_exists": False}

    payload = {
        "secret": LOCAL_WORKER_SECRET,
        "message_id": message_id,
        "folder_with_date": folder_with_date,
        "media_type": media_type,
    }
    if original_file_name:
        payload["original_file_name"] = original_file_name

    try:
        resp = requests.post(LOCAL_WORKER_URL, json=payload, timeout=30)
        if resp.status_code == 200:
            data = resp.json()
            return {
                "success": bool(data.get("success")),
                "already_exists": bool(data.get("already_exists")),
            }
        else:
            print(f"呼叫本機失敗：{resp.status_code} {resp.text}")
            return {"success": False, "already_exists": False}
    except Exception as e:
        print(f"呼叫本機發生錯誤：{e}")
        return {"success": False, "already_exists": False}


def reply_message(reply_token, message):
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {LINE_ACCESS_TOKEN}"
    }
    payload = {
        "replyToken": reply_token,
        "messages": [{"type": "text", "text": message}]
    }
    response = requests.post(LINE_REPLY_URL, json=payload, headers=headers)
    if response.status_code != 200:
        print(f"回應訊息失敗: {response.status_code} {response.text}")


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=True)
