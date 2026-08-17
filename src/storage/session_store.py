"""Persistance de session : transcript + reponses, en JSONL local (pas de base de donnees)."""
import json
import time
from datetime import datetime
from pathlib import Path

_TRANSCRIPT_LABELS = {
    "transcript": "Interlocuteur",
    "question": "Question",
    "answer": "Reponse suggeree",
    "screen_answer": "Analyse d'ecran (QCM)",
}


class SessionStore:
    def __init__(self, sessions_dir: Path):
        self.sessions_dir = Path(sessions_dir).expanduser()
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.sessions_dir / f"{datetime.now():%Y-%m-%d-%H%M}.jsonl"
        self._file = self.path.open("a", encoding="utf-8")
        self._transcript_buffer: list[str] = []

    def log(self, event_type: str, **data):
        record = {"type": event_type, "timestamp": time.time(), **data}
        self._file.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._file.flush()

        if event_type in _TRANSCRIPT_LABELS and "text" in data:
            label = _TRANSCRIPT_LABELS[event_type]
            self._transcript_buffer.append(f"{label}: {data['text']}")

    def transcript_text(self) -> str:
        """Texte accumule (transcript + questions + reponses) pour le resume de fin de session."""
        return "\n".join(self._transcript_buffer)

    def close(self):
        self._file.close()
