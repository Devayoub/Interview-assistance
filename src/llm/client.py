"""Client OpenAI (Chat Completions) en streaming, avec historique court pour la coherence conversationnelle.

Les retries reseau transitoires (timeouts, 5xx, 429) sont geres nativement par
le SDK `openai` (max_retries=2 par defaut) : pas besoin de les reimplementer
ici. Les erreurs non transitoires remontent a l'appelant (voir main.py), qui
les journalise sans faire crasher la session en cours.
"""
import base64

import openai

SCREEN_QCM_INSTRUCTION = (
    "Voici une capture d'ecran prise pendant un entretien. S'il y a une question a "
    "choix multiples (QCM) ou un exercice visible, transcris brievement la question "
    "et les options, puis indique clairement la ou les bonnes reponses (ex: "
    "'Reponse : B') avec une justification concise. Si aucune question n'est "
    "visible a l'ecran, dis-le simplement en une phrase."
)


QUESTION_CLASSIFICATION_PROMPT = (
    "Le texte suivant est un extrait de transcript audio d'un entretien d'embauche. "
    "Determine si l'interlocuteur pose une question ou formule une demande adressee au "
    "candidat, meme sans point d'interrogation ni tournure interrogative explicite "
    "(ex : \"j'aimerais que tu me parles de ton experience avec X\"). "
    "Reponds strictement par un seul mot : 'oui' ou 'non'.\n\n"
    "Texte : {text}"
)


class LLMClient:
    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o",
        max_context_messages: int = 10,
        question_detection_model: str = "gpt-4o-mini",
    ):
        self._client = openai.AsyncOpenAI(api_key=api_key)
        self.model = model
        self.max_context_messages = max_context_messages
        self.question_detection_model = question_detection_model
        self._history: list[dict] = []

    async def classify_is_question(self, text: str) -> bool:
        """Filet de secours pour les segments que l'heuristique regex (voir
        src/question_detection/detector.py) ne detecte pas : demandes indirectes
        sans marqueur interrogatif ("j'aimerais que tu...", "je voudrais savoir...").
        Modele dedie, moins cher que celui des reponses (appele sur chaque segment
        qui echappe a la regex), reponse courte pour limiter cout et latence.
        Ne touche pas self._history : classification hors fil de conversation.
        """
        response = await self._client.chat.completions.create(
            model=self.question_detection_model,
            max_tokens=3,
            temperature=0,
            messages=[{"role": "user", "content": QUESTION_CLASSIFICATION_PROMPT.format(text=text)}],
        )
        answer = (response.choices[0].message.content or "").strip().lower()
        return answer.startswith("oui")

    async def stream_answer(self, system_prompt: str, question: str):
        """Async generator de deltas de texte pour la reponse suggeree."""
        self._history.append({"role": "user", "content": question})
        messages = [
            {"role": "system", "content": system_prompt},
            *self._history[-self.max_context_messages:],
        ]
        full = ""
        stream = await self._client.chat.completions.create(
            model=self.model,
            max_tokens=1024,
            messages=messages,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                full += delta
                yield delta
        self._history.append({"role": "assistant", "content": full})

    async def stream_screen_answer(self, system_prompt: str, image_bytes: bytes):
        """Async generator de deltas de texte pour l'analyse d'une capture d'ecran (QCM visible).

        Reste separe de l'historique de conversation vocale (self._history) :
        modalite differente, pas besoin de melanger les deux fils.
        """
        b64_image = base64.b64encode(image_bytes).decode("ascii")
        messages = [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": SCREEN_QCM_INSTRUCTION},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64_image}"}},
                ],
            },
        ]
        stream = await self._client.chat.completions.create(
            model=self.model,
            max_tokens=800,
            messages=messages,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    async def summarize(self, transcript_text: str) -> str:
        """Resume de fin de session (section 6.3 de la spec)."""
        if not transcript_text.strip():
            return "(session vide, rien a resumer)"
        prompt = (
            "Voici le transcript brut d'un entretien d'embauche (questions posees et reponses "
            "suggerees). Redige un resume concis en 5 a 8 puces des points cles abordes, en francais.\n\n"
            f"{transcript_text[-12000:]}"
        )
        response = await self._client.chat.completions.create(
            model=self.model,
            max_tokens=500,
            messages=[{"role": "user", "content": prompt}],
        )
        return response.choices[0].message.content or ""
