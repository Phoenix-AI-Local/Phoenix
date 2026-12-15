import time
import hashlib
import json


class ResponseCache:
    def __init__(self, ttl=300):
        """
        ttl = Sekunden bis Eintrag abläuft
        """
        self.ttl = ttl
        self.storage = {}

    def _make_key(self, data):
        """
        Erstellt stabilen Hash-Key aus Prompt + Model etc.
        """
        raw = json.dumps(data, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, data):
        key = self._make_key(data)

        if key in self.storage:
            entry = self.storage[key]

            # Ablauf prüfen
            if time.time() - entry["time"] < self.ttl:
                return entry["response"]

            # Abgelaufen -> löschen
            del self.storage[key]

        return None

    def set(self, data, response):
        key = self._make_key(data)

        self.storage[key] = {
            "response": response,
            "time": time.time()
        }

    def clear(self):
        self.storage.clear()

    def size(self):
        return len(self.storage)
