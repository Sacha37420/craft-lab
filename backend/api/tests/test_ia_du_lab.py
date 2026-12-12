"""IA du lab (Modal, par oauth-hub) — chantier « modal-ia », I3/I4.

Pour chaque vue qui appelle l'IA — suggestion du catalogue (`chat`) et génération
d'icône (`image`) :
- oauth-hub répond `not_ready` ⇒ 409 `ai_not_ready` avec `manage_url` ;
- Modal répond 503 ⇒ 503 `ai_warming` ;
- aucune réponse imprévue (corps illisible, exception réseau, JSON de travers,
  octets qui ne sont pas une image) ne donne une 500, et aucune ne laisse passer
  une URL ou un secret ;
- qui paie : le jeton de la personne (craft-lab n'a aucune tâche de fond).
Le double est au niveau de `requests.post` de `api.lab_ai` : le client commun
s'exécute réellement. Enfin, la purge des clés (migrations 0023 et 0024).
"""
from __future__ import annotations

import base64

import requests
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import SimpleTestCase, TransactionTestCase, override_settings

from api import image_client, lab_ai
from api.models import Item, SpriteAsset

from .base import (
    KEYS_URL, MANAGE_URL, MODAL_CHAT, MODAL_IMAGE, SECRETS, URL_CLE, CraftTestCase, Rep, cle_ok,
    hub_409, image, make_weapon, modal_image, modal_json, token,
)

PNG = image('PNG', size=(8, 8))
PROPOSITION = {'name': 'Arc long', 'description': 'd', 'rationale': 'r',
               'style': 'ranged', 'damage': 6}


class VuesIATests(CraftTestCase):

    def setUp(self) -> None:
        super().setUp()
        self.alice = token('alice')
        self.vues = {
            'suggest': lambda: self.call('post', '/api/catalogue-assistant/suggest/', self.alice,
                                         {'category': 'weapon', 'partial': {'name': 'Arc'}},
                                         tolere_500=True),
            'image': lambda: self.call('post', '/api/image-assistant/generate/', self.alice,
                                       {'prompt': 'un bloc de pierre'}, tolere_500=True),
        }
        # Ce que Modal rend quand le modèle répond normalement, vue par vue.
        self.bonne_reponse = {'suggest': modal_json(PROPOSITION), 'image': modal_image(PNG)}

    def assertSansSecret(self, r):
        texte = r.content.decode()
        for secret in SECRETS:
            self.assertNotIn(secret, texte)

    # ── Erreurs rendues par oauth-hub ─────────────────────────────────────────
    def test_ia_pas_activee_409_avec_lien(self):
        for nom, vue in self.vues.items():
            with self.subTest(nom):
                reseau = self.reseau_ia(hub=[hub_409('not_ready')])
                r = vue()
                self.assertEqual(r.status_code, 409, r.content)
                self.assertEqual(r.json(), {'code': 'ai_not_ready',
                                            'detail': lab_ai._ERRORS['not_ready'][1],
                                            'manage_url': MANAGE_URL,
                                            'manage_label': "Activer l'IA de cette application"})
                self.assertEqual(reseau.vers('modal'), [])

    def test_ia_en_construction_409_suivre_la_construction(self):
        """v7 : pendant la construction, l'app ne dit plus « pas activée »."""
        for nom, vue in self.vues.items():
            with self.subTest(nom):
                reseau = self.reseau_ia(hub=[hub_409('not_ready', state='building')])
                r = vue()
                self.assertEqual(r.status_code, 409, r.content)
                corps = r.json()
                self.assertEqual(corps['code'], 'ai_not_ready')
                self.assertEqual(corps['state'], 'building')
                self.assertEqual(corps['manage_url'], MANAGE_URL)
                self.assertEqual(corps['manage_label'], 'Suivre la construction')
                self.assertIn('en cours de construction', corps['detail'])
                self.assertEqual(corps, lab_ai.LabAIError('not_ready', 'building').as_dict())
                self.assertEqual(reseau.vers('modal'), [])

    def test_budget_atteint_409_avec_lien(self):
        for nom, vue in self.vues.items():
            with self.subTest(nom):
                self.reseau_ia(hub=[hub_409('budget_reached')])
                r = vue()
                self.assertEqual(r.status_code, 409)
                corps = r.json()
                self.assertEqual((corps['code'], corps['manage_url'], corps['manage_label']),
                                 ('ai_budget', KEYS_URL, 'Voir ma consommation Modal'))
                self.assertNotIn('state', corps)
                self.assertNotIn('Activer', corps['manage_label'])

    def test_app_non_autorisee_403_sans_lien(self):
        for nom, vue in self.vues.items():
            with self.subTest(nom):
                self.reseau_ia(hub=[Rep(403, {'code': 'forbidden'})])
                r = vue()
                self.assertEqual(r.status_code, 403)
                self.assertEqual(r.json()['code'], 'ai_not_allowed')
                self.assertNotIn('manage_url', r.json())

    # ── Erreurs rendues par Modal ─────────────────────────────────────────────
    def test_modele_qui_demarre_503(self):
        for nom, vue in self.vues.items():
            with self.subTest(nom):
                self.reseau_ia(modal=[Rep(503)])
                r = vue()
                self.assertEqual(r.status_code, 503)
                self.assertEqual(r.json(), {'code': 'ai_warming', 'detail': lab_ai._ERRORS['warming'][1]})

    def test_aucune_500_ni_fuite_sur_reponse_imprevue(self):
        pannes_hub = {
            'hub illisible': Rep(200, brut='<html>'),
            'hub clé incomplète': Rep(200, {'key_id': 'wk-ID-modal'}),
            'hub sans endpoint image ni chat': Rep(200, {'key_id': 'wk-ID-modal', 'key_secret': 'ws-SECRET-modal-0123',
                                                         'endpoints': {}}),
            'hub 500': Rep(500),
            'hub 409 inconnu': Rep(409, {'code': 'autre'}),
            'hub injoignable': requests.ConnectionError(f'{URL_CLE} refusé'),
            'hub redirige': Rep(302),
        }
        pannes_modal_communes = {
            'modal illisible': Rep(200, brut='<html>'),
            'modal 401': Rep(401),
            'modal 500': Rep(500),
            'modal délai': requests.Timeout(f'{MODAL_CHAT} {MODAL_IMAGE} lent'),
            'modal injoignable': requests.ConnectionError(f'{MODAL_CHAT} {MODAL_IMAGE} refusé'),
        }
        pannes_modal = {
            'suggest': {
                **pannes_modal_communes,
                'sans choices': Rep(200, {'choices': []}),
                'objet de travers': Rep(200, {'choices': [{'message': {'content': 5}}]}),
                'JSON non conforme': modal_json({'rien': 'à voir'}),
                'mauvais type': modal_json({**PROPOSITION, 'damage': 'beaucoup'}),
                'tableau': modal_json([1, 2, 3]),
                'pas du JSON': modal_json('ceci n’est pas du JSON'),
                'tronqué': modal_json(PROPOSITION, finish='length'),
            },
            'image': {
                **pannes_modal_communes,
                'data vide': Rep(200, {'data': []}),
                'sans b64_json': Rep(200, {'data': [{'url': 'https://ailleurs.test/x.png'}]}),
                'b64 invalide': Rep(200, {'data': [{'b64_json': '$$$ pas du base64'}]}),
                'pas une image': modal_image(b'ceci n est pas une image'),
                'image tronquée': modal_image(PNG[:-20]),
            },
        }
        for nom, vue in self.vues.items():
            for panne, rep in pannes_hub.items():
                with self.subTest(vue=nom, panne=panne):
                    self.reseau_ia(hub=[rep])
                    r = vue()
                    self.assertIn(r.status_code, (409, 502, 504), r.content)
                    self.assertTrue(r.json()['code'].startswith('ai_'))
                    self.assertSansSecret(r)
            for panne, rep in pannes_modal[nom].items():
                with self.subTest(vue=nom, panne=panne):
                    self.reseau_ia(modal=[rep])
                    r = vue()
                    self.assertIn(r.status_code, (502, 504), r.content)
                    self.assertIn(r.json()['code'], ('ai_bad_response', 'ai_unavailable', 'ai_timeout'))
                    self.assertSansSecret(r)

    def test_image_trop_lourde_pour_la_route_icon(self):
        """L'aperçu ne doit pas promettre une image que « Utiliser cette image » refuserait (413)."""
        self.reseau_ia(modal=[modal_image(PNG)])
        with override_settings(IMAGE_MAX_BYTES=len(PNG) - 1):
            r = self.vues['image']()
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.json()['code'], 'ai_bad_response')

    # ── Réponses normales ─────────────────────────────────────────────────────
    def test_suggestion_rendue_sans_rien_persister(self):
        make_weapon('Épée du catalogue')
        reseau = self.reseau_ia(modal=[modal_json(PROPOSITION)])
        r = self.vues['suggest']()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json(), PROPOSITION)
        (_, url, kw), = reseau.vers('modal')
        self.assertEqual(url, f'{MODAL_CHAT}/v1/chat/completions')
        corps = kw['json']
        self.assertNotIn('model', corps)
        self.assertEqual(corps['response_format']['type'], 'json_schema')
        schema = corps['response_format']['json_schema']['schema']
        self.assertEqual(set(schema['required']), {'name', 'description', 'rationale', 'style', 'damage'})
        # Le catalogue existant sert de contexte ; la saisie en cours part dans le message.
        systeme, message = corps['messages'][0]['content'], corps['messages'][-1]['content']
        self.assertIn('Épée du catalogue', systeme)
        self.assertIn('Arc', message)
        self.assertEqual(list(Item.objects.values_list('name', flat=True)), ['Épée du catalogue'])

    def test_image_rendue_sans_etre_enregistree(self):
        reseau = self.reseau_ia(modal=[modal_image(PNG)])
        r = self.vues['image']()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json(), {'image_base64': base64.b64encode(PNG).decode(), 'mime_type': 'image/png'})
        (_, url, kw), = reseau.vers('modal')
        self.assertEqual(url, f'{MODAL_IMAGE}/v1/images/generations')
        self.assertEqual(kw['json'], {'prompt': 'un bloc de pierre', 'size': '512x512',
                                      'response_format': 'b64_json', 'n': 1})
        # Ni dépôt dans storage, ni fiche : rien avant « Utiliser cette image ».
        self.storage_post.assert_not_called()
        self.assertEqual(SpriteAsset.objects.count(), 0)

    def test_ancien_champ_provider_ignore(self):
        """Un frontend d'avant le chantier envoie encore `provider` : sans effet."""
        for nom, data in (('suggest', {'category': 'weapon', 'provider': 'skynet'}),
                          ('image', {'prompt': 'p', 'provider': 'claude'})):
            with self.subTest(nom):
                self.reseau_ia(modal=[self.bonne_reponse[nom]])
                url = {'suggest': '/api/catalogue-assistant/suggest/',
                       'image': '/api/image-assistant/generate/'}[nom]
                self.assertEqual(self.call('post', url, self.alice, data).status_code, 200)

    # ── Qui paie ──────────────────────────────────────────────────────────────
    def test_vue_payee_avec_le_jeton_de_la_personne(self):
        for nom, vue in self.vues.items():
            with self.subTest(nom):
                reseau = self.reseau_ia(modal=[self.bonne_reponse[nom]])
                self.assertEqual(vue().status_code, 200)
                (_, url, kw), = reseau.vers('hub')
                self.assertEqual(url, URL_CLE)
                self.assertEqual(kw['headers'], {'Authorization': f'Bearer {self.alice}'})
                self.assertNotIn('json', kw)
                self.assertEqual(reseau.vers('keycloak'), [])   # pas de compte de service

    def test_cle_redemandee_a_chaque_appel(self):
        reseau = self.reseau_ia(modal=[modal_image(PNG)])
        for _ in range(3):
            self.assertEqual(self.vues['image']().status_code, 200)
        self.assertEqual(len(reseau.vers('hub')), 3)

    # ── Requêtes refusées avant tout appel ────────────────────────────────────
    def test_demande_invalide_sans_appel(self):
        cas = [
            ('/api/catalogue-assistant/suggest/', {'category': 'vaisseau'}, 404),
            ('/api/catalogue-assistant/suggest/', {'category': None}, 404),
            ('/api/image-assistant/generate/', {'prompt': '   '}, 400),
            ('/api/image-assistant/generate/', {'prompt': ['liste']}, 400),
            ('/api/image-assistant/generate/', {}, 400),
        ]
        for url, data, attendu in cas:
            with self.subTest(url=url, data=data):
                reseau = self.reseau_ia()
                self.assertEqual(self.call('post', url, self.alice, data).status_code, attendu)
                self.assertEqual(reseau.appels, [])


class TailleImageTests(SimpleTestCase):
    """Seules 256, 512 et 1024 sont servies : toute autre taille est ramenée à la plus proche."""

    def test_taille_la_plus_proche(self):
        attendus = {
            '512x512': '512x512', '256x256': '256x256', '1024x1024': '1024x1024',
            '64x64': '256x256', '300x200': '256x256', '400x400': '512x512',
            '384x384': '256x256',           # à égalité, la plus petite
            '700x500': '512x512', '800x600': '1024x1024', '900x900': '1024x1024', '2048x2048': '1024x1024',
            '640 × 480': '512x512', 700: '512x512', 1000: '1024x1024',
            '': '512x512', None: '512x512', 'grand': '512x512', True: '512x512',
        }
        for demande, taille in attendus.items():
            with self.subTest(demande=demande):
                self.assertEqual(image_client.nearest_size(demande), taille)
                self.assertIn(taille, lab_ai._IMAGE_SIZES)


class MigrationPurgeTests(TransactionTestCase):
    """0023 vide les clés, 0024 retire la table : aucune clé ne reste en base."""

    AVANT = [('api', '0022_retirer_comptes_exemple')]

    def _migrer(self, cible):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(cible)

    def _dernieres(self):
        return MigrationExecutor(connection).loader.graph.leaf_nodes()

    def test_purge_puis_retrait(self):
        self.addCleanup(lambda: self._migrer(self._dernieres()))
        self._migrer(self.AVANT)
        with connection.cursor() as cur:
            cur.execute(
                "INSERT INTO ai_provider_configs (owner_email, provider, api_key, model_name, updated_at)"
                " VALUES (%s, %s, %s, %s, now()), (%s, %s, %s, %s, now()), (%s, %s, %s, %s, now())",
                ['alice@ssolab.local', 'claude', 'gAAAAA-cle-chiffree-alice', '',
                 'alice@ssolab.local', 'gemini', 'gAAAAA-cle-chiffree-gemini', '',
                 'bob@ssolab.local', 'openai', 'cle-en-clair-bob', 'm'])

        self._migrer([('api', '0023_purger_cles_ia')])
        with connection.cursor() as cur:
            cur.execute('SELECT count(*) FROM ai_provider_configs')
            self.assertEqual(cur.fetchone()[0], 0)

        self._migrer(self._dernieres())
        tables = connection.introspection.table_names()
        self.assertNotIn('ai_provider_configs', tables)
        # Aucune table de l'app ne garde une colonne de clé.
        with connection.cursor() as cur:
            for table in tables:
                noms = [c.name for c in connection.introspection.get_table_description(cur, table)]
                self.assertFalse([n for n in noms if 'api_key' in n or n == 'model_name'], table)


class EtatIATests(CraftTestCase):
    """`GET /api/ai-status/` (I3 v7, `lab_ai.status_view`) : ce que le bandeau affiche
    avant tout appel d'IA. Jamais Modal, jamais la clé, jamais mis en cache."""

    def etat(self, tok=None):
        return self.call('get', '/api/ai-status/', token('alice') if tok is None else tok, tolere_500=True)

    def test_prete(self):
        reseau = self.reseau_ia()   # clé rendue par le faux oauth-hub
        r = self.etat()
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json(), {'ready': True, 'code': None, 'state': None})
        self.assertEqual(r['Cache-Control'], 'no-store')
        self.assertEqual(reseau.vers('modal'), [])
        for secret in SECRETS:
            self.assertNotIn(secret, r.content.decode())

    def test_en_construction(self):
        self.reseau_ia(hub=[hub_409('not_ready', state='building')])
        r = self.etat()
        self.assertEqual(r.status_code, 200, r.content)
        corps = r.json()
        self.assertEqual((corps['ready'], corps['code'], corps['state']), (False, 'not_ready', 'building'))
        self.assertEqual((corps['manage_url'], corps['manage_label']), (MANAGE_URL, 'Suivre la construction'))

    def test_budget(self):
        self.reseau_ia(hub=[hub_409('budget_reached')])
        corps = self.etat().json()
        self.assertEqual((corps['ready'], corps['code']), (False, 'budget'))
        self.assertEqual((corps['manage_url'], corps['manage_label']), (KEYS_URL, 'Voir ma consommation Modal'))

    def test_hub_refuse_403(self):
        self.reseau_ia(hub=[Rep(403, {'code': 'forbidden'})])
        r = self.etat()
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()['code'], 'ai_not_allowed')
        self.assertEqual(r['Cache-Control'], 'no-store')

    def test_sans_jeton_ni_groupe_refuse(self):
        self.assertIn(self.call('get', '/api/ai-status/').status_code, (401, 403))
        self.assertEqual(self.etat(token('mallory', groups=['autre'])).status_code, 403)
        self.assertEqual(self.reseau.appels, [])
