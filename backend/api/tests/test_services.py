"""Ce qui sort de l'app : le service `storage` (l'IA du lab : test_ia_du_lab.py).

Tenu ici :
  • vers `storage`, c'est le jeton de l'utilisateur courant qui est transmis, tel
    quel, et le chemin du fichier est décidé par le serveur, jamais par le client ;
"""
from __future__ import annotations

import base64

import requests
from django.core.files.uploadedfile import SimpleUploadedFile

from api.models import Item, Monster, SpriteAsset

from .base import (
    STORAGE, CraftTestCase, image, make_monster, make_weapon,
    reponse, token,
)

PNG = image('PNG')
PNG_B64 = base64.b64encode(PNG).decode()


class IconesTests(CraftTestCase):

    def setUp(self) -> None:
        super().setUp()
        self.tok = token('alice')
        self.arme = make_weapon()
        self.url = f'/api/weapons/{self.arme.pk}/icon/'

    def test_l_icone_part_vers_storage_avec_le_jeton_de_l_appelant(self):
        self.storage_ok()
        resp = self.call('post', self.url, self.tok, {'image_base64': PNG_B64, 'mime_type': 'image/png'})
        self.assertEqual(resp.status_code, 200, resp.content)

        self.storage_post.assert_called_once()
        (url,), kwargs = self.storage_post.call_args
        chemin = f'icons/weapon/{self.arme.pk}.png'
        self.assertEqual(url, f'{STORAGE}/api/files/craft-lab/')
        # Le jeton de l'utilisateur, transmis tel quel : pas de compte de service.
        self.assertEqual(kwargs['headers'], {'Authorization': f'Bearer {self.tok}'})
        self.assertEqual(kwargs['data'], {'relative_path': chemin})
        self.assertEqual(kwargs['files']['file'], (f'{self.arme.pk}.png', PNG, 'image/png'))
        self.assertTrue(kwargs['timeout'])

        self.assertEqual(Item.objects.get().icon_path, chemin)
        self.assertEqual(resp.json()['icon_url'], f'/api/files/craft-lab/content/{chemin}')

    def test_le_chemin_ne_vient_jamais_du_client(self):
        self.storage_ok()
        self.call('post', self.url, self.tok, {
            'image_base64': PNG_B64, 'relative_path': '../../autre-partage/x.png',
            'icon_path': '/etc/passwd', 'path': 'x',
        })
        self.assertEqual(self.storage_post.call_args.kwargs['data'],
                         {'relative_path': f'icons/weapon/{self.arme.pk}.png'})
        self.assertEqual(Item.objects.get().icon_path, f'icons/weapon/{self.arme.pk}.png')

    def test_une_regeneration_ecrase_le_meme_fichier(self):
        self.storage_ok()
        for _ in range(2):
            self.call('post', self.url, self.tok, {'image_base64': PNG_B64})
        chemins = {c.kwargs['data']['relative_path'] for c in self.storage_post.call_args_list}
        self.assertEqual(chemins, {f'icons/weapon/{self.arme.pk}.png'})

    def test_fichier_envoye_directement(self):
        self.storage_ok()
        fichier = SimpleUploadedFile('dessin.webp', PNG, content_type='image/webp')
        resp = self.call('post', self.url, self.tok, {'file': fichier}, fmt='multipart')
        self.assertEqual(resp.status_code, 200, resp.content)
        nom, octets, mime = self.storage_post.call_args.kwargs['files']['file']
        # Le type transmis est celui du contenu, pas celui qu'annonce le client.
        self.assertEqual((octets, mime), (PNG, 'image/png'))

    def test_image_absente_ou_illisible_refusee_sans_appeler_storage(self):
        for data in ({}, {'image_base64': ''}, {'image_base64': 'pas du base64 !!'},
                     {'image_base64': PNG_B64[:-3] + '$$$'}):
            with self.subTest(data=data):
                self.assertEqual(self.call('post', self.url, self.tok, data).status_code, 400)
        self.storage_post.assert_not_called()
        self.assertEqual(Item.objects.get().icon_path, '')

    def test_refus_ou_panne_de_storage_ne_change_rien(self):
        cas = {
            'refus': dict(return_value=reponse(403, text='interdit')),
            'erreur': dict(return_value=reponse(500, text='panne')),
            'reponse_200_au_lieu_de_201': dict(return_value=reponse(200)),
            'injoignable': dict(side_effect=requests.ConnectionError('coupé')),
            'delai': dict(side_effect=requests.Timeout('trop long')),
        }
        for nom, comportement in cas.items():
            with self.subTest(cas=nom):
                self.storage_post.reset_mock(return_value=True, side_effect=True)
                self.storage_post.configure_mock(**comportement)
                resp = self.call('post', self.url, self.tok, {'image_base64': PNG_B64})
                self.assertEqual(resp.status_code, 502)
                self.assertNotIn(self.tok, resp.content.decode())
                self.assertEqual(Item.objects.get().icon_path, '')

    def test_panne_de_storage_ne_renvoie_pas_l_adresse_interne(self):
        # Une exception `requests` porte l'URL demandée dans son texte.
        self.storage_post.side_effect = requests.ConnectionError(
            f"HTTPConnectionPool(host='storage.test', port=8000): Max retries exceeded "
            f"with url: {STORAGE}/api/files/craft-lab/",
        )
        resp = self.call('post', self.url, self.tok, {'image_base64': PNG_B64})
        self.assertEqual(resp.status_code, 502)
        corps = resp.content.decode()
        self.assertNotIn('storage.test', corps)
        self.assertNotIn('/api/files/', corps)

    def test_refus_de_storage_ne_renvoie_pas_son_corps_brut(self):
        """Le message d'erreur est affiché à l'écran : jamais le corps rendu par storage."""
        self.storage_post.side_effect = None
        self.storage_post.return_value = reponse(403, text='<html>Corps-brut-de-storage</html>')
        resp = self.call('post', self.url, self.tok, {'image_base64': PNG_B64})
        self.assertEqual(resp.status_code, 502)
        self.assertNotIn('Corps-brut-de-storage', resp.content.decode())
        self.assertIn('403', resp.json()['detail'])

    def test_icone_de_monstre_et_sa_fiche_dans_la_bibliotheque(self):
        """Une seule fiche par monstre, mise à jour à chaque régénération."""
        self.storage_ok()
        monstre = make_monster()
        url = f'/api/monsters/{monstre.pk}/icon/'
        self.call('post', url, self.tok, {'image_base64': PNG_B64})
        chemin = f'icons/monster/{monstre.pk}.png'
        self.assertEqual(Monster.objects.get().icon_path, chemin)
        fiche = SpriteAsset.objects.get()
        self.assertEqual((fiche.file_path, fiche.category, fiche.source, fiche.created_by_email),
                         (chemin, 'monster-creature', 'ai-generated', 'alice@ssolab.local'))

        fichier = SimpleUploadedFile('m.png', PNG, content_type='image/png')
        self.call('post', url, token('bob', ['amis']), {'file': fichier}, fmt='multipart')
        fiche = SpriteAsset.objects.get()                 # toujours une seule
        self.assertEqual((fiche.source, fiche.created_by_email), ('upload', 'bob@ssolab.local'))

    def test_panne_de_storage_sur_un_monstre_ne_cree_pas_de_fiche(self):
        self.storage_post.side_effect = requests.ConnectionError('coupé')
        monstre = make_monster()
        resp = self.call('post', f'/api/monsters/{monstre.pk}/icon/', self.tok, {'image_base64': PNG_B64})
        self.assertEqual(resp.status_code, 502)
        self.assertEqual(SpriteAsset.objects.count(), 0)
        self.assertEqual(Monster.objects.get().icon_path, '')


JPEG = image('JPEG')
GIF = image('GIF')
WEBP = image('WEBP')
PAS_DES_IMAGES = {
    'html': b'<!doctype html><script>alert(1)</script>',
    'svg': b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
    'texte': b'bonjour',
    'executable': b'MZ\x90\x00\x03',
    'riff_non_webp': b'RIFF\x10\x00\x00\x00WAVEfmt ',
    'png_tronque': b'\x89PNG',
    # Signature valide, contenu qui ne se décode pas : refusé depuis le décodage
    # réel par Pillow (chantier « failles », F9).
    'signature_png_seule': b'\x89PNG\r\n\x1a\n' + b'octets-de-test',
    'signature_jpeg_seule': b'\xff\xd8\xff\xe0\x00\x10JFIF' + b'octets',
    'signature_gif_seule': b'GIF89a' + b'octets',
    'signature_webp_seule': b'RIFF\x10\x00\x00\x00WEBPVP8 ' + b'octets',
    'vide': b'',
}


class ContenuImageTests(CraftTestCase):
    """Ce qui part vers `storage` comme icône ou sprite est une image : c'est le
    contenu qui est examiné, pas l'extension ni le type annoncé par le client."""

    def setUp(self) -> None:
        super().setUp()
        self.tok = token('alice')
        self.storage_ok()
        self.routes = {
            'icone_objet': (f'/api/weapons/{make_weapon().pk}/icon/', {}),
            'icone_monstre': (f'/api/monsters/{make_monster().pk}/icon/', {}),
            'bibliotheque': ('/api/sprite-assets/', {'name': 'Bras', 'category': 'monster-part'}),
        }

    def test_un_fichier_qui_n_est_pas_une_image_est_refuse(self):
        for route, (url, extra) in self.routes.items():
            for nom, octets in PAS_DES_IMAGES.items():
                with self.subTest(route=route, contenu=nom, envoi='multipart'):
                    fichier = SimpleUploadedFile('icone.png', octets, content_type='image/png')
                    resp = self.call('post', url, self.tok, {**extra, 'file': fichier}, fmt='multipart')
                    self.assertEqual(resp.status_code, 400)
                if octets:
                    with self.subTest(route=route, contenu=nom, envoi='base64'):
                        resp = self.call('post', url, self.tok, {
                            **extra, 'image_base64': base64.b64encode(octets).decode(),
                            'mime_type': 'image/png'})
                        self.assertEqual(resp.status_code, 400)
        self.storage_post.assert_not_called()
        self.assertEqual(SpriteAsset.objects.count(), 0)
        self.assertEqual(Item.objects.get().icon_path, '')
        self.assertEqual(Monster.objects.get().icon_path, '')

    def test_formats_acceptes_et_type_tire_du_contenu(self):
        formats = {'image/png': PNG, 'image/jpeg': JPEG, 'image/gif': GIF, 'image/webp': WEBP}
        for route, (url, extra) in self.routes.items():
            for mime, octets in formats.items():
                with self.subTest(route=route, mime=mime):
                    # Type annoncé volontairement faux : il ne compte pas.
                    fichier = SimpleUploadedFile('x.html', octets, content_type='text/html')
                    resp = self.call('post', url, self.tok, {**extra, 'file': fichier}, fmt='multipart')
                    self.assertIn(resp.status_code, (200, 201), resp.content)
                    _, envoyes, transmis = self.storage_post.call_args.kwargs['files']['file']
                    self.assertEqual((envoyes, transmis), (octets, mime))

    def test_l_extension_d_un_sprite_suit_le_contenu(self):
        url, extra = self.routes['bibliotheque']
        for octets, extension in ((PNG, '.png'), (JPEG, '.jpg'), (GIF, '.gif'), (WEBP, '.webp')):
            with self.subTest(extension=extension):
                resp = self.call('post', url, self.tok, {
                    **extra, 'image_base64': base64.b64encode(octets).decode(),
                    'mime_type': 'text/html'})
                self.assertEqual(resp.status_code, 201, resp.content)
                self.assertTrue(resp.json()['file_path'].endswith(extension), resp.json()['file_path'])


class BibliothequeTests(CraftTestCase):
    """`/api/sprite-assets/` — ce que le client choisit, et ce qu'il ne choisit pas."""

    def setUp(self) -> None:
        super().setUp()
        self.tok = token('alice')

    def creer(self, **data):
        return self.call('post', '/api/sprite-assets/', self.tok,
                         {'name': 'Bras', 'category': 'monster-part', 'image_base64': PNG_B64, **data})

    def test_source_et_chemin_sont_decides_par_le_serveur(self):
        self.storage_ok()
        resp = self.creer(source='cc0-bundled', file_path='../../ailleurs.png',
                          created_by_email='bob@ssolab.local', slot_hint='arm', tags='rouge, gros ,')
        self.assertEqual(resp.status_code, 201, resp.content)
        fiche = SpriteAsset.objects.get()
        self.assertEqual((fiche.source, fiche.created_by_email, fiche.slot_hint, fiche.tags),
                         ('ai-generated', 'alice@ssolab.local', 'arm', ['rouge', 'gros']))
        self.assertRegex(fiche.file_path, r'^sprite-assets/monster-part/[0-9a-f]{32}\.png$')
        (url,), kwargs = self.storage_post.call_args
        self.assertEqual(url, f'{STORAGE}/api/files/craft-lab/')
        self.assertEqual(kwargs['data'], {'relative_path': fiche.file_path})
        self.assertEqual(kwargs['headers'], {'Authorization': f'Bearer {self.tok}'})
        self.assertEqual(resp.json()['asset_url'], f'/api/files/craft-lab/content/{fiche.file_path}')

    def test_un_fichier_envoye_est_marque_upload(self):
        self.storage_ok()
        fichier = SimpleUploadedFile('bras.png', PNG, content_type='image/png')
        resp = self.call('post', '/api/sprite-assets/', self.tok,
                         {'name': 'Bras', 'category': 'monster-part', 'file': fichier,
                          'source': 'cc0-bundled'}, fmt='multipart')
        self.assertEqual(resp.status_code, 201, resp.content)
        self.assertEqual(SpriteAsset.objects.get().source, 'upload')

    def test_deux_depots_deux_chemins(self):
        self.storage_ok()
        self.creer()
        self.creer()
        self.assertEqual(len(set(SpriteAsset.objects.values_list('file_path', flat=True))), 2)

    def test_saisies_refusees_avant_tout_envoi(self):
        for data in ({'category': 'inconnue'}, {'category': '../../x'}, {'category': None},
                     {'name': ''}, {'name': '   '}, {'image_base64': ''},
                     {'image_base64': 'pas du base64 !!'}):
            with self.subTest(data=data):
                self.assertEqual(self.creer(**data).status_code, 400)
        self.storage_post.assert_not_called()
        self.assertEqual(SpriteAsset.objects.count(), 0)

    def test_panne_de_storage_ne_cree_pas_de_fiche(self):
        self.storage_post.side_effect = None
        self.storage_post.return_value = reponse(403, text='interdit')
        self.assertEqual(self.creer().status_code, 502)
        self.assertEqual(SpriteAsset.objects.count(), 0)

    def test_source_et_chemin_ne_se_modifient_pas(self):
        fiche = SpriteAsset.objects.create(name='Bras', category='monster-part', source='upload',
                                           file_path='sprite-assets/monster-part/abc.png',
                                           created_by_email='alice@ssolab.local')
        resp = self.call('patch', f'/api/sprite-assets/{fiche.pk}/', token('bob', ['amis']), {
            'name': 'Bras gauche', 'source': 'cc0-bundled', 'file_path': 'icons/weapon/1.png',
            'created_by_email': 'bob@ssolab.local',
        })
        self.assertEqual(resp.status_code, 200, resp.content)
        fiche.refresh_from_db()
        self.assertEqual((fiche.name, fiche.source, fiche.file_path, fiche.created_by_email),
                         ('Bras gauche', 'upload', 'sprite-assets/monster-part/abc.png',
                          'alice@ssolab.local'))

    def test_adresse_d_une_image_embarquee_ou_stockee(self):
        SpriteAsset.objects.create(name='A', category='block', source='cc0-bundled', file_path='b/a.png')
        SpriteAsset.objects.create(name='B', category='block', source='upload', file_path='b/b.png',
                                   tags=['rouge'], slot_hint='body')
        SpriteAsset.objects.create(name='Casque', category='other', source='upload', file_path='c.png')
        adresses = {a['name']: a['asset_url'] for a in self.get('/api/sprite-assets/', self.tok).json()}
        self.assertEqual(adresses['A'], 'assets/sprite-library/b/a.png')       # statique, sans storage
        self.assertEqual(adresses['B'], '/api/files/craft-lab/content/b/b.png')

        def noms(**filtre):
            return sorted(a['name'] for a in self.get('/api/sprite-assets/', self.tok, filtre).json())
        self.assertEqual(noms(category='block'), ['A', 'B'])
        self.assertEqual(noms(tag='rouge'), ['B'])
        self.assertEqual(noms(slot_hint='body'), ['B'])
        self.assertEqual(noms(search='cas'), ['Casque'])
