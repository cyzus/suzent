export type Platform = "ios" | "android";
export type PushEnv = "sandbox" | "production";

export interface Subscription {
  id: string;
  platform: Platform;
  env: PushEnv;
  app: string;
  push_token: string;
}

export interface NewSubscription extends Subscription {
  send_hash: string;
  phone_hash: string;
}

export interface Limits {
  windowSeconds: number;
  perWindow: number;
  perDay: number;
}

export interface Store {
  create(subscription: NewSubscription, now: number): Promise<void>;
  bySendHash(hash: string): Promise<Subscription | null>;
  byPhoneHash(hash: string): Promise<Subscription | null>;
  /** Replaces the provider token when given and marks the subscription seen. */
  touch(id: string, now: number, pushToken?: string): Promise<void>;
  delete(id: string): Promise<boolean>;
  /** Counts one alert; false when it would go over a limit. */
  consume(id: string, now: number, limits: Limits): Promise<boolean>;
  deleteUnseenSince(cutoff: number): Promise<number>;
}

const COLUMNS = "id, platform, env, app, push_token";

export class D1Store implements Store {
  constructor(private readonly db: D1Database) {}

  async create(s: NewSubscription, now: number): Promise<void> {
    await this.db
      .prepare(
        `INSERT INTO subscriptions (id, send_hash, phone_hash, platform, env, app, push_token, created_at, seen_at)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
      )
      .bind(s.id, s.send_hash, s.phone_hash, s.platform, s.env, s.app, s.push_token, now, now)
      .run();
  }

  bySendHash(hash: string): Promise<Subscription | null> {
    return this.db.prepare(`SELECT ${COLUMNS} FROM subscriptions WHERE send_hash = ?`).bind(hash).first<Subscription>();
  }

  byPhoneHash(hash: string): Promise<Subscription | null> {
    return this.db.prepare(`SELECT ${COLUMNS} FROM subscriptions WHERE phone_hash = ?`).bind(hash).first<Subscription>();
  }

  async touch(id: string, now: number, pushToken?: string): Promise<void> {
    await this.db
      .prepare("UPDATE subscriptions SET seen_at = ?, push_token = COALESCE(?, push_token) WHERE id = ?")
      .bind(now, pushToken ?? null, id)
      .run();
  }

  async delete(id: string): Promise<boolean> {
    const result = await this.db.prepare("DELETE FROM subscriptions WHERE id = ?").bind(id).run();
    return result.meta.changes > 0;
  }

  async consume(id: string, now: number, limits: Limits): Promise<boolean> {
    const day = Math.floor(now / 86400);
    const windowStart = now - (now % limits.windowSeconds);
    const row = await this.db
      .prepare(
        `UPDATE subscriptions SET
           window_count = CASE WHEN window_start = ?2 THEN window_count + 1 ELSE 1 END,
           window_start = ?2,
           day_count = CASE WHEN day = ?3 THEN day_count + 1 ELSE 1 END,
           day = ?3
         WHERE id = ?1
           AND (window_start != ?2 OR window_count < ?4)
           AND (day != ?3 OR day_count < ?5)
         RETURNING id`,
      )
      .bind(id, windowStart, day, limits.perWindow, limits.perDay)
      .first();
    return row !== null;
  }

  async deleteUnseenSince(cutoff: number): Promise<number> {
    const result = await this.db.prepare("DELETE FROM subscriptions WHERE seen_at < ?").bind(cutoff).run();
    return result.meta.changes;
  }
}
