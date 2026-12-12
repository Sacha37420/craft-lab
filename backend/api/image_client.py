"""Génération d'icône par l'IA du lab — chantier « modal-ia » (I3, I4).

Passe par le client commun `lab_ai.image` (service `image` de `lab-ai.json`, Modal
par oauth-hub), au nom de l'utilisateur connecté (`user_token` = `request.auth`).
Plus de choix de fournisseur (Gemini, Mistral, OpenAI), plus de clé saisie.

Taille : l'endpoint `image` n'accepte que `256x256`, `512x512` et `1024x1024`.
craft-lab demande **512x512** (`ICON_SIZE`) : une icône carrée de jeu 2D, assez fine
pour l'aperçu et pour être réduite à l'affichage, et un PNG bien en dessous de
`IMAGE_MAX_BYTES` (la route `icon` qui l'enregistre ensuite le refuserait au-delà).
1024x1024 coûterait plus de calcul L4 pour rien à l'écran. Toute autre taille
demandée est ramenée à la taille permise la plus proche (`nearest_size`, distance
sur le plus grand côté ; à égalité, la plus petite).

Les octets rendus sont décodés par Pillow (`limits.image_type`, comme pour un
envoi manuel) : ce qui n'est pas une image lisible, ou une image trop lourde pour
la route `icon`, devient `LabAIError('bad_response')` (502), jamais une 500. Le
traitement aval est inchangé : rien n'est enregistré ici, c'est « Utiliser cette
image » qui envoie l'image à `storage` par l'action `icon`.
"""
import re

from rest_framework.exceptions import APIException

from . import lab_ai, limits

SIZES = ('256x256', '512x512', '1024x1024')
ICON_SIZE = '512x512'

_SIZE_RE = re.compile(r'^\s*(\d{1,5})\s*[xX×]\s*(\d{1,5})\s*$')


def nearest_size(size) -> str:
    """Taille permise la plus proche de `size` (« LxH » ou un entier) ; `ICON_SIZE`
    si `size` est vide ou illisible."""
    if isinstance(size, int) and not isinstance(size, bool):
        cote = size
    else:
        m = _SIZE_RE.match(size) if isinstance(size, str) else None
        if not m:
            return ICON_SIZE
        cote = max(int(m.group(1)), int(m.group(2)))
    return min(SIZES, key=lambda s: (abs(int(s.split('x')[0]) - cote), int(s.split('x')[0])))


def generate_image(prompt: str, *, size=ICON_SIZE, user_token) -> tuple[bytes, str]:
    """Renvoie `(octets, type MIME)` de l'image générée. Lève `lab_ai.LabAIError`."""
    data = lab_ai.image(prompt, size=nearest_size(size), user_token=user_token)
    try:
        limits.check_image_size(len(data))
        mime_type = limits.image_type(data)
    except APIException:   # 400 (illisible) ou 413 (trop lourde)
        raise lab_ai.LabAIError('bad_response') from None
    return data, mime_type
