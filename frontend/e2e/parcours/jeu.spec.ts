/**
 * Une partie : le jeu est dessiné dans un canvas, donc rien n'est jugé sur l'image. On lit ce que le jeu
 * dit ailleurs : l'inventaire et la vie (HTML), la partie enregistrée, les messages échangés avec le
 * relais multijoueur (WebSocket).
 */
import { expect, test, type Page } from '@playwright/test';
import { creer, ouvrirAvecApi, type Api } from './aides';
import { ouvrir, surveiller, unique } from './outils';

interface Message { type: string; x?: number; y?: number; [cle: string]: unknown }

/** Relève les messages du relais. À appeler avant d'entrer en jeu. */
function ecouterRelais(page: Page): { recus: Message[]; envoyes: Message[] } {
  const relais = { recus: [] as Message[], envoyes: [] as Message[] };
  page.on('websocket', (ws) => {
    ws.on('framereceived', (trame) => relais.recus.push(JSON.parse(String(trame.payload))));
    ws.on('framesent', (trame) => relais.envoyes.push(JSON.parse(String(trame.payload))));
  });
  return relais;
}

const dernierePosition = (messages: Message[]) => messages.filter((m) => m.type === 'move').at(-1);

/**
 * Terrain connu d'avance, quel que soit le hasard de la génération : un palier entièrement vide sur un
 * palier entièrement plein. Le joueur apparaît donc au centre, debout sur un sol plat.
 */
async function terrainPlat(api: Api): Promise<{ carte: string; block: string }> {
  const block = unique('Terre');
  const carte = unique('Plaine');
  const b = await creer(api, '/api/blocks/', { name: block, hardness: 0, is_generated: true });
  const c = await creer(api, '/api/game-maps/', { name: carte });
  await creer(api, '/api/depth-tiers/', { game_map: c.id, depth_index: 0, void_rate: 1 });
  const sol = await creer(api, '/api/depth-tiers/', { game_map: c.id, depth_index: 1, void_rate: 0 });
  await creer(api, `/api/depth-tiers/${sol.id}/block-rates/`, { block: b.id, rate: 1 });
  return { carte, block };
}

const choisirCarte = (page: Page, nom: string) =>
  page.locator('.catalogue-card.selectable').filter({ hasText: nom }).click();
const partie = (page: Page, nom: string) =>
  page.locator('.catalogue-card').filter({ has: page.getByText(nom, { exact: true }) });

async function commencer(page: Page, carte: string, nom: string): Promise<void> {
  await choisirCarte(page, carte);
  await page.locator('input[name="worldName"]').fill(nom);
  await page.getByRole('button', { name: 'Commencer' }).click();
  await enJeu(page, nom);
}

async function enJeu(page: Page, nom: string): Promise<void> {
  await expect(page.locator('#phaser-container canvas')).toBeVisible({ timeout: 15_000 });
  await expect(page.locator('.play-overlay').getByText(nom, { exact: true })).toBeVisible();
  await expect(page.getByText('PV 100 / 100')).toBeVisible();
}

test('une partie sans nom ou sur une carte sans palier ne démarre pas, et je sais pourquoi', async ({ page }) => {
  const garde = surveiller(page);
  const api = await ouvrirAvecApi(page, 'jouer');
  const vide = unique('Carte vide');
  await creer(api, '/api/game-maps/', { name: vide });
  await page.reload();

  await expect(page.getByRole('button', { name: 'Commencer' })).toBeDisabled();
  await choisirCarte(page, vide);
  await page.locator('input[name="worldName"]').fill('   ');
  await page.getByRole('button', { name: 'Commencer' }).click();
  await expect(page.getByText('Donnez un nom à cette partie.')).toBeVisible();

  const nom = unique('Impossible');
  await page.locator('input[name="worldName"]').fill(nom);
  await page.getByRole('button', { name: 'Commencer' }).click();
  await expect(page.getByText("Cette carte n'a aucun palier de profondeur")).toBeVisible();
  await expect(page.locator('#phaser-container')).toHaveCount(0);

  await page.reload();
  await expect(page.getByRole('heading', { name: 'Nouvelle partie' })).toBeVisible();
  await expect(partie(page, nom)).toHaveCount(0);
  garde.verifier();
});

test('je mine un block, je me déplace, je quitte, et je retrouve ma partie telle quelle', async ({ page }) => {
  const garde = surveiller(page);
  const relais = ecouterRelais(page);
  const api = await ouvrirAvecApi(page, 'jouer');
  const { carte, block } = await terrainPlat(api);
  await page.reload();
  const nom = unique('Partie');
  await commencer(page, carte, nom);

  // Le relais a accepté le billet (« welcome ») et le jeu lui envoie la position du joueur.
  await expect.poll(() => relais.recus.some((m) => m.type === 'welcome'), { timeout: 15_000 }).toBe(true);
  await expect.poll(() => dernierePosition(relais.envoyes), { timeout: 15_000 }).toBeTruthy();

  // Miner la case du sol à droite du joueur : il est au centre du canvas (960 × 560), une case fait 32 px.
  const canvas = (await page.locator('#phaser-container canvas').boundingBox())!;
  const objet = page.locator('.play-inventory-item').filter({ hasText: block });
  await expect(objet).toHaveCount(0);
  await page.mouse.move(canvas.x + 512, canvas.y + 288);
  await page.mouse.down();
  await expect(objet).toContainText('×1');
  await page.mouse.up();

  // Marcher vers la gauche : la position envoyée aux autres joueurs recule d'au moins une case.
  const depart = dernierePosition(relais.envoyes)!.x!;
  await page.keyboard.down('ArrowLeft');
  await expect.poll(() => dernierePosition(relais.envoyes)!.x!).toBeLessThan(depart - 32);
  await page.keyboard.up('ArrowLeft');

  await page.getByRole('button', { name: 'Personnage' }).click();
  await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/character/') && r.request().method() === 'PUT' && r.ok()),
    page.getByTitle('zombie', { exact: true }).click(),
  ]);
  await page.getByRole('button', { name: 'Sauvegarder' }).click();
  await expect(page.getByText('Partie sauvegardée.')).toBeVisible();
  await page.getByRole('button', { name: 'Quitter' }).click();
  await expect(partie(page, nom)).toBeVisible();

  // Une seule case creusée est enregistrée : celle qui a été minée.
  const { corps: parties } = await api<{ id: number; name: string }[]>('GET', '/api/worlds/');
  const { corps: detail } = await api('GET', `/api/worlds/${parties.find((p) => p.name === nom)!.id}/`);
  expect(detail.block_diff).toEqual({ '61,10': null });

  await page.reload();
  await partie(page, nom).getByRole('button', { name: 'Continuer' }).click();
  await enJeu(page, nom);
  await expect(objet).toContainText('×1');
  await page.getByRole('button', { name: 'Personnage' }).click();
  await expect(page.getByTitle('zombie', { exact: true })).toHaveClass(/ai-pack-thumb-selected/);
  garde.verifier();
});

test('deux joueurs dans la même partie se voient arriver, bouger et partir', async ({ page }) => {
  const garde = surveiller(page);
  const relais = ecouterRelais(page);
  const api = await ouvrirAvecApi(page, 'jouer');
  const { carte } = await terrainPlat(api);
  await page.reload();
  const nom = unique('À deux');
  await commencer(page, carte, nom);
  await expect.poll(() => dernierePosition(relais.envoyes), { timeout: 15_000 }).toBeTruthy();
  const compagnon = 'avec 1 autre(s) joueur(s) connecté(s)';
  await expect(page.getByText(compagnon)).toHaveCount(0);

  // Second joueur : un autre onglet du même compte, le relais compte les connexions.
  const second = await page.context().newPage();
  const gardeSecond = surveiller(second);
  await ouvrir(second, 'jouer');
  await partie(second, nom).getByRole('button', { name: 'Continuer' }).click();
  await enJeu(second, nom);
  await expect(second.getByText(compagnon)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(compagnon)).toBeVisible();
  await expect.poll(() => dernierePosition(relais.recus), { timeout: 15_000 }).toBeTruthy();

  await second.getByRole('button', { name: 'Quitter' }).click();
  await expect(second.getByRole('heading', { name: 'Parties sauvegardées' })).toBeVisible();
  await expect(page.getByText(compagnon)).toHaveCount(0);
  gardeSecond.verifier();
  garde.verifier();
});
