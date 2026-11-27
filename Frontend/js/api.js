/* ============================================================
   SKILLORAX — CENTRAL API CLIENT (Frontend/js/api.js)
   Configurable base URL, JSON fetch wrapper, Authorization
   headers, automatic 401 token refresh, and error extraction.
   ============================================================ */
(function (global) {
  "use strict";

  const DEFAULT_LOCAL_API_URL = "http://127.0.0.1:8000";
  // Set this to your deployed HTTPS backend URL (e.g. "https://<service>.onrender.com")
  // once the Render Web Service is created, or override via <meta name="skillorax-api-base-url">.
  const CONFIGURED_PRODUCTION_API_URL = 'https://skillorax-backend.onrender.com';

  const config = {
    baseUrl: null,
    // Set to true when production moves to HttpOnly cookie authentication.
    useCookieAuth: false,
  };

  let tokenProvider = () => null;
  let refreshHandler = null;
  let unauthorizedHandler = null;
  let warnedMissingProdUrl = false;

  class ApiError extends Error {
    constructor(message, status, data, fieldErrors) {
      super(message);
      this.name = "ApiError";
      this.status = status;
      this.data = data || null;
      this.fieldErrors = fieldErrors || {};
    }
  }

  function isLocalDevelopmentOrigin() {
    if (typeof global === "undefined" || !global.location) {
      return true;
    }
    const protocol = String(global.location.protocol || "").toLowerCase();
    const host = String(global.location.hostname || "").toLowerCase();
    return (
      protocol === "file:" ||
      host === "" ||
      host === "localhost" ||
      host === "127.0.0.1" ||
      host === "::1"
    );
  }

  function resolveBaseUrl() {
    if (config.baseUrl) {
      return config.baseUrl.replace(/\/+$/, "");
    }
    if (typeof global.SKILLORAX_API_BASE_URL === "string" && global.SKILLORAX_API_BASE_URL.trim()) {
      return global.SKILLORAX_API_BASE_URL.trim().replace(/\/+$/, "");
    }
    if (typeof document !== "undefined") {
      const meta = document.querySelector('meta[name="skillorax-api-base-url"]');
      if (meta && meta.content && meta.content.trim()) {
        return meta.content.trim().replace(/\/+$/, "");
      }
    }
    if (!isLocalDevelopmentOrigin()) {
      const prodUrl = String(CONFIGURED_PRODUCTION_API_URL || "").trim();
      if (prodUrl) {
        return prodUrl.replace(/\/+$/, "");
      }
      if (!warnedMissingProdUrl && typeof console !== "undefined" && console.warn) {
        warnedMissingProdUrl = true;
        console.warn(
          "SkilloraXAPI: Production backend URL is not configured. Set CONFIGURED_PRODUCTION_API_URL in js/api.js or <meta name=\"skillorax-api-base-url\"> after deploying the backend."
        );
      }
    }
    return DEFAULT_LOCAL_API_URL;
  }

  function configure(options) {
    if (!options || typeof options !== "object") return;
    if (typeof options.baseUrl === "string") {
      config.baseUrl = options.baseUrl.trim() || null;
    }
    if (typeof options.useCookieAuth === "boolean") {
      config.useCookieAuth = options.useCookieAuth;
    }
  }

  function setAuthHooks(hooks) {
    if (!hooks) return;
    if (typeof hooks.getAccessToken === "function") tokenProvider = hooks.getAccessToken;
    if (typeof hooks.refreshAccessToken === "function") refreshHandler = hooks.refreshAccessToken;
    if (typeof hooks.onUnauthorized === "function") unauthorizedHandler = hooks.onUnauthorized;
  }

  function defaultHttpErrorMessage(status) {
    if (status === 404) {
      return "Requested API endpoint was not found (404). Please ensure the backend server is up to date and restarted.";
    }
    if (status >= 500) {
      return `Server error (${status}). Please try again shortly.`;
    }
    return status ? `Request failed (${status}).` : "Network error. Please ensure the backend server is running.";
  }

  function extractErrorDetails(data, status) {
    const fieldErrors = {};
    if (!data || typeof data !== "object") {
      return {
        message: defaultHttpErrorMessage(status),
        fieldErrors,
      };
    }

    if (typeof data.detail === "string" && data.detail.trim()) {
      return { message: data.detail.trim(), fieldErrors };
    }

    if (Array.isArray(data.non_field_errors) && data.non_field_errors.length) {
      return { message: String(data.non_field_errors[0]), fieldErrors };
    }

    const parts = [];
    Object.keys(data).forEach((key) => {
      const val = data[key];
      const msg = Array.isArray(val) ? String(val[0]) : typeof val === "string" ? val : JSON.stringify(val);
      fieldErrors[key] = msg;
      if (key === "non_field_errors" || key === "detail") {
        parts.push(msg);
      } else {
        const label = key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
        parts.push(`${label}: ${msg}`);
      }
    });

    return {
      message: parts.length ? parts.join(" ") : `Request failed (${status}).`,
      fieldErrors,
    };
  }

  async function parseResponseBody(response) {
    const contentType = (response.headers.get("content-type") || "").toLowerCase();
    if (contentType.includes("application/json")) {
      try {
        return await response.json();
      } catch (_err) {
        return null;
      }
    }
    if (contentType.includes("text/html")) {
      return null;
    }
    try {
      const text = (await response.text() || "").trim();
      if (!text || /^<(?:!doctype|html|head|body|title|h1)\b/i.test(text)) {
        return null;
      }
      return { detail: text.length > 300 ? text.slice(0, 300) + "..." : text };
    } catch (_err) {
      return null;
    }
  }

  async function request(path, options) {
    const opts = options || {};
    const method = (opts.method || "GET").toUpperCase();
    const useAuth = opts.auth !== false;
    const retryOn401 = opts.retryOn401 !== false;
    const headers = Object.assign({ Accept: "application/json" }, opts.headers || {});

    let body = opts.body;
    if (body !== undefined && body !== null && !(body instanceof FormData) && typeof body !== "string") {
      body = JSON.stringify(body);
      if (!headers["Content-Type"]) {
        headers["Content-Type"] = "application/json";
      }
    }

    if (useAuth && !config.useCookieAuth) {
      const token = tokenProvider();
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }
    }

    const url = `${resolveBaseUrl()}${path.startsWith("/") ? path : `/${path}`}`;
    let response;
    try {
      response = await fetch(url, {
        method,
        headers,
        body,
        credentials: config.useCookieAuth ? "include" : "same-origin",
      });
    } catch (_networkErr) {
      throw new ApiError(
        "Unable to reach SkilloraX API. Make sure the Django server is running at " + resolveBaseUrl() + ".",
        0,
        null,
        {}
      );
    }

    if (response.status === 401 && useAuth && retryOn401 && refreshHandler) {
      const refreshed = await refreshHandler();
      if (refreshed) {
        return request(path, Object.assign({}, opts, { retryOn401: false }));
      }
      if (unauthorizedHandler) {
        unauthorizedHandler();
      }
    }

    const data = await parseResponseBody(response);

    if (!response.ok) {
      if (response.status === 401 && useAuth && unauthorizedHandler) {
        unauthorizedHandler();
      }
      const extracted = extractErrorDetails(data, response.status);
      throw new ApiError(extracted.message, response.status, data, extracted.fieldErrors);
    }

    return data;
  }

  function buildQuery(params) {
    if (!params || typeof params !== "object") return "";
    const qs = new URLSearchParams();
    Object.keys(params).forEach((key) => {
      const val = params[key];
      if (val !== undefined && val !== null && String(val).trim() !== "") {
        qs.set(key, String(val).trim());
      }
    });
    const str = qs.toString();
    return str ? `?${str}` : "";
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  const coursesApi = {
    listPublic: (params) =>
      request(`/api/courses/${buildQuery(params)}`, { method: "GET", auth: false }),
    getDetail: (id) =>
      request(`/api/courses/${id}/`, { method: "GET", auth: true }),
    listMyCourses: (params) =>
      request(`/api/courses/my-courses/${buildQuery(params)}`, { method: "GET", auth: true }),
    instructorStudents: (params) =>
      request(`/api/courses/instructor/students/${buildQuery(params)}`, { method: "GET", auth: true }),
    create: (payload) =>
      request("/api/courses/", { method: "POST", body: payload, auth: true }),
    update: (id, payload) =>
      request(`/api/courses/${id}/`, { method: "PATCH", body: payload, auth: true }),
    remove: (id) =>
      request(`/api/courses/${id}/`, { method: "DELETE", auth: true }),
    submit: (id) =>
      request(`/api/courses/${id}/submit/`, { method: "POST", auth: true }),
    adminListAll: (params) =>
      request(`/api/courses/admin/all/${buildQuery(params)}`, { method: "GET", auth: true }),
    adminApprove: (id) =>
      request(`/api/courses/admin/${id}/approve/`, { method: "POST", auth: true }),
    adminReject: (id, rejectionReason) =>
      request(`/api/courses/admin/${id}/reject/`, {
        method: "POST",
        body: { rejection_reason: rejectionReason },
        auth: true,
      }),
    adminUnpublish: (id) =>
      request(`/api/courses/admin/${id}/unpublish/`, { method: "POST", auth: true }),
    getCurriculum: (courseId) =>
      request(`/api/courses/${courseId}/curriculum/`, { method: "GET", auth: true }),
    createSection: (courseId, payload) =>
      request(`/api/courses/${courseId}/sections/`, { method: "POST", body: payload, auth: true }),
    updateSection: (sectionId, payload) =>
      request(`/api/courses/sections/${sectionId}/`, { method: "PATCH", body: payload, auth: true }),
    deleteSection: (sectionId) =>
      request(`/api/courses/sections/${sectionId}/`, { method: "DELETE", auth: true }),
    reorderSections: (courseId, sectionIds) =>
      request("/api/courses/sections/reorder/", {
        method: "POST",
        body: { course_id: courseId, section_ids: sectionIds },
        auth: true,
      }),
    createLesson: (sectionId, payload) =>
      request(`/api/courses/sections/${sectionId}/lessons/`, { method: "POST", body: payload, auth: true }),
    updateLesson: (lessonId, payload) =>
      request(`/api/courses/lessons/${lessonId}/`, { method: "PATCH", body: payload, auth: true }),
    deleteLesson: (lessonId) =>
      request(`/api/courses/lessons/${lessonId}/`, { method: "DELETE", auth: true }),
    reorderLessons: (sectionId, lessonIds) =>
      request("/api/courses/lessons/reorder/", {
        method: "POST",
        body: { section_id: sectionId, lesson_ids: lessonIds },
        auth: true,
      }),
  };

  const enrollmentsApi = {
    enroll: (courseId) =>
      request("/api/enrollments/", { method: "POST", body: { course_id: courseId }, auth: true }),
    myLearning: (params) =>
      request(`/api/enrollments/my-learning/${buildQuery(params)}`, { method: "GET", auth: true }),
    getDetail: (enrollmentId) =>
      request(`/api/enrollments/${enrollmentId}/`, { method: "GET", auth: true }),
    getCurriculum: (enrollmentId) =>
      request(`/api/enrollments/${enrollmentId}/curriculum/`, { method: "GET", auth: true }),
    getLesson: (enrollmentId, lessonId) =>
      request(`/api/enrollments/${enrollmentId}/lessons/${lessonId}/`, { method: "GET", auth: true }),
    completeLesson: (enrollmentId, lessonId, completed) =>
      request(`/api/enrollments/${enrollmentId}/lessons/${lessonId}/complete/`, {
        method: "POST",
        body: { is_completed: completed !== false },
        auth: true,
      }),
    getProgress: (enrollmentId) =>
      request(`/api/enrollments/${enrollmentId}/progress/`, { method: "GET", auth: true }),
  };

  const paymentsApi = {
    createOrder: (courseId) =>
      request("/api/payments/create-order/", { method: "POST", body: { course_id: courseId }, auth: true }),
    verify: (payload) =>
      request("/api/payments/verify/", { method: "POST", body: payload, auth: true }),
    myPayments: () =>
      request("/api/payments/my-payments/", { method: "GET", auth: true }),
    reconcile: (paymentId) =>
      request(`/api/payments/${paymentId}/reconcile/`, { method: "POST", auth: true }),
    instructorEarnings: () =>
      request("/api/payments/instructor/earnings/", { method: "GET", auth: true }),
    adminOverview: () =>
      request("/api/payments/admin/overview/", { method: "GET", auth: true }),
  };

  global.SkilloraXAPI = {
    ApiError,
    configure,
    getBaseUrl: resolveBaseUrl,
    isCookieMode: () => config.useCookieAuth,
    setAuthHooks,
    request,
    escapeHtml,
    courses: coursesApi,
    enrollments: enrollmentsApi,
    payments: paymentsApi,
    get: (path, opts) => request(path, Object.assign({}, opts, { method: "GET" })),
    post: (path, body, opts) => request(path, Object.assign({}, opts, { method: "POST", body })),
    patch: (path, body, opts) => request(path, Object.assign({}, opts, { method: "PATCH", body })),
    delete: (path, opts) => request(path, Object.assign({}, opts, { method: "DELETE" })),
  };
})(window);
