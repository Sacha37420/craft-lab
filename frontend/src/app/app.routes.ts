import { Routes } from '@angular/router';
import { BlocksComponent } from './pages/catalogue/blocks/blocks.component';
import { WeaponsComponent } from './pages/catalogue/weapons/weapons.component';
import { ProjectilesComponent } from './pages/catalogue/projectiles/projectiles.component';
import { ArtifactsComponent } from './pages/catalogue/artifacts/artifacts.component';
import { ToolsComponent } from './pages/catalogue/tools/tools.component';
import { StatusEffectsComponent } from './pages/catalogue/status-effects/status-effects.component';
import { MonstersComponent } from './pages/catalogue/monsters/monsters.component';
import { MapsComponent } from './pages/catalogue/maps/maps.component';
import { PortalsComponent } from './pages/catalogue/portals/portals.component';
import { BibliothequeComponent } from './pages/catalogue/bibliotheque/bibliotheque.component';

export const routes: Routes = [
  { path: '',        redirectTo: 'jouer', pathMatch: 'full' },
  { path: 'catalogue/blocks',        component: BlocksComponent },
  { path: 'catalogue/armes',         component: WeaponsComponent },
  { path: 'catalogue/projectiles',   component: ProjectilesComponent },
  { path: 'catalogue/artefacts',     component: ArtifactsComponent },
  { path: 'catalogue/outils',        component: ToolsComponent },
  { path: 'catalogue/effets-statut', component: StatusEffectsComponent },
  { path: 'catalogue/monstres',      component: MonstersComponent },
  { path: 'catalogue/cartes',        component: MapsComponent },
  { path: 'catalogue/portails',      component: PortalsComponent },
  { path: 'catalogue/bibliotheque',  component: BibliothequeComponent },
  {
    path: 'jouer',
    loadComponent: () => import('./pages/play/play.component').then(m => m.PlayComponent),
  },
  // Ancienne page de saisie des clés Claude/Mistral/Gemini/OpenAI, retirée (chantier
  // « modal-ia » : l'IA s'active dans oauth-hub) : un favori ramène à l'accueil.
  { path: 'parametrage', redirectTo: 'jouer' },
  { path: '**',      redirectTo: 'jouer' },
];
