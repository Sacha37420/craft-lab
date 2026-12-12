import { Component, EventEmitter, inject, input, Output, signal } from '@angular/core';
import { ApiService, CatalogueSuggestion, SuggestCategory, aiManageUrl } from '../../core/api.service';

/**
 * Bouton « Suggérer avec l'IA » + aperçu de la proposition, réutilisé sur les
 * pages d'édition du catalogue (Lot 2 pour les 5 catégories d'objets, Lot 4
 * pour les monstres — cf. cahier des charges section 2). N'applique jamais
 * rien tout seul au formulaire — la page parente reçoit la suggestion via
 * `(apply)` et décide quoi en faire, l'utilisateur garde la main pour
 * éditer/annuler avant d'enregistrer (même principe que l'assistant de
 * robot-lab : proposer, jamais persister directement).
 *
 * IA du lab (chantier « modal-ia ») : plus de choix de fournisseur ni de clé ;
 * si l'IA n'est pas activée pour ce compte, lien vers « Mes IA » d'oauth-hub.
 */
@Component({
  selector: 'app-ai-suggest-panel',
  standalone: true,
  imports: [],
  templateUrl: './ai-suggest-panel.component.html',
})
export class AiSuggestPanelComponent {
  private api = inject(ApiService);

  category = input.required<SuggestCategory>();
  partial = input<Record<string, unknown>>({});

  @Output() apply = new EventEmitter<CatalogueSuggestion>();

  loading = signal(false);
  error = signal<string | null>(null);
  /** Lien « Activer l'IA de cette application » (réponse `ai_not_ready` / `ai_budget`). */
  manageUrl = signal<string | null>(null);
  suggestion = signal<CatalogueSuggestion | null>(null);

  suggest(): void {
    this.loading.set(true);
    this.error.set(null);
    this.manageUrl.set(null);
    this.suggestion.set(null);
    this.api.suggestCatalogueEntity(this.category(), this.partial()).subscribe({
      next: s => { this.suggestion.set(s); this.loading.set(false); },
      error: err => {
        this.loading.set(false);
        this.manageUrl.set(aiManageUrl(err?.error));
        this.error.set(err.error?.detail ?? `Erreur ${err.status}`);
      },
    });
  }

  applySuggestion(): void {
    const s = this.suggestion();
    if (!s) return;
    this.apply.emit(s);
    this.suggestion.set(null);
  }

  dismiss(): void {
    this.suggestion.set(null);
  }
}
