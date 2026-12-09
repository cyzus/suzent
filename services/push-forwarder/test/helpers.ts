import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import type { AlertKind, DeliveryResult, Provider } from "../src/providers";
import type { Subscription } from "../src/store";

/** Just enough of D1 to run the real SQL against SQLite. */
export function sqliteD1(): D1Database {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("../migrations/0001_subscriptions.sql", import.meta.url), "utf8"));
  const prepare = (sql: string) => {
    let params: unknown[] = [];
    const statement = {
      bind(...values: unknown[]) {
        params = values;
        return statement;
      },
      async first() {
        return (db.prepare(sql).get(...(params as never[])) as unknown) ?? null;
      },
      async run() {
        const result = db.prepare(sql).run(...(params as never[]));
        return { success: true, meta: { changes: Number(result.changes) } };
      },
    };
    return statement;
  };
  return { prepare } as unknown as D1Database;
}

export class FakeProvider implements Provider {
  result: DeliveryResult | Error = "delivered";
  sent: { subscription: Subscription; notificationId: string; kind: AlertKind }[] = [];

  async deliver(subscription: Subscription, notificationId: string, kind: AlertKind): Promise<DeliveryResult> {
    this.sent.push({ subscription, notificationId, kind });
    if (this.result instanceof Error) throw this.result;
    return this.result;
  }
}

export async function pem(key: CryptoKey): Promise<string> {
  const der = new Uint8Array(await crypto.subtle.exportKey("pkcs8", key));
  const body = Buffer.from(der).toString("base64").replace(/(.{64})/g, "$1\n");
  return `-----BEGIN PRIVATE KEY-----\n${body}\n-----END PRIVATE KEY-----\n`;
}

export function decodeSegment(segment: string): Record<string, unknown> {
  return JSON.parse(Buffer.from(segment, "base64url").toString("utf8"));
}
