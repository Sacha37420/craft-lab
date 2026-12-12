"""Réponse JSON de l'IA du lab, au nom de l'utilisateur connecté — chantier « modal-ia » (I3, I4).

Une seule fonction publique : `complete_json()`. Elle passe par le client commun
`lab_ai.chat` (service `chat` de `lab-ai.json`, Modal par oauth-hub) : plus aucune
clé de fournisseur n'est saisie, stockée ni déchiffrée dans craft-lab, et il n'y a
plus de choix de fournisseur.

Qui paie (D1) : `user_token`, le jeton Keycloak brut de la requête (`request.auth`).
craft-lab n'appelle jamais l'IA sans utilisateur connecté.

Le modèle reçoit le schéma dans le prompt **et** en `response_format` (`json_schema`,
format OpenAI standard). La réponse est relue ici : du JSON qui n'est pas un objet,
un champ obligatoire absent ou de mauvais type, ou une réponse tronquée lèvent
`LabAIError('bad_response')` (502) — jamais une 500.

Toute erreur est une `lab_ai.LabAIError` ; la vue la rend par
`ai_errors.ai_error_response`.
"""
import json

from . import lab_ai

MAX_TOKENS = 4096

_JSON_TYPES = {
    'object': lambda v: isinstance(v, dict),
    'array': lambda v: isinstance(v, list),
    'string': lambda v: isinstance(v, str),
    'boolean': lambda v: isinstance(v, bool),
    'integer': lambda v: isinstance(v, int) and not isinstance(v, bool),
    'number': lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
}


def _conforme(data, schema) -> bool:
    """Contrôle de forme au premier niveau : objet, champs obligatoires présents,
    type et `enum` des champs décrits."""
    if not isinstance(data, dict):
        return False
    properties = schema.get('properties') or {}
    for name in schema.get('required') or []:
        if name not in data:
            return False
    for name, value in data.items():
        spec = properties.get(name)
        if spec is None:
            continue   # champ en trop : ignoré, le formulaire ne lit que ce qu'il connaît
        check = _JSON_TYPES.get(spec.get('type'))
        if check is not None and not check(value):
            return False
        if 'enum' in spec and value not in spec['enum']:
            return False
    return True


def complete_json(system, message, schema, history=None, *, user_token):
    """Appelle le modèle `chat` de l'app et renvoie l'objet JSON rendu, déjà contrôlé.

    `history` : tours précédents ([{role, content}]), bornés et validés par l'appelant.
    """
    messages = [
        {'role': 'system',
         'content': f'{system}\n\nRéponds uniquement par un objet JSON respectant ce schéma :\n'
                    f'{json.dumps(schema, ensure_ascii=False)}'},
        *(history or []),
        {'role': 'user', 'content': message},
    ]
    reponse = lab_ai.chat(
        messages,
        response_format={
            'type': 'json_schema',
            'json_schema': {'name': 'reponse', 'schema': schema},
        },
        max_tokens=MAX_TOKENS,
        temperature=0,
        user_token=user_token,
    )
    # Tronquée : le JSON est incomplet, inutile d'essayer de le lire.
    if reponse['finish_reason'] == 'length':
        raise lab_ai.LabAIError('bad_response')
    try:
        data = json.loads(reponse['content'] or '')
    except (TypeError, ValueError):
        raise lab_ai.LabAIError('bad_response') from None
    if not _conforme(data, schema):
        raise lab_ai.LabAIError('bad_response')
    return data
