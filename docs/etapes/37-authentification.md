# Authentification — compte unique de Bruno

Issue : #37 · Branche : `feature/37-authentification`

## Objectif

Réserver l'application à Bruno : sans connexion, aucune donnée de l'atelier n'est lisible et le quota du LLM ne peut pas être consommé.

## Conception

| Point | Choix |
| --- | --- |
| Compte | un seul : `APP_USER`, `APP_PASSWORD_HASH`, `SESSION_SECRET` en variables d'environnement ; une valeur absente = personne ne se connecte (503) |
| Mot de passe | haché scrypt salé (bibliothèque standard, aucune dépendance), produit en local par `python -m scripts.hash_password` (12 caractères au moins, saisie masquée) |
| Session | jeton `utilisateur|expiration` signé HMAC-SHA256, dans un cookie `session` HttpOnly, Secure, SameSite=Lax, valable 12 h ; changer `SESSION_SECRET` déconnecte tout le monde |
| Essais | 5 connexions par minute et par client, puis 429 |
| Routes publiques | `/api/health`, `/api/keepalive` (garde son propre jeton), `/api/auth/login`, `/api/auth/logout` ; tout le reste répond 401 sans session |
| Documentation de l'API | `/api/docs` et `/api/openapi.json` désactivées : elles listaient toutes les routes |
| Front | page de connexion au démarrage et à tout 401, bouton œil pour afficher ou masquer le mot de passe (masqué de nouveau à l'envoi), bouton « Se déconnecter » |

Code : fonctions pures dans `app/domain/auth.py` (spécifiées par `tests/test_auth.py`, 30 tests TDD), routes et dépendance `require_session` dans `app/routers/auth.py`, protection appliquée par routeur dans `app/main.py`.

## Preuves

- `tests/test_auth_api.py` (23 tests) : chaque route des routeurs protégés appelée sans session répond 401 ; cookie avec HttpOnly, Secure, SameSite et Max-Age 43 200 ; 6e essai → 429 ; expiration à 12 h ; cookie forgé refusé.
- `tests/conftest.py` connecte Bruno pour les autres tests, qui testent les fonctions et non l'accès.
- Essai au navigateur en local avec un compte fictif : mauvais mot de passe refusé avec message, connexion, déconnexion.

## Mise en service

Avant de fusionner dans `main`, renseigner `APP_USER`, `APP_PASSWORD_HASH` et `SESSION_SECRET` dans les variables du service Render. Sinon l'application déployée refuse toute connexion.
