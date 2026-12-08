const TOKEN_BODY = /^[A-Za-z0-9_-]{43}$/;

export type TokenKind = "send" | "phone";

const PREFIX: Record<TokenKind, string> = { send: "szp_", phone: "szr_" };

export function base64url(bytes: Uint8Array): string {
  let binary = "";
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function newToken(kind: TokenKind): string {
  return PREFIX[kind] + base64url(crypto.getRandomValues(new Uint8Array(32)));
}

export function newSubscriptionId(): string {
  return "sub_" + base64url(crypto.getRandomValues(new Uint8Array(16)));
}

export function tokenKind(token: string): TokenKind | null {
  for (const kind of ["send", "phone"] as const) {
    const prefix = PREFIX[kind];
    if (token.startsWith(prefix) && TOKEN_BODY.test(token.slice(prefix.length))) return kind;
  }
  return null;
}

export async function sha256Hex(value: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(value));
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function bearer(request: Request): string | null {
  const header = request.headers.get("Authorization") ?? "";
  const match = /^Bearer (\S+)$/.exec(header);
  return match?.[1] ?? null;
}
