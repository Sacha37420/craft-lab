import { Component, EventEmitter, inject, input, Output, signal } from '@angular/core';
import { ApiService, CatalogueSuggestion, SuggestCategory } from '../../core/api.service';
import { AiErrorComponent } from '../lab-ai/ai-error.component';
import { AiStatusBannerComponent } from '../lab-ai/ai-status-banner.component';
import { readAiError } from '../lab-ai/lab-ai';

/**
 * Bouton « Suggérer avec l'IA » + aperçu de la proposition, réutilisé sur les
 * pages d'édition du catalogue (Lot 2 pour les 5 catégories d'objets, Lot 4
 * pour les monstres — cf. cahier des charges section 2). N'applique jamais
 * rien tout seul au formulaire — la page parente reçoit la suggestion via
 * `(apply)` et décide quoi en faire, l'utilisateur garde la main pour
 * éditer/annuler avant d'enregistrer (même principe que l'assistant de
 * robot-lab : proposer, jamais persister directement).
 *
 * IA du lab (chantier « modal-ia ») : plus de choix de fournisseur ni de clé.
 * Le panneau ouvre la fenêtre d'édition : il porte donc le bandeau d'état de l'IA
 * (`<app-ai-status-banner />`, en tête de l'écran) ; une erreur `ai_*` est rendue par
 * `<app-ai-error>` (phrase et lien venus du backend, aucun libellé écrit ici).
 */
@Component({
  selector: 'app-ai-suggest-panel',
  standalone: true,
  imports: [AiStatusBannerComponent, AiErrorComponent],
  templateUrl: './ai-suggest-panel.component.html',
})
export class AiSuggestPanelComponent {
  private api = inject(ApiService);

  category = input.required<SuggestCategory>();
  partial = input<Record<string, unknown>>({});

  @Output() apply = new EventEmitter<CatalogueSuggestion>();

  loading = signal(false);
  /** Message d'une erreur qui n'est pas une erreur d'IA (`ai_*`). */
  error = signal<string | null>(null);
  /** Erreur `ai_*` de la dernière demande, rendue par `<app-ai-error>`. */
  aiError = signal<unknown>(null);
  suggestion = signal<CatalogueSuggestion | null>(null);

  suggest(): void {
    this.loading.set(true);
    this.error.set(null);
    this.aiError.set(null);
    this.suggestion.set(null);
    this.api.suggestCatalogueEntity(this.category(), this.partial()).subscribe({
      next: s => { this.suggestion.set(s); this.loading.set(false); },
      error: err => {
        this.loading.set(false);
        if (readAiError(err)) {
          this.aiError.set(err);
        } else {
          this.error.set(err.error?.detail ?? `Erreur ${err.status}`);
        }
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
