import React, { useState, useEffect } from "react";
import { ReactFlow, Background, Position } from "@xyflow/react";
export const providers = [
  "github",
  "gitlab",
  "jira",
  "s3",
  "drive",
  "postgres",
  "mysql",
  "mongodb",
  "telegram",
  "email",
  "openai",
  "claude",
  "ollama",
];
export const extras = Object.fromEntries(
  providers.map((p) => [
    p,
    {
      credential: p,
      ...(["email", "telegram"].includes(p)
        ? { text: "Completed", subject: "Workflow update" }
        : {}),
      ...(["openai", "claude", "ollama"].includes(p)
        ? { prompt: "Summarise the request" }
        : {}),
    },
  ]),
);
export function Graph({ run }) {
  const states = Object.fromEntries(
    run.tasks.map((t) => [t.node_id, t.status]),
  );
  return (
    <div className="graph">
      <ReactFlow
        key={run.id}
        fitView
        nodesDraggable={false}
        nodesConnectable={false}
        nodes={run.definition.nodes.map((n, i) => ({
          id: n.id,
          sourcePosition: Position.Right,
          targetPosition: Position.Left,
          position: n.position || { x: i * 210, y: 0 },
          data: {
            label: (
              <>
                <b>{n.id}</b>
                <div className={states[n.id]}>{states[n.id]}</div>
              </>
            ),
          },
        }))}
        edges={run.definition.edges.map((e, i) => ({
          ...e,
          id: String(i),
          label: e.condition == null ? "" : String(e.condition),
          animated: states[e.target] === "running",
        }))}
      >
        <Background />
      </ReactFlow>
    </div>
  );
}
export function Library({ api, act, edit, flows, notify, input }) {
  const [catalog, set] = useState([]),
    [crons, schedule] = useState([]),
    [versions, V] = useState([]),
    [ref, I] = useState(""),
    [zone, Z] = useState("Europe/Lisbon"),
    [expr, X] = useState("0 9 * * 1-5");
  async function load() {
    set(await api("catalog"));
    schedule(await api("crons"));
  }
  useEffect(() => {
    act(load);
  }, []);
  useEffect(() => {
    V([]);
    if (ref) act(async () => V(await api("workflows/" + ref + "/versions")));
  }, [ref]);
  const compare = versions.slice(0, 2).reverse();
  return (
    <>
      <article>
        <h3>Shared templates</h3>
        {!catalog.length && (
          <p>
            Open a workflow in Builder and choose Share template to add a copy
            here.
          </p>
        )}
        {catalog.map((t) => (
          <div key={t.id} className="row">
            <b>{t.definition.name}</b>
            {t.definition.nodes.length} steps
            <button onClick={() => edit(t.definition)}>Use template</button>
            <button
              onClick={() =>
                act(async () => {
                  if (confirm("Remove shared copy?")) {
                    await api("catalog/" + t.id, {}, "DELETE");
                    await load();
                  }
                })
              }
            >
              Remove
            </button>
          </div>
        ))}
      </article>
      <article>
        <h3>Schedules and versions</h3>
        <select value={ref} onChange={(e) => I(e.target.value)}>
          <option value="">Select workflow</option>
          {flows.map((w) => (
            <option key={w.id} value={w.id}>
              {w.name} · {w.id.slice(0, 6)}
            </option>
          ))}
        </select>
        {ref && (
          <>
            <div className="row">
              <label>
                Cron <input value={expr} onChange={(e) => X(e.target.value)} />
              </label>
              <label>
                Time zone{" "}
                <input value={zone} onChange={(e) => Z(e.target.value)} />
              </label>
              {["Save schedule", "Disable cron"].map((x, i) => (
                <button
                  key={x}
                  onClick={() =>
                    act(async () => {
                      await api(
                        "workflows/" +
                          ref +
                          "/cron?" +
                          new URLSearchParams({
                            expression: i ? "" : expr,
                            zone,
                          }),
                        { input: JSON.parse(input) },
                        "PUT",
                      );
                      await load();
                      notify(i ? "Cron disabled" : "Schedule saved");
                    })
                  }
                >
                  {x}
                </button>
              ))}
            </div>
            <p>
              Scheduled input <code>{input}</code> · Edit in Workflows.
            </p>
            {crons
              .filter((c) => c.workflow_id === ref)
              .map((c) => (
                <p key={ref}>
                  {c.expression} · {c.zone} · Next run{" "}
                  {new Date(c.due * 1000).toLocaleString()}
                </p>
              ))}
            <h3>Recent revisions</h3>
            <div className="compare">
              {compare.map((v) => (
                <div key={v.version}>
                  <b>Version {v.version}</b>
                  <button onClick={() => edit(v.definition, ref)}>
                    Open revision
                  </button>
                  <pre>{JSON.stringify(v.definition, null, 2)}</pre>
                </div>
              ))}
            </div>
            {versions.slice(2).map((v) => (
              <button key={v.version} onClick={() => edit(v.definition, ref)}>
                Open v{v.version}
              </button>
            ))}
          </>
        )}
      </article>
    </>
  );
}
export function Access({ act, api, flows, notify }) {
  const [users, U] = useState([]),
    [vault, V] = useState([]);
  async function load() {
    U(await api("accounts"));
    V(await api("vault"));
  }
  function submit(path, method = "PUT") {
    return (e) => {
      e.preventDefault();
      const form = e.currentTarget,
        fields: any = Object.fromEntries(new FormData(form));
      act(async () => {
        if (path === "vault") fields.value = JSON.parse(fields.value);
        if (
          path === "accounts" &&
          !confirm(
            "Save account? Resetting an existing account ends its sessions and removes its authenticator.",
          )
        )
          return;
        await api(path, fields, method);
        form.reset();
        if (path === "browser/login") {
          location.reload();
          return;
        }
        await load();
        notify("Saved");
      });
    };
  }
  return (
    <>
      <article>
        <h3>Sign in</h3>
        <form onSubmit={submit("browser/login", "POST")}>
          <input name="username" placeholder="Username" required />
          <input
            name="password"
            type="password"
            placeholder="Password"
            required
          />
          <input
            name="code"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            placeholder="Authenticator code (if enabled)"
          />
          <button>Sign in</button>
        </form>
        <button
          onClick={() => {
            act(async () => {
              await api("browser/logout", {});
              location.reload();
            });
          }}
        >
          Sign out
        </button>
      </article>
      <article>
        <h3>Administration</h3>
        <button onClick={() => act(load)}>List accounts and credentials</button>
        {users.map((u) => (
          <div className="row" key={u.username}>
            <b>{u.username}</b>
            {u.access_role}
            <button
              onClick={() =>
                act(async () => {
                  if (confirm("Revoke account?")) {
                    await api("accounts/" + u.username, {}, "DELETE");
                    await load();
                  }
                })
              }
            >
              Revoke
            </button>
          </div>
        ))}
        <form onSubmit={submit("accounts")}>
          <input name="username" required placeholder="Account name" />
          <input
            type="password"
            name="password"
            minLength={12}
            placeholder="12+ characters"
            required
          />
          <select name="role">
            <option>viewer</option>
            <option>editor</option>
            <option>admin</option>
          </select>
          <button>Create or reset account</button>
        </form>
        <h3>Encrypted credentials</h3>
        {vault.map((v) => (
          <div className="row" key={v.alias}>
            <b>{v.alias}</b>
            {v.provider} · {v.scope.slice(0, 8)}
            <button
              onClick={() =>
                act(async () => {
                  if (confirm("Delete credential?")) {
                    await api("vault/" + v.alias, {}, "DELETE");
                    await load();
                  }
                })
              }
            >
              Delete
            </button>
          </div>
        ))}
        <form onSubmit={submit("vault")}>
          <input name="alias" placeholder="Credential alias" required />
          <select name="provider">
            {[...providers, "webhook"].map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
          <select name="scope" required>
            <option value="">Choose workflow</option>
            {flows.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name} · {w.id.slice(0, 6)}
              </option>
            ))}
          </select>
          <input
            name="value"
            type="password"
            required
            placeholder="Credential JSON"
          />
          <button>Save or replace credential</button>
        </form>
      </article>
    </>
  );
}
export function Analytics({ runs }) {
  const completed = runs.filter(
    (r) => r.status === "succeeded" || r.status === "failed",
  );
  const groups = [...new Set<string>(completed.map((x) => x.workflow_id))];
  return (
    <article>
      <h3>Performance by workflow</h3>
      <p>
        Latest 100 executions. Slow runs exceed three times the median completed
        duration for the same workflow, with at least five samples.
      </p>
      {groups.map((id) => {
        const group = completed.filter((x) => x.workflow_id === id),
          times = group.map((x) => x.last - x.created).sort((a, b) => a - b),
          mid = times[Math.floor(times.length / 2)];
        return (
          <div key={id} className="row">
            <b>{group[0].name}</b>
            {times.length} completed ·{" "}
            {group.filter((r) => r.status === "failed").length} failed · median{" "}
            {mid.toFixed(2)} s ·{" "}
            {times.length >= 5
              ? times.filter((t) => t > mid * 3).length + " slow"
              : "Collecting samples"}
          </div>
        );
      })}
    </article>
  );
}
