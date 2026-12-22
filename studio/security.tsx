import React, { useEffect, useState } from "react";

const date = (seconds: number) => new Date(seconds * 1000).toLocaleString();

export function Security({ api, act, flows }) {
  const [data, setData] = useState(null),
    [secret, setSecret] = useState(""),
    [token, setToken] = useState(""),
    [permission, setPermission] = useState("viewer"),
    [alerts, setAlerts] = useState(false);
  const load = async () => setData(await api("security"));
  useEffect(() => {
    act(load);
  }, []);
  if (!data)
    return <article>Sign in under Settings to manage your sessions.</article>;
  function revoke(type, id) {
    if (
      !confirm(
        type === "sessions" ? "End this session now?" : "Revoke this API key?",
      )
    )
      return;
    act(async () => {
      await api("security/" + type + "/" + id, {}, "DELETE");
      if (type === "sessions" && id === data.current) {
        location.reload();
        return;
      }
      setToken("");
      await load();
    });
  }
  function submit(e) {
    e.preventDefault();
    const form = e.currentTarget,
      fields = Object.fromEntries(new FormData(form));
    act(async () => {
      if (form.name === "credentials") {
        setToken("");
        const result = await api("security/keys", {
          ...fields,
          days: Number(fields.days),
        });
        setToken(result.token);
        setPermission("viewer");
      } else {
        const action = data.mfa ? "disable" : secret ? "confirm" : "enroll";
        const result = await api("security/factor/" + action, fields);
        setSecret(result.secret || "");
      }
      form.reset();
      await load();
    });
  }
  const denied = data.audit.filter((a) => [401, 403, 429].includes(a.status));
  return (
    <>
      <article>
        <div className="row">
          <b>
            {data.actor} · {data.role}
          </b>
          <button onClick={() => act(load)}>Refresh</button>
        </div>
        <h3>Active sessions</h3>
        {data.sessions.map((s) => (
          <div className="row" key={s.id}>
            <b>
              {s.username} · {s.channel}
            </b>
            {s.id === data.current && <span>Current session</span>}
            <small>
              {s.source} · Expires {date(s.expires)}
            </small>
            <button onClick={() => revoke("sessions", s.id)}>
              End session
            </button>
          </div>
        ))}
      </article>
      <article>
        <h3>Two-step verification</h3>
        {data.actor.startsWith("@") ? (
          <p>Sign in with a named account to use an authenticator app.</p>
        ) : (
          <>
            <p>
              {data.mfa
                ? "Enabled. Use a fresh code to turn it off."
                : secret
                  ? "Enter this setup key in your authenticator app, then confirm with a six-digit code."
                  : "Enter your password to set up an authenticator app."}
            </p>
            {secret && <code>{secret}</code>}
            <form onSubmit={submit}>
              <input
                type="password"
                autoComplete="current-password"
                name="password"
                required
                placeholder="Current password"
              />
              {(secret || data.mfa) && (
                <input
                  name="code"
                  required
                  inputMode="numeric"
                  pattern="[0-9]{6}"
                  placeholder="Six-digit code"
                />
              )}
              <button>
                {data.mfa
                  ? "Disable verification"
                  : secret
                    ? "Confirm code"
                    : "Set up authenticator"}
              </button>
              {secret && (
                <button type="button" onClick={() => setSecret("")}>
                  Cancel
                </button>
              )}
            </form>
          </>
        )}
      </article>
      {data.role === "admin" && (
        <>
          <article>
            <h3>API keys</h3>
            <form name="credentials" onSubmit={submit}>
              <input
                name="label"
                placeholder="Key name"
                maxLength={64}
                required
              />
              <select
                aria-label="Permission"
                name="permission"
                value={permission}
                onChange={(e) => setPermission(e.target.value)}
              >
                <option value="viewer">Read operational data</option>
                <option value="runner">Run one workflow</option>
              </select>
              {permission === "runner" && (
                <select aria-label="Workflow" name="workflow_id" required>
                  <option value="">Choose workflow</option>
                  {flows.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name} · {w.id.slice(0, 6)}
                    </option>
                  ))}
                </select>
              )}
              <label>
                Days{" "}
                <input
                  type="number"
                  min={1}
                  max={90}
                  required
                  name="days"
                  defaultValue={30}
                />
              </label>
              <button>Create key</button>
            </form>
            {token && (
              <div className="row">
                <b>Copy this key now. It cannot be shown again.</b>
                <input
                  readOnly
                  aria-label="New API key"
                  value={token}
                  onFocus={(e) => e.target.select()}
                />
                <button onClick={() => setToken("")}>Dismiss</button>
              </div>
            )}
            {data.keys.map((k) => (
              <div className="row" key={k.id}>
                <b>{k.label}</b>
                {k.permission} {k.workflow_id?.slice(0, 8)}
                <small>
                  {k.expires * 1000 > Date.now() ? "Expires" : "Expired"}{" "}
                  {date(k.expires)}
                </small>
                <button onClick={() => revoke("keys", k.id)}>Revoke</button>
              </div>
            ))}
          </article>
          <article>
            <div className="row">
              <h3>Recent activity</h3>
              <button aria-pressed={alerts} onClick={() => setAlerts(!alerts)}>
                {alerts
                  ? "Show all"
                  : "Denied requests (" + denied.length + ")"}
              </button>
            </div>
            {(alerts ? denied : data.audit).map((a) => (
              <div key={a.id} className="row">
                <b>{a.actor}</b>
                <code>{a.action}</code>
                <span>{a.target}</span>
                <small>{date(a.created)}</small>
                <strong>{a.status}</strong>
              </div>
            ))}
          </article>
        </>
      )}
    </>
  );
}
