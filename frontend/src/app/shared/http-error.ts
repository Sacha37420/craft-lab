import { HttpErrorResponse } from '@angular/common/http';

/**
 * Message lisible pour une requête refusée ou en échec : le premier message
 * rendu par l'API (`detail`, liste, ou erreur de champ de DRF), sinon une phrase
 * selon le cas — jamais un code HTTP seul ni le corps brut d'une réponse.
 */
export function messageErreur(err: HttpErrorResponse): string {
  const body: unknown = err?.error;
  let first: unknown = null;
  if (Array.isArray(body)) {
    first = body[0];
  } else if (body && typeof body === 'object') {
    const obj = body as Record<string, unknown>;
    first = obj['detail'] ?? Object.values(obj)[0];
  }
  if (Array.isArray(first)) first = first[0];
  if (typeof first === 'string' && first.trim()) return first;

  if (err?.status === 0) return 'Serveur injoignable — vérifiez votre connexion puis réessayez.';
  if (err?.status === 401 || err?.status === 403) return 'Action refusée pour votre compte.';
  if (err?.status === 404) return 'Élément introuvable — il a peut-être été supprimé entre-temps.';
  if (err?.status >= 500) return 'Le serveur a rencontré une erreur — réessayez dans un instant.';
  return 'La demande a échoué — vérifiez les valeurs saisies puis réessayez.';
}
