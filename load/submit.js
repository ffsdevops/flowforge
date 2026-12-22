import http from "k6/http";
import { check, sleep, fail } from "k6";
const base = __ENV.BASE_URL || "http://127.0.0.1:8000";
const headers = {
  "Content-Type": "application/json",
  Authorization:
    "Bearer " + (__ENV.FLOWFORGE_TOKEN || "local-development-only"),
};
export const options = {
  vus: Number(__ENV.USERS || 3),
  duration: __ENV.DURATION || "30s",
  thresholds: { checks: ["rate>0.99"], http_req_failed: ["rate<0.01"] },
};
export function setup() {
  const result = http.post(
    base + "/api/v1/workflows",
    JSON.stringify({
      name: "Load sample",
      nodes: [{ id: "sample", type: "trigger" }],
    }),
    { headers },
  );
  if (result.status !== 201) fail("Setup failed");
  return result.json("id");
}
export default function (id) {
  const res = http.post(base + "/api/v1/workflows/" + id + "/execute", "{}", {
    headers,
  });
  check(res, { accepted: (r) => r.status === 202 });
  if (res.status !== 202) return;
  for (let n = 0; n < 40; n++) {
    sleep(0.25);
    const run = http.get(base + "/api/v1/runs/" + res.json("id"), { headers });
    if (run.status === 200 && run.json("status") === "succeeded") {
      check(true, { completed: (v) => v });
      return;
    }
  }
  check(false, { completed: (v) => v });
}
