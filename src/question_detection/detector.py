"""Heuristique simple de detection de question dans un segment transcrit.

Premier filtre, rapide et gratuit : on se fie a la ponctuation, a des
mots/phrases interrogatifs FR/EN frequents en entretien, et a l'inversion
verbe-pronom typique du francais formel ("Pouvez-vous...", "Avez-vous...").
Le "?" est souvent absent du transcript STT (perdu en fin de phrase, ou
l'interlocuteur ne marque pas d'intonation nette) : on ne peut donc pas s'y
fier seul. On prefere le faux positif (une reponse generee sur un segment
qui n'etait pas vraiment une question reste inoffensive) au faux negatif
(une vraie question ignoree, en plein entretien).

Ne couvre pas les demandes indirectes sans marqueur interrogatif
("j'aimerais que tu me parles de..."). Ces cas sont rattrapes en aval par
un appel LLM de secours (LLMClient.classify_is_question, voir main.py) sur
les seuls segments que cette regex laisse passer : on evite ainsi un appel
LLM (latence + cout) sur chaque segment transcrit.
"""
import re

INTERROGATIVE_WORDS_FR = [
    "pourquoi", "comment", "quoi", "quel", "quelle", "quels", "quelles",
    "qui", "où", "quand", "combien",
]

INTERROGATIVE_PHRASES_FR = [
    "est-ce que", "est ce que", "c'est quoi", "c'est quel", "c'est quelle",
    "qu'est-ce que", "qu'est ce que",
]

INTERROGATIVE_WORDS_EN = ["why", "how", "what", "which", "who", "where", "when"]

INTERROGATIVE_PHRASES_EN = [
    "can you", "could you", "would you", "do you", "did you", "have you",
    "tell me", "describe", "walk me through",
]

_ALL_WORDS = INTERROGATIVE_WORDS_FR + INTERROGATIVE_WORDS_EN
_ALL_PHRASES = INTERROGATIVE_PHRASES_FR + INTERROGATIVE_PHRASES_EN
_WORD_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in _ALL_WORDS) + r")\b", re.IGNORECASE)

# Inversion verbe-pronom typique des questions formelles en francais :
# "Pouvez-vous...", "Avez-vous...", "Etes-vous...", "Pensez-vous...", "Voulez-vous..."
_INVERSION_RE = re.compile(r"\b[a-zàâäéèêëïîôöùûüç]+-(vous|tu)\b", re.IGNORECASE)

# Imperatif + "-moi" : demande adressee au candidat, qu'il y ait inversion ou
# non ("Dites-moi...", "Donnez-moi...", "Montrez-moi...", "Citez-moi...").
# Plus robuste qu'une liste enumeree de verbes, qui rate toujours un cas
# (c'est un "donnez-moi" manquant de la liste qui a motive ce regex).
_IMPERATIVE_MOI_RE = re.compile(r"\b[a-zàâäéèêëïîôöùûüç]+-moi\b", re.IGNORECASE)


def is_probable_question(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if stripped.endswith("?"):
        return True

    lowered = stripped.lower()
    if any(phrase in lowered for phrase in _ALL_PHRASES):
        return True
    if _WORD_RE.search(lowered):
        return True
    if _INVERSION_RE.search(lowered):
        return True
    if _IMPERATIVE_MOI_RE.search(lowered):
        return True
    return False
