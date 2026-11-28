import { HttpResponse, http } from "msw";
import { API_V1_BASE, AUTH_LOGOUT_PATH, type AuthSession, type AuthUser } from "../lib/api";
import { accountHandlers } from "./account";
import { apiKeyHandlers } from "./api-keys";
import { modelKeyHandlers } from "./model-key";
import { beatHandlers } from "./beats";
import { lessonsHandlers } from "./lessons";
import { ADMIN_MODEL_ALLOWLIST } from "./models";
import { pathDraftHandlers } from "./path-drafts";
import { pathsHandlers } from "./paths";
import { progressHandlers } from "./progress";
import { publicHandlers } from "./public";
import { shapingHandlers } from "./shaping";
import { startingPointHandlers } from "./starting-points";
import { tutorHandlers } from "./tutor";

// Contract-shaped fakes for the session endpoint AL-020/AL-021 will serve live.
// The default is an authenticated, non-admin learner; tests override per-case
// with `server.use(...)` to exercise the signed-out and provider variants.

/**
 * The default identity: a plain, non-admin learner. Exported on its own — like
 * `adminUser` below — so a test can vary one field (AL-230 serves a learner
 * holding a per-user `tutor` override) without respelling the whole user, or
 * reaching through the session union's nullable `user` to spread it.
 */
export const learnerUser: AuthUser = {
  id: "99999999-9999-4999-8999-999999999999",
  username: "learner",
  display_name: "Dev Learner",
  email: "learner@example.com",
  is_admin: false,
  model_allowlist: [],
  // `tutor`, `streaks`, and `analyst` all now default **on** in
  // the real `FLAG_DEFAULTS` registry (AL-203/AL-270, Streaks TDD D7, Phase 3
  // TDD D10, Phase 6 TDD D12 — all five launched flags run the same
  // dark-then-flip playbook). The fake learner ships them off anyway: this
  // fixture's job is to make every gated surface opt in explicitly via
  // `server.use(...)`, so a test proves the gate itself
  // (`routers/v1/beats.py`'s own `require_analyst_enabled`, and its Phase
  // 2/5/3 twins) rather than inheriting an accident of whatever the backend
  // default happens to be this week.
  feature_flags: { tutor: false, streaks: false, analyst: false },
};

export const authenticatedSession: AuthSession = {
  authenticated: true,
  provider: "keycloak",
  user: learnerUser,
};

/**
 * The admin identity (email domain in `ADMIN_EMAIL_DOMAINS`, TDD §7) behind the
 * sessions below: the only user carrying a non-empty `model_allowlist`, and so
 * the only one the admin model picker (AL-065, §5.3/D14) renders for. Exported
 * on its own so a test can vary one field (e.g. a narrower `model_allowlist`)
 * without respelling the whole user; the default session above stays a plain
 * learner, and tests install these with `server.use(...)`.
 */
export const adminUser: AuthUser = {
  id: "88888888-8888-4888-8888-888888888888",
  username: "admin",
  display_name: "Dev Admin",
  email: "admin@example.com",
  is_admin: true,
  model_allowlist: [...ADMIN_MODEL_ALLOWLIST],
  // Admins dogfood the tutor before launch (ADMIN_DEFAULT_FLAGS, AL-203).
  feature_flags: { tutor: true },
};

export const adminSession: AuthSession = {
  authenticated: true,
  provider: "keycloak",
  user: adminUser,
};

/**
 * An admin whose `MODEL_ALLOWLIST` is empty — nothing to pick, so the picker has
 * no reason to render. Guards the "admin" branch against assuming a non-empty
 * list (the allowlist is config, and config can be emptied).
 */
export const adminSessionNoModels: AuthSession = {
  authenticated: true,
  provider: "keycloak",
  user: { ...adminUser, model_allowlist: [] },
};

export const signedOutSession: AuthSession = {
  authenticated: false,
  provider: "keycloak",
  user: null,
};

export const handlers = [
  http.get(`${API_V1_BASE}/push-config`, () => new HttpResponse(null, { status: 404 })),
  http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(authenticatedSession)),
  http.post(AUTH_LOGOUT_PATH, () => new HttpResponse(null, { status: 204 })),
  ...pathsHandlers,
  ...pathDraftHandlers,
  ...startingPointHandlers,
  ...lessonsHandlers,
  ...tutorHandlers,
  ...shapingHandlers,
  ...progressHandlers,
  ...beatHandlers,
  ...accountHandlers,
  ...publicHandlers,
  ...apiKeyHandlers,
  ...modelKeyHandlers,
];
