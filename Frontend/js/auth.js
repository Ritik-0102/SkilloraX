/* ============================================================
   SKILLORAX — AUTHENTICATION CLIENT (Frontend/js/auth.js)
   Handles register, login, current user (/api/auth/me/),
   refresh (/api/auth/refresh/), and logout (/api/auth/logout/).

   Token Storage Design:
   - Passwords are NEVER stored in browser storage.
   - Refresh and access tokens are NOT stored in localStorage;
     for local multi-page navigation they live in tab-scoped
     sessionStorage + memory, and can switch to HttpOnly cookies
     in production via SkilloraXAPI.configure({ useCookieAuth: true }).
   ============================================================ */
(function (global) {
  "use strict";

  const API = global.SkilloraXAPI;
  if (!API) {
    throw new Error("SkilloraXAPI (js/api.js) must be loaded before js/auth.js");
  }

  const STORAGE_KEYS = {
    ACCESS: "skillorax_access_token",
    REFRESH: "skillorax_refresh_token",
    USER: "skillorax_user_profile",
  };

  let memoryAccessToken = null;
  let memoryUser = null;
  let refreshPromise = null;

  function ssGet(key) {
    try {
      return global.sessionStorage.getItem(key);
    } catch (_err) {
      return null;
    }
  }

  function ssSet(key, value) {
    try {
      if (value === null || value === undefined) {
        global.sessionStorage.removeItem(key);
      } else {
        global.sessionStorage.setItem(key, value);
      }
    } catch (_err) {
      // Ignore storage errors in restricted contexts; in-memory fallback stays active.
    }
  }

  function purgeLegacyPrototypeAuth() {
    try {
      global.localStorage.removeItem("texa_current_user");
    } catch (_err) {
      // Ignore
    }
  }

  function getAccessToken() {
    if (memoryAccessToken) return memoryAccessToken;
    const stored = ssGet(STORAGE_KEYS.ACCESS);
    memoryAccessToken = stored || null;
    return memoryAccessToken;
  }

  function getRefreshToken() {
    return ssGet(STORAGE_KEYS.REFRESH) || null;
  }

  function setTokens(tokens) {
    if (!tokens || API.isCookieMode()) return;
    if (tokens.access) {
      memoryAccessToken = tokens.access;
      ssSet(STORAGE_KEYS.ACCESS, tokens.access);
    }
    if (tokens.refresh) {
      ssSet(STORAGE_KEYS.REFRESH, tokens.refresh);
    }
  }

  function setUser(user) {
    memoryUser = user || null;
    if (user) {
      ssSet(STORAGE_KEYS.USER, JSON.stringify(user));
    } else {
      ssSet(STORAGE_KEYS.USER, null);
    }
  }

  function getCachedUser() {
    if (memoryUser) return memoryUser;
    const raw = ssGet(STORAGE_KEYS.USER);
    if (!raw) return null;
    try {
      memoryUser = JSON.parse(raw);
      return memoryUser;
    } catch (_err) {
      return null;
    }
  }

  function clearSession() {
    memoryAccessToken = null;
    memoryUser = null;
    ssSet(STORAGE_KEYS.ACCESS, null);
    ssSet(STORAGE_KEYS.REFRESH, null);
    ssSet(STORAGE_KEYS.USER, null);
    purgeLegacyPrototypeAuth();
  }

  function getEffectiveRole(user) {
    const u = user || getCachedUser();
    if (!u) return null;
    if (u.effective_role) return u.effective_role;
    if (u.is_staff) return "admin";
    return u.role || "learner";
  }

  function getRedirectTarget(user) {
    const role = getEffectiveRole(user);
    if (role === "admin") return "admin.html";
    if (role === "instructor") return "educator.html";
    return "index.html";
  }

  function hasSessionToken() {
    if (API.isCookieMode()) return true;
    return Boolean(getAccessToken() || getRefreshToken());
  }

  async function refreshAccessToken() {
    if (refreshPromise) return refreshPromise;

    refreshPromise = (async () => {
      const refresh = getRefreshToken();
      if (!API.isCookieMode() && !refresh) {
        clearSession();
        return false;
      }
      try {
        const body = API.isCookieMode() ? {} : { refresh };
        const data = await API.post("/api/auth/refresh/", body, {
          auth: false,
          retryOn401: false,
        });
        if (data && data.access) {
          setTokens({
            access: data.access,
            refresh: data.refresh || refresh,
          });
          return true;
        }
        clearSession();
        return false;
      } catch (_err) {
        clearSession();
        return false;
      } finally {
        refreshPromise = null;
      }
    })();

    return refreshPromise;
  }

  async function register(payload) {
    const role = payload && payload.role ? String(payload.role).trim().toLowerCase() : "learner";
    if (role !== "learner" && role !== "instructor") {
      throw new API.ApiError(
        "Public registration only supports Learner or Instructor accounts.",
        400,
        { role: ["Invalid account type."] },
        { role: "Public registration only supports Learner or Instructor accounts." }
      );
    }

    const requestBody = {
      username: (payload.username || "").trim(),
      email: (payload.email || "").trim().toLowerCase(),
      display_name: (payload.display_name || "").trim(),
      role,
      password: payload.password || "",
      password_confirm: payload.password_confirm || "",
    };

    const data = await API.post("/api/auth/register/", requestBody, {
      auth: false,
      retryOn401: false,
    });

    purgeLegacyPrototypeAuth();
    if (data && data.tokens) setTokens(data.tokens);
    if (data && data.user) setUser(data.user);
    return data;
  }

  async function login(credentials) {
    const identifier = (credentials && (credentials.username || credentials.email) ? (credentials.username || credentials.email) : "").trim();
    const password = credentials && credentials.password ? credentials.password : "";

    const data = await API.post(
      "/api/auth/login/",
      { username: identifier, password },
      { auth: false, retryOn401: false }
    );

    purgeLegacyPrototypeAuth();
    if (data && data.tokens) setTokens(data.tokens);
    if (data && data.user) setUser(data.user);

    // Confirm authoritative profile directly from /api/auth/me/
    const verifiedUser = await fetchMe();
    return verifiedUser || (data ? data.user : null);
  }

  async function fetchMe() {
    if (!hasSessionToken()) {
      clearSession();
      return null;
    }

    if (!getAccessToken() && getRefreshToken() && !API.isCookieMode()) {
      const ok = await refreshAccessToken();
      if (!ok) return null;
    }

    try {
      const data = await API.get("/api/auth/me/", { auth: true, retryOn401: true });
      if (data && data.user) {
        setUser(data.user);
        return data.user;
      }
      clearSession();
      return null;
    } catch (_err) {
      clearSession();
      return null;
    }
  }

  async function logout() {
    const refresh = getRefreshToken();
    const access = getAccessToken();
    try {
      if (access || API.isCookieMode()) {
        await API.post(
          "/api/auth/logout/",
          refresh ? { refresh } : {},
          { auth: true, retryOn401: false }
        );
      }
    } catch (_err) {
      // Clear local session state even if network/token is already invalid.
    } finally {
      clearSession();
    }
  }

  API.setAuthHooks({
    getAccessToken,
    refreshAccessToken,
    onUnauthorized: clearSession,
  });

  global.SkilloraXAuth = {
    register,
    login,
    fetchMe,
    refreshAccessToken,
    logout,
    clearSession,
    getAccessToken,
    getRefreshToken,
    getCachedUser,
    hasSessionToken,
    isAuthenticated: () => Boolean(getCachedUser() && hasSessionToken()),
    getEffectiveRole,
    getRedirectTarget,
  };
})(window);
