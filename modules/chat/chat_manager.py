import os
import json


class ChatManager:

    def __init__(self):
        base_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        preferred_dir = os.path.join(base_dir, "Chats")
        legacy_dir = os.path.join(base_dir, "chats")

        if os.path.isdir(preferred_dir):
            self.chat_dir = preferred_dir
        elif os.path.isdir(legacy_dir):
            self.chat_dir = legacy_dir
        else:
            self.chat_dir = preferred_dir

        os.makedirs(self.chat_dir, exist_ok=True)

        self.current_chat_file = os.path.join(self.chat_dir, "main_chat.json")

    def load_chat(self):
        if not os.path.exists(self.current_chat_file):
            return []
        with open(self.current_chat_file, "r", encoding="utf-8") as f:
            return json.load(f)

    def save_chat(self, history):
        with open(self.current_chat_file, "w", encoding="utf-8") as f:
            json.dump(history, f, indent=2, ensure_ascii=False)
