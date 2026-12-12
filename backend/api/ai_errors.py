"""Réponse uniforme d'une vue quand l'IA du lab échoue — chantier « modal-ia » (I3 v7).

Mince enveloppe de `LabAIError.as_dict()` (api/lab_ai.py, copie commune) : le corps
— `{"code": "ai_<code>", "detail", "manage_url"?, "manage_label"?, "state"?}` — et le
statut HTTP viennent tous deux de l'erreur, jamais recalculés ici. Le frontend
affiche `detail` et, si `manage_url` est présent, un lien dont le texte est
`manage_label` (`shared/lab-ai/ai-error.component.ts`).
"""
from rest_framework.response import Response

from .lab_ai import LabAIError


def ai_error_response(exc: LabAIError) -> Response:
    return Response(exc.as_dict(), status=exc.status)
