"""Socle commun des tests de craft-lab (même patron qu'oauth-hub).

RÉEL : la classe d'authentification (signature RS256, expiration, `azp`,
groupes, email), les vues, les sérialiseurs, le champ chiffré, PostgreSQL.

SIMULÉ, et seulement cela :
  • le téléchargement du JWKS de Keycloak (clé RSA locale) ;
  • l'appel HTTP à `storage` (`requests.post` d'`api.storage_client`) ;
  • le réseau de l'IA du lab (`requests.post` d'`api.lab_ai` : faux Keycloak
    pour le compte de service, faux oauth-hub pour la clé, faux Modal) — le
    client commun lui-même s'exécute réellement (cf. `FauxReseau`).
Par défaut ces trois sorties lèvent : un test qui partirait sur le réseau sans
l'avoir prévu échoue bruyamment au lieu d'attendre.
"""
from __future__ import annotations

import base64
import json
import time
from unittest import mock

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.db import connection as db
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from api.authentication import KeycloakJWTAuthentication
from api.models import Block, GameMap, Item, Monster, Weapon, World

APP = 'craft-lab'
CLE_RELAIS = 'cle-relais-de-test-0123456789abcdef'
# Clé Fernet du coffre pour les tests (jamais celle du .env de service).
CLE_COFFRE = 'Y2xlLWR1LWNvZmZyZS1kZS10ZXN0LTMyLW9jdGV0cyE='
STORAGE = 'http://storage.test:8000'
MEMBRE = ['famille']
REGLES = {'tiers': [{'depthIndex': 0, 'voidRate': 0.1}], 'monsterSpawns': []}

_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
AUTRE_RSA = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _LocalJwks:
    """Remplace le TÉLÉCHARGEMENT du JWKS ; la vérification reste réelle."""

    class _Key:
        key = _RSA.public_key()

    def get_signing_key_from_jwt(self, token):
        return self._Key()


_ABSENT = object()


def token(uid: str = 'alice', groups=MEMBRE, azp=APP, *, email=_ABSENT,
          exp_in: int = 300, key=_RSA, algorithm: str = 'RS256') -> str:
    """Un jeton tel que Keycloak l'émettrait, signé par la clé locale."""
    claims = {
        'sub': f'sub-{uid}',
        'preferred_username': uid,
        'exp': int(time.time()) + exp_in,
        'iat': int(time.time()) - 5,
    }
    if groups is not None:
        claims['groups'] = groups
    if azp is not None:
        claims['azp'] = azp
    if email is _ABSENT:
        email = f'{uid}@ssolab.local'
    if email is not None:
        claims['email'] = email
    return jwt.encode(claims, key, algorithm=algorithm)


def image(fmt: str = 'PNG', size=(4, 4)) -> bytes:
    """Une vraie image, décodable par Pillow (api/limits.image_type la décode)."""
    import io

    from PIL import Image
    buf = io.BytesIO()
    mode = 'P' if fmt == 'GIF' else 'RGB'
    Image.new(mode, size, 1 if mode == 'P' else (200, 40, 40)).save(buf, format=fmt)
    return buf.getvalue()


def reponse(status: int = 201, payload=None, text: str = ''):
    r = mock.Mock()
    r.status_code = status
    r.text = text
    r.json.return_value = payload if payload is not None else {}
    return r


def colonnes_brutes(table: str) -> str:
    """Le contenu de la table tel qu'un dump SQL le montrerait."""
    with db.cursor() as cursor:
        cursor.execute(f'SELECT * FROM {table}')
        return json.dumps(cursor.fetchall(), default=str)


# ── Fabriques ─────────────────────────────────────────────────────────────────
def make_weapon(name: str = 'Épée', **extra) -> Weapon:
    item = Item.objects.create(name=name, category=Item.Category.WEAPON)
    return Weapon.objects.create(item=item, style='melee', damage=5, **extra)


def make_block(name: str = 'Pierre', **extra) -> Block:
    item = Item.objects.create(name=name, category=Item.Category.BLOCK)
    return Block.objects.create(item=item, hardness=2, **extra)


def make_monster(name: str = 'Gobelin', **extra) -> Monster:
    return Monster.objects.create(name=name, attack_type='melee', **extra)


def make_map(name: str = 'Surface') -> GameMap:
    return GameMap.objects.create(name=name)


def make_world(name: str = 'Partie', owner: str = 'alice', **extra) -> World:
    return World.objects.create(
        name=name, seed=42, generation_rules=REGLES,
        created_by_email=f'{owner}@ssolab.local', **extra,
    )


# ── IA du lab : faux Keycloak, faux oauth-hub, faux Modal ──────────────────────

HUB = 'http://faux-hub:8000'
KC_TOKEN = 'http://faux-keycloak:8080/realms/ssolab/protocol/openid-connect/token'
MODAL_CHAT = 'https://faux--craft-lab-chat.modal.run'
MODAL_IMAGE = 'https://faux--craft-lab-image.modal.run'
URL_CLE = f'{HUB}/api/ai/{APP}/key'
MANAGE_URL = f'/oauth-hub/ai?app={APP}'
KEYS_URL = '/oauth-hub/keys'
CLE_MODAL = 'ws-SECRET-modal-0123'
SECRET_SERVICE = 'secret-du-compte-de-service'
# Tout ce qui ne doit jamais sortir dans une réponse de l'API.
SECRETS = (CLE_MODAL, 'wk-ID-modal', SECRET_SERVICE, 'jeton-du-service', HUB, MODAL_CHAT,
           MODAL_IMAGE, 'modal.run')

REGLAGES_IA = dict(
    LAB_AI_APP=APP,
    LAB_AI_OAUTH_HUB_URL=HUB,
    LAB_AI_SERVICE_CLIENT_ID='craft-lab-admin',
    LAB_AI_SERVICE_CLIENT_SECRET=SECRET_SERVICE,
    LAB_AI_KEYCLOAK_TOKEN_URL=KC_TOKEN,
    # 0 : un 503 de Modal devient aussitôt `warming`, sans attente.
    LAB_AI_WAIT_S=0,
    LAB_AI_TIMEOUT_S=5,
)


class Rep:
    """Réponse `requests` minimale."""

    def __init__(self, status, corps=None, brut=None):
        self.status_code = status
        self._corps = corps
        self._brut = brut

    def json(self):
        if self._brut is not None:
            return json.loads(self._brut)
        if self._corps is None:
            raise ValueError('pas de JSON')
        return self._corps


def cle_ok():
    return Rep(200, {'app': APP, 'auth_scheme': 'modal-proxy', 'key_id': 'wk-ID-modal',
                     'key_secret': CLE_MODAL,
                     'endpoints': {'chat': MODAL_CHAT, 'image': MODAL_IMAGE}})


def hub_409(code='not_ready', state=None):
    return Rep(409, {'code': code, 'detail': 'phrase du hub', 'state': state,
                     'manage_url': '/oauth-hub/ai'})


def modal_json(objet, finish='stop'):
    """Réponse `chat/completions` dont le contenu est `objet` (sérialisé s'il n'est pas une chaîne)."""
    contenu = objet if isinstance(objet, str) else json.dumps(objet)
    return Rep(200, {'choices': [{'index': 0, 'finish_reason': finish,
                                  'message': {'role': 'assistant', 'content': contenu}}],
                     'usage': {'prompt_tokens': 1, 'completion_tokens': 1}})


def modal_image(octets: bytes):
    """Réponse `images/generations` (`b64_json`) portant `octets`."""
    return Rep(200, {'data': [{'b64_json': base64.b64encode(octets).decode()}]})


class FauxReseau:
    """Remplace `api.lab_ai.requests.post`. Une file de réponses par cible ;
    la dernière réponse d'une file est rejouée indéfiniment."""

    def __init__(self, hub=None, modal=None):
        self.files = {'hub': list(hub or [cle_ok()]), 'modal': list(modal or []),
                      'keycloak': [Rep(200, {'access_token': 'jeton-du-service', 'expires_in': 300})]}
        self.appels = []

    def __call__(self, url, **kw):
        cible = ('keycloak' if url == KC_TOKEN else 'hub' if url.startswith(HUB)
                 else 'modal' if url.startswith((MODAL_CHAT, MODAL_IMAGE)) else None)
        self.appels.append((cible, url, kw))
        if cible is None:
            raise AssertionError(f'URL inattendue : {url}')
        file = self.files[cible]
        if not file:
            raise AssertionError(f'aucune réponse prévue pour {cible}')
        item = file.pop(0) if len(file) > 1 else file[0]
        if isinstance(item, BaseException):
            raise item
        return item

    def vers(self, cible):
        return [a for a in self.appels if a[0] == cible]


@override_settings(
    KEYCLOAK_CLIENT_ID=APP,
    KEYCLOAK_REQUIRED_GROUPS='famille,amis,developers',
    RELAY_INTERNAL_KEY=CLE_RELAIS,
    STORAGE_INTERNAL_URL=STORAGE,
    STORAGE_NAMESPACE='craft-lab',
    SECRET_KEY='cle-django-de-test-sans-rapport-avec-le-service',
    VAULT_ENCRYPTION_KEY=CLE_COFFRE,
    **REGLAGES_IA,
)
class CraftTestCase(TestCase):

    def setUp(self) -> None:
        super().setUp()
        self._patch_object(KeycloakJWTAuthentication, '_get_jwks_client',
                           classmethod(lambda cls: _LocalJwks()))

        # Réseau fermé par défaut.
        self.storage_post = self._patch(
            'api.storage_client.requests.post',
            side_effect=AssertionError('appel à storage non simulé'),
        )

        # IA du lab : réseau fermé tant qu'un test n'installe pas `self.reseau_ia(...)`.
        from api import lab_ai
        lab_ai._forget_service_token()
        self.addCleanup(lab_ai._forget_service_token)
        self.reseau = FauxReseau(hub=[AssertionError('appel à oauth-hub non simulé')])
        # `api.lab_ai.requests` EST le module `requests` : ce patch remplace aussi le
        # `requests.post` de storage_client. Un seul aiguilleur pour les deux.
        self._patch('api.lab_ai.requests.post',
                    side_effect=lambda url, **kw: (self.storage_post(url, **kw) if url.startswith(STORAGE)
                                                   else self.reseau(url, **kw)))

    def _patch(self, target: str, **kwargs):
        patcher = mock.patch(target, **kwargs)
        started = patcher.start()
        self.addCleanup(patcher.stop)
        return started

    def _patch_object(self, obj, name, value):
        patcher = mock.patch.object(obj, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    # ── Appels ────────────────────────────────────────────────────────────────
    def call(self, method: str, path: str, tok: str | None = None, data=None,
             fmt: str = 'json', tolere_500: bool = False, **extra):
        client = APIClient(raise_request_exception=not tolere_500)
        if tok is not None:
            extra['HTTP_AUTHORIZATION'] = f'Bearer {tok}'
        if method == 'get':
            return client.get(path, data or {}, **extra)
        return getattr(client, method)(path, data or {}, format=fmt, **extra)

    def get(self, path: str, tok: str | None = None, data=None):
        return self.call('get', path, tok, data)

    def reseau_ia(self, **files) -> FauxReseau:
        """Installe un faux réseau d'IA (`hub=[…]`, `modal=[…]`) et le rend."""
        self.reseau = FauxReseau(**files)
        return self.reseau

    def storage_ok(self) -> None:
        self.storage_post.side_effect = None
        self.storage_post.return_value = reponse(201, {'id': 1})

    def assertRefuse(self, resp, fragment: str | None = None) -> None:
        self.assertIn(resp.status_code, (401, 403), getattr(resp, 'data', resp))
        if fragment is not None:
            self.assertIn(fragment, str(resp.json().get('detail', '')))
