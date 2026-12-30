/** Le catalogue : ce qu'un membre y décrit est ce que le jeu utilisera pour tout le monde. */
import { expect, test, type Page } from '@playwright/test';
import { creer, ouvrirAvecApi } from './aides';
import { surveiller, unique } from './outils';

const carte = (page: Page, nom: string) =>
  page.locator('.catalogue-card').filter({ has: page.getByText(nom, { exact: true }) });
const fenetre = (page: Page, titre: string) =>
  page.locator('.modal').filter({ has: page.getByRole('heading', { name: titre, exact: true }) });

// Les libellés de l'app ne sont pas reliés à leurs champs : on vise l'attribut `name`.

test('je crée un block avec sa recette et son butin, et son ingrédient ne peut plus être supprimé', async ({ page }) => {
  const garde = surveiller(page);
  const api = await ouvrirAvecApi(page, 'catalogue/blocks');
  const ingredient = unique('Sable');
  await creer(api, '/api/blocks/', { name: ingredient, hardness: 1 });
  await page.reload();

  const nom = unique('Verre');
  await page.getByRole('button', { name: '+ Nouveau block' }).click();
  const creation = fenetre(page, 'Nouveau block');
  await creation.locator('input[name="name"]').fill(nom);
  await creation.locator('textarea[name="description"]').fill('Laisse passer la lumière');
  await creation.getByLabel('Apparaît dans la génération de terrain').check();
  await creation.locator('input[name="hardness"]').fill('2.5');
  await creation.getByRole('button', { name: 'Enregistrer', exact: true }).click();
  await expect(creation).toHaveCount(0);

  await carte(page, nom).getByRole('button', { name: 'Recette / Drops' }).click();
  const detail = fenetre(page, nom);
  const recette = detail.locator('.inline-form').filter({ has: page.locator('select[name="recipeIngredient"]') });
  await recette.locator('select').selectOption({ label: `${ingredient} (block)` });
  await recette.locator('input[name="recipeQuantity"]').fill('3');
  await recette.getByRole('button', { name: '+ Ajouter' }).click();
  await expect(detail.getByText(`3x ${ingredient}`, { exact: true })).toBeVisible();

  const butin = detail.locator('.inline-form').filter({ has: page.locator('select[name="dropItem"]') });
  await butin.locator('select').selectOption({ label: `${ingredient} (block)` });
  await butin.locator('input[name="dropQuantity"]').fill('2');
  await butin.locator('input[name="dropChance"]').fill('0.5');
  await butin.getByRole('button', { name: '+ Ajouter' }).click();
  await expect(detail.getByText(`2x ${ingredient} (50%)`, { exact: true })).toBeVisible();

  await page.reload();
  await expect(carte(page, nom)).toContainText('Laisse passer la lumière');
  await expect(carte(page, nom)).toContainText('Dureté 2.5');
  await expect(carte(page, nom)).toContainText('Généré');
  await carte(page, nom).getByRole('button', { name: 'Recette / Drops' }).click();
  await expect(fenetre(page, nom).getByText(`3x ${ingredient}`, { exact: true })).toBeVisible();
  await expect(fenetre(page, nom).getByText(`2x ${ingredient} (50%)`, { exact: true })).toBeVisible();
  await fenetre(page, nom).getByRole('button', { name: 'Fermer', exact: true }).click();

  page.on('dialog', (question) => void question.accept());
  await carte(page, ingredient).getByRole('button', { name: 'Supprimer' }).click();
  await expect(page.getByText('Cet objet est référencé ailleurs dans le catalogue')).toBeVisible();
  await page.reload();
  await expect(carte(page, ingredient)).toBeVisible();
  // Le produit supprimé, plus rien ne retient l'ingrédient.
  await carte(page, nom).getByRole('button', { name: 'Supprimer' }).click();
  await expect(carte(page, nom)).toHaveCount(0);
  await carte(page, ingredient).getByRole('button', { name: 'Supprimer' }).click();
  await expect(carte(page, ingredient)).toHaveCount(0);
  garde.verifier();
});

test('je crée une carte avec un palier et son taux de blocks, et un doublon est refusé', async ({ page }) => {
  const garde = surveiller(page);
  const api = await ouvrirAvecApi(page, 'catalogue/cartes');
  const block = unique('Granit');
  await creer(api, '/api/blocks/', { name: block, hardness: 1, is_generated: true });
  await page.reload();

  const nom = unique('Grottes');
  await page.getByRole('button', { name: '+ Nouvelle carte' }).click();
  const creation = fenetre(page, 'Nouvelle carte');
  await creation.locator('input[name="name"]').fill(nom);
  await creation.getByRole('button', { name: 'Enregistrer', exact: true }).click();
  await expect(creation).toHaveCount(0);

  await carte(page, nom).getByRole('button', { name: 'Paliers / Aperçu' }).click();
  const detail = fenetre(page, nom);
  await expect(detail.getByText('Aucun palier')).toBeVisible();
  await expect(detail.locator('input[name="tierDepthIndex"]')).toHaveValue('0');
  await detail.locator('input[name="tierVoidRate"]').fill('0.4');
  await detail.getByRole('button', { name: '+ Ajouter' }).click();
  await expect(detail.getByText('Palier 0 — vide 40%', { exact: true })).toBeVisible();

  await detail.getByRole('button', { name: 'Taux', exact: true }).click();
  const palier = fenetre(page, 'Palier 0');
  const taux = palier.locator('.inline-form').filter({ has: page.locator('select[name="blockRateBlock"]') });
  const ajouterTaux = async (valeur: string) => {
    await taux.locator('select').selectOption({ label: block });
    await taux.locator('input[name="blockRateValue"]').fill(valeur);
    await taux.getByRole('button', { name: '+ Ajouter' }).click();
  };
  await ajouterTaux('0.6');
  await expect(palier.getByText(`${block} — 60%`, { exact: true })).toBeVisible();
  // Le formulaire se vide après un ajout réussi : on attend cet état avant de ressaisir.
  await expect(taux.locator('input[name="blockRateValue"]')).toHaveValue('0.1');
  await ajouterTaux('0.9');
  await expect(palier.getByRole('alert')).toHaveText('Cette ligne figure déjà dans la liste.');

  await page.reload();
  await carte(page, nom).getByRole('button', { name: 'Paliers / Aperçu' }).click();
  await expect(detail.getByText('Palier 0 — vide 40%', { exact: true })).toBeVisible();
  await detail.getByRole('button', { name: 'Générer un aperçu' }).click();
  await expect(detail.locator('app-terrain-preview')).toBeVisible();
  await detail.getByRole('button', { name: 'Taux', exact: true }).click();
  await expect(palier.getByText(`${block} — 60%`, { exact: true })).toBeVisible();
  await expect(palier.getByText(`${block} — 90%`, { exact: true })).toHaveCount(0);
  garde.verifier();
});
