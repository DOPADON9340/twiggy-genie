const BASE_URL = (
  import.meta.env.VITE_API_URL ||
  "http://127.0.0.1:8000"
).replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

function errorMessage(data, status) {
  const detail = data?.detail;

  if (Array.isArray(detail)) {
    return detail
      .map((item) => item.msg || "Invalid input")
      .join(", ");
  }

  if (typeof detail === "string") {
    return detail;
  }

  return (
    detail?.message ||
    data?.message ||
    `Request failed (${status})`
  );
}

export async function api(
  path,
  {
    token,
    method = "GET",
    body,
    signal,
  } = {}
) {
  const headers = {};

  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(
    `${BASE_URL}${path}`,
    {
      method,
      headers,
      signal,
      body:
        body === undefined
          ? undefined
          : JSON.stringify(body),
    }
  );

  const text = await response.text();

  let data;

  try {
    data = JSON.parse(text);
  } catch {
    data = {};
  }

  if (!response.ok) {
    throw new ApiError(
      errorMessage(data, response.status),
      response.status
    );
  }

  return data;
}

function extractToken(data) {
  return data.access_token || data.token || null;
}

export async function login(email, password) {
  const data = await api("/api/auth/login", {
    method: "POST",
    body: {
      email,
      password,
    },
  });

  const token = extractToken(data);

  if (!token) {
    throw new Error(
      "Login succeeded but no token was returned"
    );
  }

  return token;
}

function resolveSchema(schema, spec) {
  if (!schema) return {};

  if (schema.$ref) {
    const keys = schema.$ref
      .replace(/^#\//, "")
      .split("/");

    const resolved = keys.reduce(
      (current, key) => current?.[key],
      spec
    );

    return resolveSchema(resolved, spec);
  }

  if (schema.allOf) {
    return {
      ...schema,
      properties: Object.assign(
        {},
        ...schema.allOf.map(
          (item) =>
            resolveSchema(item, spec).properties || {}
        )
      ),
    };
  }

  return schema;
}

function selectFields(schema, values, spec) {
  const resolved = resolveSchema(schema, spec);

  if (!resolved.properties) {
    return values;
  }

  return Object.fromEntries(
    Object.keys(resolved.properties)
      .filter((key) => values[key] !== undefined)
      .map((key) => [
        key,
        values[key],
      ])
  );
}

export async function signup(form, profile) {
  // Match the actual FastAPI signup schema.
  // This supports flat or nested profile fields.

  const spec = await api("/openapi.json");

  const schema =
    spec.paths?.["/api/auth/signup"]?.post
      ?.requestBody?.content?.["application/json"]
      ?.schema;

  if (!schema) {
    throw new Error(
      "Signup endpoint could not be found"
    );
  }

  const values = {
    name: form.name,
    full_name: form.name,
    display_name: form.name,
    email: form.email,
    password: form.password,

    ...profile,

    profile,
  };

  const body = selectFields(
    schema,
    values,
    spec
  );

  const data = await api("/api/auth/signup", {
    method: "POST",
    body,
  });

  return (
    extractToken(data) ||
    await login(form.email, form.password)
  );
}

export async function demoLogin() {
  const data = await api("/api/eval/token", {
    method: "POST",

    body: {
      city: "Bengaluru",
      diet: "veg",
      allergens: [],
      budget: 500,
    },
  });

  return data.token;
}

export async function getProfile(token) {
  const data = await api("/api/profile", {
    token,
  });

  return data.profile || data;
}

export async function updateProfile(token, profile) {
  return api("/api/profile", {
    token,
    method: "PUT",
    body: profile,
  });
}

// ===========================================
// GENERIC AUTHENTICATED SSE STREAM
// ===========================================

export async function streamEvents(
  path,
  {
    token,
    method = "GET",
    body,
    signal,
    onEvent,
  }
) {
  const headers = {
    Accept: "text/event-stream",
    Authorization: `Bearer ${token}`,
  };

  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(
    `${BASE_URL}${path}`,
    {
      method,
      headers,
      signal,
      body:
        body === undefined
          ? undefined
          : JSON.stringify(body),
    }
  );

  if (!response.ok) {
    let data = {};

    try {
      data = await response.json();
    } catch {
      // Non-JSON error response.
    }

    throw new ApiError(
      errorMessage(data, response.status),
      response.status
    );
  }

  if (!response.body) {
    throw new Error("Streaming is unavailable");
  }

  const reader = response.body.getReader();

  const decoder = new TextDecoder();

  let buffer = "";

  function processBlock(block) {
    const data = block
      .split(/\r?\n/)
      .filter((line) => line.startsWith("data:"))
      .map((line) => line.slice(5).trimStart())
      .join("\n");

    if (data) {
      onEvent(JSON.parse(data));
    }
  }

  function drainBuffer() {
    let separator = /\r?\n\r?\n/.exec(buffer);

    while (separator) {
      const block = buffer.slice(
        0,
        separator.index
      );

      buffer = buffer.slice(
        separator.index + separator[0].length
      );

      processBlock(block);

      separator = /\r?\n\r?\n/.exec(buffer);
    }
  }

  try {
    while (true) {
      const { value, done } = await reader.read();

      if (done) break;

      buffer += decoder.decode(value, {
        stream: true,
      });

      drainBuffer();
    }

    buffer += decoder.decode();

    drainBuffer();

    if (buffer.trim()) {
      processBlock(buffer);
    }
  } finally {
    reader.releaseLock();
  }
}