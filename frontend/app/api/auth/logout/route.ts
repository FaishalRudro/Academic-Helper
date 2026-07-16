import { NextRequest, NextResponse } from "next/server";
import { AUTH_COOKIE_NAME } from "@/app/api/auth/login/route";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const API_PREFIX = "/api/v1";

function getBackendBaseUrl() {
  const value = process.env.BACKEND_API_BASE_URL?.trim();
  if (!value) return null;
  const normalized = value.replace(/\/+$/, "");
  return normalized.endsWith(API_PREFIX) ? normalized : `${normalized}${API_PREFIX}`;
}

export async function POST(request: NextRequest) {
  const token = request.cookies.get(AUTH_COOKIE_NAME)?.value;
  const backendBaseUrl = getBackendBaseUrl();

  if (token && backendBaseUrl) {
    // Best-effort: blacklist the token server-side (Redis) so it can't be
    // replayed even if it leaked before logout. Ignore failures — clearing
    // the cookie below is what actually ends the browser's session.
    try {
      await fetch(`${backendBaseUrl}/auth/logout`, {
        method: "POST",
        headers: { authorization: `Bearer ${token}` },
        cache: "no-store",
      });
    } catch {
      // ignored
    }
  }

  const response = NextResponse.json({ detail: "Logged out successfully." });
  response.cookies.delete(AUTH_COOKIE_NAME);
  return response;
}
