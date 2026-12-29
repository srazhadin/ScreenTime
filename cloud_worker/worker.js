const ID_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";

function jsonResponse(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}

function nowSec() {
  return Math.floor(Date.now() / 1000);
}

function normId(val) {
  return String(val || "").trim().toUpperCase().slice(0, 24);
}

function cleanStr(val, maxLen) {
  return String(val ?? "").trim().slice(0, maxLen);
}

function safeInt(val, min = 0, max = 86400 * 14) {
  const n = Number(val);
  if (!Number.isFinite(n)) return min;
  return Math.max(min, Math.min(max, Math.round(n)));
}

function randomChars(len) {
  const bytes = new Uint8Array(len);
  crypto.getRandomValues(bytes);
  let out = "";
  for (let i = 0; i < len; i++) {
    out += ID_ALPHABET[bytes[i] % ID_ALPHABET.length];
  }
  return out;
}

function generateFriendId() {
  return `ST-${randomChars(4)}-${randomChars(4)}`;
}

function generateSecretToken() {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

async function sha256Bytes(text) {
  const data = new TextEncoder().encode(String(text || ""));
  const buf = await crypto.subtle.digest("SHA-256", data);
  return new Uint8Array(buf);
}

function bytesToHex(bytes) {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function hexToBytes(hex) {
  const clean = String(hex || "").trim();
  if (clean.length % 2 !== 0 || clean.length === 0) return new Uint8Array(0);
  const out = new Uint8Array(clean.length / 2);
  for (let i = 0; i < out.length; i++) {
    out[i] = parseInt(clean.slice(i * 2, i * 2 + 2), 16) || 0;
  }
  return out;
}

async function verifyToken(token, expectedHex) {
  if (!token || !expectedHex) return false;
  const actualBytes = await sha256Bytes(token);
  const expectedBytes = hexToBytes(expectedHex);
  if (actualBytes.byteLength !== expectedBytes.byteLength) return false;
  return crypto.subtle.timingSafeEqual(actualBytes, expectedBytes);
}

function orderedPair(a, b) {
  return a < b ? [a, b] : [b, a];
}

function safeJsonArray(raw, maxItems = 12) {
  try {
    const parsed = typeof raw === "string" ? JSON.parse(raw) : raw;
    if (!Array.isArray(parsed)) return "[]";
    return JSON.stringify(parsed.slice(0, maxItems));
  } catch {
    return "[]";
  }
}

function parseJsonArray(raw) {
  try {
    const parsed = JSON.parse(raw || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

async function verifyAdminKey(request, env) {
  const provided = request.headers.get("X-Admin-Key") || "";
  const expected = env.RELEASE_ADMIN_KEY || "";
  if (!provided || !expected) return false;
  const a = await sha256Bytes(provided);
  const b = await sha256Bytes(expected);
  return crypto.subtle.timingSafeEqual(a, b);
}

async function authenticate(request, env) {
  const friendId = normId(request.headers.get("X-Friend-Id"));
  const authHeader = request.headers.get("Authorization") || "";
  const token = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
  if (!friendId || !token) return null;

  const user = await env.DB.prepare(
    "SELECT * FROM users WHERE friend_id = ?"
  ).bind(friendId).first();
  if (!user) return null;

  const valid = await verifyToken(token, user.token_hash);
  if (!valid) return null;
  return user;
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const path = url.pathname;
    const method = request.method.toUpperCase();

    try {
      if (method === "GET" && path === "/api/health") {
        const ts = nowSec();
        return jsonResponse({ status: "ok", service: "screentime-friends", ts });
      }

      if (method === "GET" && path === "/api/releases/latest") {
        const rel = await env.DB.prepare(
          "SELECT version, notes, filename, size_bytes, sha256, chunk_count, is_mandatory, published_at FROM app_releases ORDER BY published_at DESC LIMIT 1"
        ).first();
        if (!rel) {
          return jsonResponse({ status: "none", release: null });
        }
        return jsonResponse({
          status: "ok",
          release: {
            version: rel.version,
            notes: rel.notes,
            filename: rel.filename,
            size_bytes: Number(rel.size_bytes),
            sha256: rel.sha256,
            is_mandatory: Boolean(rel.is_mandatory),
            published_at: Number(rel.published_at),
            download_url: `${url.origin}/api/releases/download/${encodeURIComponent(rel.version)}`,
          },
        });
      }

      if (method === "GET" && path.startsWith("/api/releases/download/")) {
        const ver = decodeURIComponent(path.slice("/api/releases/download/".length)).trim();
        if (!ver) return jsonResponse({ error: "invalid_version" }, 400);

        const rel = await env.DB.prepare(
          "SELECT version, filename, size_bytes, sha256, chunk_count FROM app_releases WHERE version = ?"
        ).bind(ver).first();
        if (!rel || !env.RELEASES_KV) {
          return jsonResponse({ error: "release_not_found" }, 404);
        }

        const chunkCount = Number(rel.chunk_count || 0);
        const stream = new ReadableStream({
          async start(controller) {
            try {
              for (let i = 0; i < chunkCount; i++) {
                const buf = await env.RELEASES_KV.get(`release:${ver}:chunk:${i}`, "arrayBuffer");
                if (!buf) {
                  controller.error(new Error(`Missing chunk ${i} for ${ver}`));
                  return;
                }
                controller.enqueue(new Uint8Array(buf));
              }
              controller.close();
            } catch (e) {
              controller.error(e);
            }
          },
        });

        return new Response(stream, {
          status: 200,
          headers: {
            "Content-Type": "application/octet-stream",
            "Content-Length": String(rel.size_bytes),
            "Content-Disposition": `attachment; filename="${rel.filename}"`,
            "X-Release-Sha256": rel.sha256,
            "Cache-Control": "public, max-age=3600",
          },
        });
      }

      if (method === "PUT" && path.startsWith("/api/admin/releases/")) {
        if (!(await verifyAdminKey(request, env))) {
          return jsonResponse({ error: "unauthorized_admin" }, 401);
        }
        // /api/admin/releases/:version/chunk/:index
        const rest = path.slice("/api/admin/releases/".length).split("/");
        if (rest.length !== 3 || rest[1] !== "chunk") {
          return jsonResponse({ error: "invalid_admin_path" }, 400);
        }
        const ver = decodeURIComponent(rest[0]).trim();
        const idx = Number(rest[2]);
        if (!ver || !Number.isInteger(idx) || idx < 0 || idx > 64) {
          return jsonResponse({ error: "invalid_chunk_params" }, 400);
        }
        const buf = await request.arrayBuffer();
        if (buf.byteLength === 0 || buf.byteLength > 10 * 1024 * 1024) {
          return jsonResponse({ error: "invalid_chunk_size" }, 400);
        }
        await env.RELEASES_KV.put(`release:${ver}:chunk:${idx}`, buf);
        return jsonResponse({ status: "ok", version: ver, chunk: idx, bytes: buf.byteLength });
      }

      if (method === "POST" && path === "/api/admin/releases/publish") {
        if (!(await verifyAdminKey(request, env))) {
          return jsonResponse({ error: "unauthorized_admin" }, 401);
        }
        const body = await request.json();
        const ver = cleanStr(body.version, 24);
        const notes = cleanStr(body.notes || "", 2000);
        const filename = cleanStr(body.filename, 128);
        const sizeBytes = safeInt(body.size_bytes, 1, 500 * 1024 * 1024);
        const sha256 = cleanStr(body.sha256, 64).toLowerCase();
        const chunkCount = safeInt(body.chunk_count, 1, 64);
        const isMandatory = body.is_mandatory ? 1 : 0;
        if (!ver || !filename || sha256.length !== 64) {
          return jsonResponse({ error: "invalid_release_metadata" }, 400);
        }

        const ts = nowSec();
        await env.DB.prepare(
          `INSERT INTO app_releases (version, notes, filename, size_bytes, sha256, chunk_count, is_mandatory, published_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(version) DO UPDATE SET
             notes = excluded.notes,
             filename = excluded.filename,
             size_bytes = excluded.size_bytes,
             sha256 = excluded.sha256,
             chunk_count = excluded.chunk_count,
             is_mandatory = excluded.is_mandatory,
             published_at = excluded.published_at`
        ).bind(ver, notes, filename, sizeBytes, sha256, chunkCount, isMandatory, ts).run();

        return jsonResponse({ status: "ok", version: ver, published_at: ts });
      }

      if (method === "POST" && path === "/api/register") {
        let body = {};
        try {
          body = await request.json();
        } catch {
          body = {};
        }
        const displayName = cleanStr(body.display_name || "Пользователь", 32) || "Пользователь";
        const avatar = cleanStr(body.avatar || "🚀", 8) || "🚀";
        const ts = nowSec();

        let friendId = "";
        for (let attempt = 0; attempt < 6; attempt++) {
          const candidate = generateFriendId();
          const exists = await env.DB.prepare(
            "SELECT friend_id FROM users WHERE friend_id = ?"
          ).bind(candidate).first();
          if (!exists) {
            friendId = candidate;
            break;
          }
        }
        if (!friendId) {
          return jsonResponse({ error: "id_generation_failed" }, 500);
        }

        const secretToken = generateSecretToken();
        const tokenHash = bytesToHex(await sha256Bytes(secretToken));

        await env.DB.prepare(
          `INSERT INTO users (friend_id, token_hash, display_name, avatar, status_text, show_live_app, invisible_mode, created_at, last_seen_at)
           VALUES (?, ?, ?, ?, '', 1, 0, ?, ?)`
        ).bind(friendId, tokenHash, displayName, avatar, ts, ts).run();

        await env.DB.prepare(
          `INSERT OR IGNORE INTO snapshots (friend_id, updated_at) VALUES (?, ?)`
        ).bind(friendId, ts).run();

        return jsonResponse({
          status: "ok",
          friend_id: friendId,
          secret_token: secretToken,
          display_name: displayName,
          avatar,
        }, 201);
      }

      const user = await authenticate(request, env);
      if (!user) {
        return jsonResponse({ error: "unauthorized" }, 401);
      }

      if (method === "POST" && path === "/api/profile") {
        const body = await request.json();
        const displayName = cleanStr(body.display_name || user.display_name, 32) || user.display_name;
        const avatar = cleanStr(body.avatar || user.avatar, 8) || user.avatar;
        const statusText = cleanStr(body.status_text ?? user.status_text, 60);
        const showLiveApp = body.show_live_app === undefined ? user.show_live_app : (body.show_live_app ? 1 : 0);
        const invisibleMode = body.invisible_mode === undefined ? user.invisible_mode : (body.invisible_mode ? 1 : 0);

        await env.DB.prepare(
          `UPDATE users
           SET display_name = ?, avatar = ?, status_text = ?, show_live_app = ?, invisible_mode = ?, last_seen_at = ?
           WHERE friend_id = ?`
        ).bind(displayName, avatar, statusText, showLiveApp, invisibleMode, nowSec(), user.friend_id).run();

        return jsonResponse({
          status: "ok",
          profile: {
            friend_id: user.friend_id,
            display_name: displayName,
            avatar,
            status_text: statusText,
            show_live_app: Boolean(showLiveApp),
            invisible_mode: Boolean(invisibleMode),
          },
        });
      }

      if (method === "POST" && path === "/api/snapshot") {
        const rawText = await request.text();
        if (rawText.length > 32768) {
          return jsonResponse({ error: "payload_too_large" }, 413);
        }
        const body = JSON.parse(rawText || "{}");
        const ts = nowSec();
        const todayDate = cleanStr(body.today_date, 16);
        const todayTotal = safeInt(body.today_total_seconds, 0, 86400);
        const weekTotal = safeInt(body.week_total_seconds, 0, 86400 * 8);
        const focusScore = safeInt(body.focus_score, 0, 100);
        const streakDays = safeInt(body.streak_days, 0, 3650);
        const liveStatus = cleanStr(body.live_status || "active", 20);
        const liveAppName = cleanStr(body.live_app_name || "", 48);
        const topAppsJson = safeJsonArray(body.top_apps, 10);
        const topSitesJson = safeJsonArray(body.top_sites, 8);
        const categoriesJson = safeJsonArray(body.categories, 10);
        const weekDaysJson = safeJsonArray(body.week_days, 7);

        await env.DB.prepare(
          `INSERT INTO snapshots (
            friend_id, today_date, today_total_seconds, week_total_seconds,
            focus_score, streak_days, live_status, live_app_name,
            top_apps_json, top_sites_json, categories_json, week_days_json, updated_at
          ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
          ON CONFLICT(friend_id) DO UPDATE SET
            today_date = excluded.today_date,
            today_total_seconds = excluded.today_total_seconds,
            week_total_seconds = excluded.week_total_seconds,
            focus_score = excluded.focus_score,
            streak_days = excluded.streak_days,
            live_status = excluded.live_status,
            live_app_name = excluded.live_app_name,
            top_apps_json = excluded.top_apps_json,
            top_sites_json = excluded.top_sites_json,
            categories_json = excluded.categories_json,
            week_days_json = excluded.week_days_json,
            updated_at = excluded.updated_at`
        ).bind(
          user.friend_id, todayDate, todayTotal, weekTotal,
          focusScore, streakDays, liveStatus, liveAppName,
          topAppsJson, topSitesJson, categoriesJson, weekDaysJson, ts
        ).run();

        await env.DB.prepare(
          "UPDATE users SET last_seen_at = ? WHERE friend_id = ?"
        ).bind(ts, user.friend_id).run();

        return jsonResponse({ status: "ok", updated_at: ts });
      }

      if (method === "POST" && path === "/api/friends/request") {
        const body = await request.json();
        const targetId = normId(body.target_id);
        if (!targetId || targetId === user.friend_id) {
          return jsonResponse({ error: "invalid_target_id" }, 400);
        }
        const targetUser = await env.DB.prepare(
          "SELECT friend_id, display_name, avatar FROM users WHERE friend_id = ?"
        ).bind(targetId).first();
        if (!targetUser) {
          return jsonResponse({ error: "user_not_found" }, 404);
        }

        const [ua, ub] = orderedPair(user.friend_id, targetId);
        const existing = await env.DB.prepare(
          "SELECT * FROM friendships WHERE user_a = ? AND user_b = ?"
        ).bind(ua, ub).first();
        const ts = nowSec();

        if (existing) {
          if (existing.status === "accepted") {
            return jsonResponse({ status: "already_friends" });
          }
          if (existing.requested_by !== user.friend_id) {
            await env.DB.prepare(
              "UPDATE friendships SET status = 'accepted', updated_at = ? WHERE user_a = ? AND user_b = ?"
            ).bind(ts, ua, ub).run();
            return jsonResponse({ status: "accepted", friend: targetUser });
          }
          return jsonResponse({ status: "already_pending" });
        }

        await env.DB.prepare(
          `INSERT INTO friendships (user_a, user_b, status, requested_by, created_at, updated_at)
           VALUES (?, ?, 'pending', ?, ?, ?)`
        ).bind(ua, ub, user.friend_id, ts, ts).run();

        return jsonResponse({ status: "pending", friend: targetUser });
      }

      if (method === "POST" && path === "/api/friends/respond") {
        const body = await request.json();
        const requesterId = normId(body.requester_id);
        const action = cleanStr(body.action, 16).toLowerCase();
        if (!requesterId || !["accept", "decline"].includes(action)) {
          return jsonResponse({ error: "invalid_params" }, 400);
        }
        const [ua, ub] = orderedPair(user.friend_id, requesterId);
        const existing = await env.DB.prepare(
          "SELECT * FROM friendships WHERE user_a = ? AND user_b = ? AND status = 'pending'"
        ).bind(ua, ub).first();

        if (!existing || existing.requested_by !== requesterId) {
          return jsonResponse({ error: "request_not_found" }, 404);
        }

        if (action === "accept") {
          await env.DB.prepare(
            "UPDATE friendships SET status = 'accepted', updated_at = ? WHERE user_a = ? AND user_b = ?"
          ).bind(nowSec(), ua, ub).run();
          return jsonResponse({ status: "accepted" });
        } else {
          await env.DB.prepare(
            "DELETE FROM friendships WHERE user_a = ? AND user_b = ?"
          ).bind(ua, ub).run();
          return jsonResponse({ status: "declined" });
        }
      }

      if (method === "POST" && path === "/api/friends/remove") {
        const body = await request.json();
        const targetId = normId(body.friend_id);
        if (!targetId) return jsonResponse({ error: "invalid_target_id" }, 400);
        const [ua, ub] = orderedPair(user.friend_id, targetId);
        await env.DB.prepare(
          "DELETE FROM friendships WHERE user_a = ? AND user_b = ?"
        ).bind(ua, ub).run();
        return jsonResponse({ status: "removed" });
      }

      if (method === "POST" && path === "/api/friends/nudge") {
        const body = await request.json();
        const toId = normId(body.to_id);
        const emoji = cleanStr(body.emoji || "👋", 8) || "👋";
        const message = cleanStr(body.message || "", 80);
        if (!toId || toId === user.friend_id) {
          return jsonResponse({ error: "invalid_target_id" }, 400);
        }
        const [ua, ub] = orderedPair(user.friend_id, toId);
        const fs = await env.DB.prepare(
          "SELECT status FROM friendships WHERE user_a = ? AND user_b = ?"
        ).bind(ua, ub).first();
        if (!fs || fs.status !== "accepted") {
          return jsonResponse({ error: "not_friends" }, 403);
        }

        const ts = nowSec();
        const recent = await env.DB.prepare(
          "SELECT created_at FROM nudges WHERE from_id = ? AND to_id = ? ORDER BY created_at DESC LIMIT 1"
        ).bind(user.friend_id, toId).first();
        if (recent && ts - Number(recent.created_at) < 60) {
          return jsonResponse({ error: "rate_limited", retry_after: 60 - (ts - Number(recent.created_at)) }, 429);
        }

        await env.DB.prepare(
          `INSERT INTO nudges (from_id, to_id, emoji, message, created_at, is_read)
           VALUES (?, ?, ?, ?, ?, 0)`
        ).bind(user.friend_id, toId, emoji, message, ts).run();

        return jsonResponse({ status: "sent", ts });
      }

      if (method === "GET" && path === "/api/friends/sync") {
        const ts = nowSec();
        const rels = await env.DB.prepare(
          "SELECT * FROM friendships WHERE user_a = ? OR user_b = ?"
        ).bind(user.friend_id, user.friend_id).all();

        const acceptedIds = [];
        const incomingIds = [];
        const outgoingIds = [];

        for (const r of rels.results || []) {
          const other = r.user_a === user.friend_id ? r.user_b : r.user_a;
          if (r.status === "accepted") {
            acceptedIds.push(other);
          } else if (r.status === "pending") {
            if (r.requested_by === user.friend_id) outgoingIds.push(other);
            else incomingIds.push(other);
          }
        }

        const friends = [];
        for (const fid of acceptedIds) {
          const row = await env.DB.prepare(
            `SELECT u.friend_id, u.display_name, u.avatar, u.status_text, u.show_live_app, u.invisible_mode, u.last_seen_at,
                    s.today_date, s.today_total_seconds, s.week_total_seconds, s.focus_score, s.streak_days,
                    s.live_status, s.live_app_name, s.top_apps_json, s.top_sites_json, s.categories_json, s.week_days_json, s.updated_at
             FROM users u
             LEFT JOIN snapshots s ON s.friend_id = u.friend_id
             WHERE u.friend_id = ?`
          ).bind(fid).first();
          if (!row) continue;

          const invisible = Boolean(row.invisible_mode);
          const isOnline = !invisible && (ts - Number(row.last_seen_at || 0)) <= 180;
          const liveStatus = invisible ? "offline" : (isOnline ? (row.live_status || "active") : "offline");
          const liveApp = (!invisible && row.show_live_app && isOnline) ? (row.live_app_name || "") : "";

          friends.push({
            friend_id: row.friend_id,
            display_name: row.display_name,
            avatar: row.avatar,
            status_text: invisible ? "" : (row.status_text || ""),
            is_online: isOnline,
            last_seen_at: Number(row.last_seen_at || 0),
            snapshot_updated_at: Number(row.updated_at || 0),
            today_date: row.today_date || "",
            today_total_seconds: Number(row.today_total_seconds || 0),
            week_total_seconds: Number(row.week_total_seconds || 0),
            focus_score: Number(row.focus_score || 0),
            streak_days: Number(row.streak_days || 0),
            live_status: liveStatus,
            live_app_name: liveApp,
            top_apps: parseJsonArray(row.top_apps_json),
            top_sites: parseJsonArray(row.top_sites_json),
            categories: parseJsonArray(row.categories_json),
            week_days: parseJsonArray(row.week_days_json),
          });
        }

        const fetchBasicUsers = async (ids) => {
          const out = [];
          for (const id of ids) {
            const u = await env.DB.prepare(
              "SELECT friend_id, display_name, avatar, status_text FROM users WHERE friend_id = ?"
            ).bind(id).first();
            if (u) out.push(u);
          }
          return out;
        };

        const incoming_requests = await fetchBasicUsers(incomingIds);
        const outgoing_requests = await fetchBasicUsers(outgoingIds);

        const unreadRes = await env.DB.prepare(
          `SELECT n.id, n.from_id, n.emoji, n.message, n.created_at, u.display_name, u.avatar
           FROM nudges n
           LEFT JOIN users u ON u.friend_id = n.from_id
           WHERE n.to_id = ? AND n.is_read = 0
           ORDER BY n.created_at ASC LIMIT 20`
        ).bind(user.friend_id).all();
        const nudges = unreadRes.results || [];
        if (nudges.length > 0) {
          await env.DB.prepare(
            "UPDATE nudges SET is_read = 1 WHERE to_id = ? AND is_read = 0"
          ).bind(user.friend_id).run();
        }

        return jsonResponse({
          status: "ok",
          server_ts: ts,
          profile: {
            friend_id: user.friend_id,
            display_name: user.display_name,
            avatar: user.avatar,
            status_text: user.status_text,
            show_live_app: Boolean(user.show_live_app),
            invisible_mode: Boolean(user.invisible_mode),
          },
          friends,
          incoming_requests,
          outgoing_requests,
          nudges,
        });
      }

      return jsonResponse({ error: "not_found" }, 404);
    } catch (err) {
      return jsonResponse({ error: "internal_error", detail: String(err?.message || err) }, 500);
    }
  },
};
