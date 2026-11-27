/* ============================================================
   SKILLORAX — ROUTE & ROLE GUARDS (Frontend/js/guards.js)
   Enforces frontend navigation rules backed by server-side
   role verification endpoints (/api/auth/learner|instructor|admin/access/).
   ============================================================ */
(function (global) {
  "use strict";

  const API = global.SkilloraXAPI;
  const Auth = global.SkilloraXAuth;

  if (!API || !Auth) {
    throw new Error("SkilloraXAPI and SkilloraXAuth must be loaded before js/guards.js");
  }

  function redirectTo(url) {
    global.location.replace(url);
  }

  async function verifyAccessEndpoint(endpoint) {
    if (!Auth.hasSessionToken()) {
      return { authorized: false, status: 401, user: null };
    }
    try {
      const data = await API.get(endpoint, { auth: true, retryOn401: true });
      if (data && data.authorized && data.user) {
        return { authorized: true, status: 200, user: data.user };
      }
      return { authorized: false, status: 403, user: null };
    } catch (err) {
      const status = err && err.status ? err.status : 0;
      return { authorized: false, status, user: null, error: err };
    }
  }

  async function requireLearner() {
    const result = await verifyAccessEndpoint("/api/auth/learner/access/");
    if (result.authorized) return result;

    if (result.status === 403) {
      const user = await Auth.fetchMe();
      return { authorized: false, status: 403, user };
    }
    return result;
  }

  async function requireInstructor() {
    const result = await verifyAccessEndpoint("/api/auth/instructor/access/");
    if (result.authorized) return result.user;

    if (result.status === 403) {
      const user = await Auth.fetchMe();
      const role = Auth.getEffectiveRole(user);
      if (role === "admin") {
        redirectTo("admin.html");
        return null;
      }
      if (role === "learner") {
        redirectTo("index.html?error=forbidden_educator");
        return null;
      }
    }

    Auth.clearSession();
    redirectTo("index.html?auth=login&next=educator.html");
    return null;
  }

  async function requireAdmin() {
    const result = await verifyAccessEndpoint("/api/auth/admin/access/");
    if (result.authorized) return result.user;

    if (result.status === 403) {
      const user = await Auth.fetchMe();
      const role = Auth.getEffectiveRole(user);
      if (role === "instructor") {
        redirectTo("educator.html?error=forbidden_admin");
        return null;
      }
      if (role === "learner") {
        redirectTo("index.html?error=forbidden_admin");
        return null;
      }
    }

    Auth.clearSession();
    redirectTo("index.html?auth=login&next=admin.html");
    return null;
  }

  function routeUserByRole(user) {
    const target = Auth.getRedirectTarget(user);
    if (target === "educator.html" || target === "admin.html") {
      global.location.href = target;
      return true;
    }
    return false;
  }

  global.SkilloraXGuards = {
    verifyAccessEndpoint,
    requireLearner,
    requireInstructor,
    requireAdmin,
    routeUserByRole,
  };
})(window);
