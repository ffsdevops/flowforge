import { extras, Graph, Access, Library, Analytics } from "./workspace";
import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  ReactFlow,
  Background,
  Controls,
  applyNodeChanges,
  applyEdgeChanges,
  addEdge,
  MarkerType,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import "./theme.css";
import {
  Workflow,
  LayoutDashboard,
  Activity,
  Server,
  Layers,
  Settings,
  Plus,
  Play,
  Save,
  GitBranch,
  ArrowUpRight,
  FlaskConical,
  ScrollText,
  BookOpen,
  ChartColumn,
} from "lucide-react";
const menu = [
  ["Overview", LayoutDashboard],
  ["Workflows", Layers],
  ["Builder", Workflow],
  ["Executions", Activity],
  ["Infrastructure", Server],
  ["Chaos lab", FlaskConical],
  ["Settings", Settings],
  ["Library", BookOpen],
  ["Analytics", ChartColumn],
  ["Event log", ScrollText],
] as const;
const configs = {
  trigger: {},
  approval: {},
  condition: { key: "approved", equals: true },
  transform: { value: "Processed" },
  delay: { seconds: 2 },
  http_request: { url: "https://example.com", method: "GET" },
  slack: { text: "Workflow completed" },
  discord: { text: "Workflow completed" },
  csv: { key: "csv" },
  json: { source: "http_request_1" },
  xml: { key: "xml" },
  excel: { key: "rows" },
  ...extras,
  flaky: {},
  fail: {},
};
function template(human = true) {
  return {
    name: human ? "Purchase review" : "Automatic routing",
    nodes: [
      { id: "order", type: "trigger" },
      {
        id: "review",
        type: human ? "approval" : "condition",
        config: human ? {} : configs.condition,
      },
      { id: "accept", type: "transform", config: { value: "Accepted" } },
      { id: "decline", type: "transform", config: { value: "Declined" } },
    ],
    edges: [
      { source: "order", target: "review" },
      { source: "review", target: "accept", condition: true },
      { source: "review", target: "decline", condition: false },
    ],
  };
}
const fmt = (t) => new Date(t * 1000).toLocaleString("en-GB");
function App() {
  const [eventRows, setEvents] = useState<any[]>([]),
    [query, setQuery] = useState(""),
    [kind, setKind] = useState(""),
    [connector, search] = useState("");
  const [page, go] = useState(0),
    [key, setKey] = useState(sessionStorage.ff || "local-development-only"),
    [data, D] = useState<any>({
      runs: [],
      workers: [],
      queues: {},
      latency: [],
      schedules: [],
    }),
    [live, L] = useState(false),
    [flows, F] = useState<any[]>([]),
    [detail, R] = useState<any>(),
    [nodes, N] = useState<any[]>([]),
    [edges, E] = useState<any[]>([]),
    [id, I] = useState(""),
    [name, M] = useState(""),
    [sel, S] = useState(""),
    [draft, C] = useState(""),
    [input, P] = useState('{"approved":true}'),
    [notice, T] = useState(""),
    [filter, Q] = useState(""),
    [ai, A] = useState("");
  const selected = nodes.find((x) => x.id === sel),
    q = data.queues,
    runs = data.runs,
    ended = runs.filter((x) => ["succeeded", "failed"].includes(x.status));
  useEffect(() => {
    if (!sessionStorage.refresh) return;
    const renew = async () => {
      try {
        const session = await api("refresh", {
          refresh: sessionStorage.refresh,
        });
        sessionStorage.renew = String(Date.now() + 720000);
        sessionStorage.ff = session.access;
        sessionStorage.refresh = session.refresh;
        setKey(session.access);
      } catch {
        T("Session expired. Sign in again in Settings.");
      }
    };
    const timer = setTimeout(
      renew,
      Math.max(1000, (Number(sessionStorage.renew) || 0) - Date.now()),
    );
    sessionStorage.renew = String(Date.now() + 720000);
    return () => clearTimeout(timer);
  }, [key]);
  async function api(path, body?, method = "POST") {
    const r = await fetch("/api/v1/" + path, {
      method: body === undefined ? "GET" : method,
      headers: {
        Authorization: "Bearer " + key,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    });
    const val = await r.json();
    if (!r.ok)
      throw Error(
        r.status === 401
          ? "Sign in under Settings or enter FLOWFORGE_TOKEN from the local .env file."
          : JSON.stringify(val.detail),
      );
    return val;
  }
  async function act(fn) {
    try {
      T("");
      await fn();
    } catch (e) {
      T(String(e));
    }
  }
  async function refresh() {
    F(await api("workflows"));
    D(await api("overview"));
  }
  useEffect(() => {
    act(refresh);
    let active = true,
      ws,
      timer;
    function connect() {
      ws = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/live",
      );
      ws.onopen = () => ws.send(key);
      ws.onmessage = (e) => {
        L(true);
        D(JSON.parse(e.data));
      };
      ws.onclose = () => {
        L(false);
        if (active) timer = setTimeout(connect, 4000);
      };
    }
    connect();
    return () => {
      active = false;
      clearTimeout(timer);
      ws.close();
    };
  }, [key]);
  useEffect(() => {
    if (page !== 3 || !detail?.id) return;
    let active = true;
    api("runs/" + detail.id)
      .then((x) => active && R(x))
      .catch((e) => T(String(e)));
    return () => {
      active = false;
    };
  }, [data, page, detail?.id]);
  useEffect(() => {
    if (page !== 9) return;
    let active = true;
    api(kind ? "events?kind=" + encodeURIComponent(kind) : "events")
      .then((v) => active && setEvents(v))
      .catch((e) => T(String(e)));
    return () => {
      active = false;
    };
  }, [page, data, kind]);
  function edit(w, ref = "") {
    const next = w.nodes.map((n, i) => ({
      id: n.id,
      sourcePosition: "right",
      targetPosition: "left",
      position: n.position ?? {
        x: 60 + (i === 3 ? 2 : i) * 245,
        y: i === 2 ? 50 : i === 3 ? 250 : 150,
      },
      data: {
        label: (
          <>
            <small>{n.type}</small>
            {n.id}
          </>
        ),
        spec: { ...n, config: n.config || {} },
      },
    }));
    N(next);
    E(
      w.edges.map((e, i) => ({
        ...e,
        id: "edge" + i,
        label: e.condition == null ? "" : String(e.condition),
      })),
    );
    M(w.name);
    I(ref);
    S("");
    go(2);
  }
  function select(n) {
    S(n.id);
    const { config, max_attempts = 3, timeout_seconds = 10 } = n.data.spec;
    C(JSON.stringify({ config, max_attempts, timeout_seconds }, null, 2));
  }
  function definition() {
    return {
      name,
      nodes: nodes.map((n) => ({
        ...n.data.spec,
        ...(sel === n.id ? JSON.parse(draft) : {}),
        id: n.id,
        type: n.data.spec.type,
        position: n.position,
      })),
      edges: edges.map(({ source, target, condition }) => ({
        source,
        target,
        condition,
      })),
    };
  }
  async function save() {
    const w = definition();
    const res = await api(
      "workflows" + (id ? "/" + id : ""),
      w,
      id ? "PUT" : "POST",
    );
    I(res.id);
    await refresh();
    T("Saved version " + res.version);
    return res.id;
  }
  async function run(ref) {
    const x = await api("workflows/" + ref + "/execute", {
      input: JSON.parse(input),
    });
    R(await api("runs/" + x.id));
    go(3);
    await refresh();
  }
  function add(type, x = 70 + nodes.length * 30, y = 300) {
    let i = 1;
    while (nodes.some((n) => n.id === type + "_" + i)) i++;
    let id = type + "_" + i;
    const n = {
      id,
      sourcePosition: "right",
      targetPosition: "left",
      position: { x, y },
      data: {
        spec: { id, type, config: configs[type] },
        label: (
          <>
            <small>{type}</small>
            {id}
          </>
        ),
      },
    };
    N([...nodes, n]);
    select(n);
  }
  function command(path) {
    act(async () => {
      await api("runs/" + detail.id + "/" + path, {});
      await refresh();
    });
  }
  const stats = (items) => (
    <section className="stats">
      {items.map(([title, num]) => (
        <article key={title}>
          <small>{title}</small>
          <strong>{num}</strong>
        </article>
      ))}
    </section>
  );
  const history = (
    <article>
      <div className="row">
        <h3>Recent executions</h3>
        <input
          placeholder="Filter by name, ID or status"
          value={filter}
          onChange={(e) => Q(e.target.value)}
        />
      </div>
      {runs
        .filter((r) =>
          (r.name + r.id + r.status)
            .toLowerCase()
            .includes(filter.toLowerCase()),
        )
        .slice(0, page === 0 ? 6 : 100)
        .map((r) => (
          <button
            className="line"
            key={r.id}
            onClick={() => {
              R(r);
              go(3);
            }}
          >
            <b>{r.name}</b>
            <code>{r.id.slice(0, 8)}</code>
            <span className={r.status}>{r.status}</span>
            {fmt(r.created)}
            <ArrowUpRight size={16} />
          </button>
        ))}
      {!runs.length && <p>No executions yet. Start with a template below.</p>}
    </article>
  );
  const templates = (
    <article>
      <h3>Start with a template</h3>
      <div className="row">
        <button onClick={() => edit(template())}>Human approval</button>
        <button onClick={() => edit(template(false))}>
          Conditional routing
        </button>
        <button onClick={() => go(5)}>Retry simulation</button>
      </div>
    </article>
  );
  const payload = (
    <label>
      Run input <input value={input} onChange={(e) => P(e.target.value)} />
    </label>
  );
  return (
    <>
      <aside>
        <h2>
          <GitBranch /> FlowForge
        </h2>
        {menu.map(([title, Icon], i) => (
          <button
            key={title}
            className={page === i ? "active" : ""}
            onClick={() => {
              go(i);
              T("");
            }}
          >
            <Icon size={18} />
            {title}
          </button>
        ))}
        <footer>
          {live ? "● Live" : "○ Connecting"} · {data.transport}
        </footer>
      </aside>
      <main>
        <header>
          <div>
            <small>LOCAL WORKSPACE / STUDIO</small>
            <h1>{menu[page][0]}</h1>
          </div>
          <button
            className="primary"
            onClick={() =>
              edit({
                name: "New workflow",
                nodes: [{ id: "start", type: "trigger" }],
                edges: [],
              })
            }
          >
            <Plus />
            New workflow
          </button>
        </header>
        {notice && (
          <div role="alert" onClick={() => T("")}>
            {notice} ×
          </div>
        )}
        {page === 9 && (
          <article>
            <div className="row">
              <h3>Latest 250 events</h3>
              <select
                aria-label="Event type"
                value={kind}
                onChange={(e) => {
                  setEvents([]);
                  setKind(e.target.value);
                }}
              >
                <option value="">All events</option>
                {[
                  "ready",
                  "running",
                  "waiting",
                  "approved",
                  "rejected",
                  "succeeded",
                  "failed",
                  "skipped",
                  "cancelled",
                  "resumed",
                ].map((k) => (
                  <option key={k} value={k}>
                    {k}
                  </option>
                ))}
              </select>
              <input
                placeholder="Filter by event or ID"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            {eventRows
              .filter((e) =>
                [e.run_id, e.node_id, e.kind]
                  .join(" ")
                  .toLowerCase()
                  .includes(query.toLowerCase()),
              )
              .map((e) => (
                <button
                  key={e.id}
                  className="line"
                  onClick={() =>
                    act(async () => {
                      R(await api("runs/" + e.run_id));
                      go(3);
                    })
                  }
                >
                  <b>{e.node_id || "Run"}</b>
                  <code>{e.run_id.slice(0, 8)}</code>
                  <span className={e.kind}>{e.kind}</span>
                  {fmt(e.created)}
                  <ArrowUpRight size={16} />
                </button>
              ))}
          </article>
        )}
        {page === 0 && (
          <>
            {stats([
              ["Executions · latest 100", runs.length],
              [
                "Success · completed",
                ended.length
                  ? Math.round(
                      (100 *
                        ended.filter((r) => r.status === "succeeded").length) /
                        ended.length,
                    ) + "%"
                  : "—",
              ],
              ["Awaiting review", q.waiting || 0],
              ["Workers online", data.workers.filter((w) => w.online).length],
            ])}
            <article>
              <div className="row">
                <h3>Execution activity</h3>
                <small>Oldest → newest · wall time</small>
              </div>
              <div className="chart">
                {[...runs].reverse().map((x) => (
                  <i
                    key={x.id}
                    title={x.name + " · " + x.status}
                    className={x.status}
                    style={{
                      height:
                        Math.min(
                          100,
                          10 + Math.log1p(Math.max(0, x.last - x.created)) * 18,
                        ) + "%",
                    }}
                  />
                ))}
                {!runs.length && "Your first run will appear here."}
              </div>
            </article>
            {history}
            {templates}
          </>
        )}
        {page === 1 && (
          <>
            {templates}
            <article>
              {payload}
              {flows.map((w) => (
                <div className="row" key={w.id}>
                  <b>
                    {w.name} · v{w.version}
                  </b>
                  <button
                    onClick={() =>
                      act(async () =>
                        edit((await api("workflows/" + w.id)).definition, w.id),
                      )
                    }
                  >
                    Edit
                  </button>
                  <button onClick={() => act(() => run(w.id))}>Run</button>
                  <button
                    onClick={() =>
                      act(async () => {
                        let t = prompt(
                          "Interval in seconds (0 disables)",
                          String(
                            data.schedules.find((s) => s.workflow_id === w.id)
                              ?.seconds || 60,
                          ),
                        );
                        if (t !== null) {
                          await api(
                            "workflows/" +
                              w.id +
                              "/schedule?seconds=" +
                              Number(t),
                            { input: JSON.parse(input) },
                            "PUT",
                          );
                          await refresh();
                        }
                      })
                    }
                  >
                    {data.schedules.find((s) => s.workflow_id === w.id)
                      ?.seconds +
                      "s" ===
                    "undefineds"
                      ? "Schedule"
                      : "Every " +
                        data.schedules.find((s) => s.workflow_id === w.id)
                          ?.seconds +
                        "s"}
                  </button>
                  <button
                    onClick={() =>
                      act(async () => {
                        await navigator.clipboard.writeText(
                          location.origin +
                            "/api/v1/workflows/" +
                            w.id +
                            "/execute",
                        );
                        T("POST URL copied. Requires bearer token.");
                      })
                    }
                  >
                    Copy URL
                  </button>
                </div>
              ))}
            </article>
            <article>
              <h3>Generate a draft · Ollama</h3>
              <input
                placeholder="Describe an automation"
                value={ai}
                onChange={(e) => A(e.target.value)}
              />
              <button
                onClick={() =>
                  act(async () => edit(await api("draft", { prompt: ai })))
                }
              >
                Generate
              </button>
            </article>
          </>
        )}
        {page === 2 && (
          <>
            <div className="row">
              <input
                aria-label="Workflow name"
                value={name}
                onChange={(e) => M(e.target.value)}
              />
              <button onClick={() => act(save)}>
                <Save size={16} />
                Save
              </button>
              <button
                className="primary"
                onClick={() => act(async () => run(await save()))}
              >
                <Play size={16} />
                Save & run
              </button>
              <button
                onClick={() =>
                  act(() => {
                    const a = document.createElement("a");
                    a.download = "workflow.json";
                    a.href = URL.createObjectURL(
                      new Blob([JSON.stringify(definition(), null, 2)]),
                    );
                    a.click();
                    URL.revokeObjectURL(a.href);
                  })
                }
              >
                Export
              </button>
              <label>
                Import
                <input
                  hidden
                  type="file"
                  accept=".json"
                  onChange={(e) =>
                    act(async () =>
                      edit(JSON.parse(await e.target.files[0].text())),
                    )
                  }
                />
              </label>
            </div>
            <div className="builder">
              <div className="canvas">
                <ReactFlow
                  nodes={nodes}
                  edges={edges}
                  fitView
                  onNodesChange={(changes) =>
                    N((ns) => applyNodeChanges(changes, ns))
                  }
                  onEdgesChange={(changes) =>
                    E((es) => applyEdgeChanges(changes, es))
                  }
                  onConnect={(conn) => E((es) => addEdge(conn, es))}
                  onNodeClick={(_, n) => select(n)}
                  defaultEdgeOptions={{
                    markerEnd: { type: MarkerType.ArrowClosed },
                  }}
                >
                  <Controls />
                  <Background />
                </ReactFlow>
              </div>
              <article>
                <button
                  onClick={() =>
                    act(async () => {
                      await api("catalog", definition());
                      T("Copy added to Library");
                    })
                  }
                >
                  Share template
                </button>
                <h3>Add a step</h3>
                <input
                  placeholder="Find connector"
                  value={connector}
                  onChange={(e) => search(e.target.value)}
                />
                <div className="palette">
                  {Object.keys(configs)
                    .filter((k) => k.includes(connector.toLowerCase()))
                    .map((k) => (
                      <button key={k} onClick={() => add(k)}>
                        + {k}
                      </button>
                    ))}
                </div>
                <p>
                  Drag between handles to connect. Select a link or step and
                  press Backspace to remove it.
                </p>
                {payload}
                {selected && (
                  <>
                    <h3>{sel}</h3>
                    <button
                      onClick={() =>
                        act(async () =>
                          T(
                            JSON.stringify(
                              await api("preview", {
                                node: definition().nodes.find(
                                  (n) => n.id === sel,
                                ),
                                payload: JSON.parse(input),
                              }),
                              null,
                              2,
                            ),
                          ),
                        )
                      }
                    >
                      Preview step
                    </button>
                    <textarea
                      value={draft}
                      onChange={(e) => C(e.target.value)}
                    />
                    <button
                      onClick={() =>
                        act(() => {
                          let spec = JSON.parse(draft);
                          N(
                            nodes.map((n) =>
                              n.id === sel
                                ? {
                                    ...n,
                                    data: {
                                      ...n.data,
                                      spec: {
                                        ...n.data.spec,
                                        ...spec,
                                        id: sel,
                                        type: n.data.spec.type,
                                      },
                                    },
                                  }
                                : n,
                            ),
                          );
                          T("Step updated");
                        })
                      }
                    >
                      Apply step
                    </button>
                    {["approval", "condition"].includes(
                      selected.data.spec.type,
                    ) &&
                      edges
                        .filter((e) => e.source === sel)
                        .map((e) => (
                          <div key={e.id}>
                            To {e.target}{" "}
                            <select
                              value={e.label || ""}
                              onChange={(ev) => {
                                let label = ev.target.value;
                                E(
                                  edges.map((a) =>
                                    a.id === e.id
                                      ? {
                                          ...a,
                                          label,
                                          condition: label
                                            ? label === "true"
                                            : null,
                                        }
                                      : a,
                                  ),
                                );
                              }}
                            >
                              <option value="">Always</option>
                              <option>true</option>
                              <option>false</option>
                            </select>
                          </div>
                        ))}
                  </>
                )}
              </article>
            </div>
          </>
        )}
        {page === 3 && (
          <>
            {detail?.tasks && (
              <article>
                <div className="row">
                  <h3>
                    {detail.definition.name} · {detail.status}
                  </h3>
                  {detail.status === "running" && (
                    <button onClick={() => command("cancel")}>Cancel</button>
                  )}
                  {detail.status === "failed" && (
                    <button onClick={() => command("retry")}>
                      Retry failed steps
                    </button>
                  )}
                </div>
                <Graph run={detail} />
                {detail.status === "failed" && (
                  <button
                    onClick={() =>
                      act(async () =>
                        T(
                          (await api("runs/" + detail.id + "/explain", {}))
                            .message,
                        ),
                      )
                    }
                  >
                    Explain failure
                  </button>
                )}
                {detail.tasks.map((t) => (
                  <div className="row" key={t.node_id}>
                    <b>{t.node_id}</b>
                    <span className={t.status}>{t.status}</span>Attempts{" "}
                    {t.attempt}
                    <code>{t.error || JSON.stringify(t.output)}</code>
                    {t.status === "waiting" && (
                      <>
                        <button
                          className="primary"
                          onClick={() =>
                            command("decision/" + t.node_id + "?approve=true")
                          }
                        >
                          Approve
                        </button>
                        <button
                          onClick={() =>
                            command("decision/" + t.node_id + "?approve=false")
                          }
                        >
                          Reject
                        </button>
                      </>
                    )}
                  </div>
                ))}
                <details>
                  <summary>Input & event log</summary>
                  <pre>{JSON.stringify(detail.input, null, 2)}</pre>
                  {detail.events.map((e, i) => (
                    <p key={i}>
                      {fmt(e.created)} · {e.node_id || "Run"} · {e.kind}
                    </p>
                  ))}
                </details>
              </article>
            )}
            {history}
          </>
        )}
        {page === 4 && (
          <>
            {stats([
              ...data.latency.map((v, i) => [
                "P" + [50, 95, 99][i] + " · ms",
                v ?? "—",
              ]),
              ["Steps / s · 60s", data.throughput?.toFixed(2)],
            ])}
            <article>
              <h3>Workers</h3>
              {data.workers.map((w) => (
                <div className="row" key={w.name}>
                  <b>{w.name}</b>
                  {w.online ? "Online" : "Offline"} · {w.slots} slots ·{" "}
                  {fmt(w.seen)}
                </div>
              ))}
            </article>
            <article>
              <h3>Task states · {data.transport}</h3>
              {Object.entries(q).map(([k, v]) => (
                <p key={k}>
                  {k} · {String(v)}
                </p>
              ))}
              Outbox · {data.pending}
            </article>
          </>
        )}
        {page === 5 && (
          <article>
            <h3>Fault injection</h3>
            <p>
              Run a synthetic workflow with no external calls. Results appear in
              your execution history.
            </p>
            {["flaky", "fail", "delay"].map((type, i) => (
              <button
                key={type}
                onClick={() =>
                  act(async () => {
                    const w = await api("workflows", {
                      name: "Lab / " + type,
                      nodes: [
                        {
                          id: "probe",
                          type,
                          max_attempts: 2,
                          timeout_seconds: 2,
                          config: { seconds: 5 },
                        },
                      ],
                    });
                    await run(w.id);
                  })
                }
              >
                {["Recover on retry", "Exhaust attempts", "Force timeout"][i]}
              </button>
            ))}
          </article>
        )}
        {page === 7 && (
          <Library
            api={api}
            act={act}
            edit={edit}
            flows={flows}
            notify={T}
            input={input}
          />
        )}
        {page === 8 && <Analytics runs={runs} />}
        {page === 6 && <Access api={api} act={act} flows={flows} notify={T} />}
        {page === 6 && (
          <article>
            <h3>Workspace access</h3>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                delete sessionStorage.refresh;
                sessionStorage.ff = e.currentTarget.token.value;
                location.reload();
                setKey(sessionStorage.ff);
                R(null);
                F([]);
                D({
                  ...data,
                  runs: [],
                  workers: [],
                  schedules: [],
                  queues: {},
                });
                go(0);
              }}
            >
              <input
                type="password"
                name="token"
                required
                placeholder="Bearer token"
              />
              <button>Connect</button>
            </form>
            <p>
              Tokens are stored for this browser tab. Configure credentials in
              .env.
            </p>
            <a href="/docs">API documentation</a> ·{" "}
            <a href="/classic.html">Classic console</a>
          </article>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
