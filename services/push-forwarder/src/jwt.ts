import { base64url } from "./tokens";

export type SigningAlgorithm = "ES256" | "RS256";

function pemBody(pem: string): Uint8Array {
  const body = pem.replace(/-----(BEGIN|END) [A-Z ]+-----/g, "").replace(/\s+/g, "");
  return Uint8Array.from(atob(body), (c) => c.charCodeAt(0));
}

export function importPrivateKey(pem: string, alg: SigningAlgorithm): Promise<CryptoKey> {
  const params =
    alg === "ES256"
      ? { name: "ECDSA", namedCurve: "P-256" }
      : { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" };
  return crypto.subtle.importKey("pkcs8", pemBody(pem), params, false, ["sign"]);
}

const encodeJson = (value: unknown) => base64url(new TextEncoder().encode(JSON.stringify(value)));

/** ES256 signatures from WebCrypto are already the raw r||s form JWS expects. */
export async function signJwt(
  header: Record<string, string>,
  claims: Record<string, unknown>,
  key: CryptoKey,
  alg: SigningAlgorithm,
): Promise<string> {
  const input = `${encodeJson({ ...header, alg, typ: "JWT" })}.${encodeJson(claims)}`;
  const params = alg === "ES256" ? { name: "ECDSA", hash: "SHA-256" } : { name: "RSASSA-PKCS1-v1_5" };
  const signature = await crypto.subtle.sign(params, key, new TextEncoder().encode(input));
  return `${input}.${base64url(new Uint8Array(signature))}`;
}
