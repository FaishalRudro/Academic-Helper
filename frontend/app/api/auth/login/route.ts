import { NextRequest, NextResponse } from "next/server";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const API_PREFIX = "/api/v1";
export const AUTH_COOKIE_NAME = "access_token";

function getBackendBaseUrl() {
  const value = process.env.BACKEND_API_BASE_URL?.trim();

  if (!value) {
    throw new Error("BACKEND_API_BASE_URL is not configured in .env.local.");
  }

  const normalized = value.replace(/\/+$/, "");

  return normalized.endsWith(API_PREFIX) ? normalized : `${normalized}${API_PREFIX}`;
}

// Login happens entirely server-side: the browser never sees the JWT in a
// response body it can read from JS. The token is set as an httpOnly cookie
// here and forwarded to the real backend by the [...path] proxy on later
// requests, closing off the XSS-via-localStorage exposure that existed when
// the token was persisted client-side.
export async function POST(request: NextRequest) {
  let body: unknown;

  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ detail: "Invalid request body." }, { status: 400 });
  }

  let backendBaseUrl: string;

  try {
    backendBaseUrl = getBackendBaseUrl();
  } catch (error) {
    const message = error instanceof Error ? error.message : "Proxy configuration error.";
    return NextResponse.json({ detail: message }, { status: 500 });
  }

  let backendResponse: Response;

  try {
    backendResponse = await fetch(`${backendBaseUrl}/auth/login`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    return NextResponse.json({ detail: "Backend server is unreachable." }, { status: 502 });
  }

  const payload = await backendResponse.json().catch(() => null);

  if (!backendResponse.ok || !payload?.access_token) {
    return NextResponse.json(payload ?? { detail: "Login failed." }, { status: backendResponse.status || 400 });
  }

  const response = NextResponse.json({ token_type: payload.token_type, user: payload.user });
  response.cookies.set(AUTH_COOKIE_NAME, payload.access_token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    // Mirrors the backend's ACCESS_TOKEN_EXPIRE_MINUTES (24h) default; the
    // JWT's own `exp` claim is still what the backend actually enforces.
    maxAge: 60 * 60 * 24,
  });
  return response;
}
