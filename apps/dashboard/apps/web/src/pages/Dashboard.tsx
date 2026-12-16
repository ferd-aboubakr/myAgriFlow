import { useEffect, useMemo, useState } from "react";

type Run = {
  run_id: string;
  run_label?: string;
  timestamp: string;
  cmd: string;
  status: string;
  loops_used: number;
  approved: boolean;
  summary: string;
  validator_verdict?: Record<string, unknown>;
  notion_log?: string;
  dashboard_push?: string;
};

type Command = { timestamp: string; command: string; target?: string; status: string };

const STATUS_COLOR: Record<string, string> = {
  approved: "#2fa36b",
  ok: "#2fa36b",
  escalated: "#e05c5c",
  failed: "#e05c5c",
  degraded: "#e0a030",
  running: "#4f7cff",
};

function BarChart({ data, color, unit }: { data: [string, number][]; color: string; unit: string }) {
  const max = Math.max(1, ...data.map(([, v]) => v));
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      {data.map(([k, v]) => (
        <div key={k} style={{ display: "grid", gridTemplateColumns: "180px 1fr 70px", gap: 8, alignItems: "center" }}>
          <span style={{ fontSize: 13, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }} title={k}>{k}</span>
          <div style={{ background: "#eef1f5", borderRadius: 4, height: 18 }}>
            <div style={{ width: `${(v / max) * 100}%`, height: "100%", background: color, borderRadius: 4 }} />
          </div>
          <b style={{ fontSize: 13 }}>{v} {unit}</b>
        </div>
      ))}
    </div>
  );
}

function Sparkline({ values, color }: { values: number[]; color: string }) {
  const w = 220, h = 48;
  const max = Math.max(1, ...values);
  const pts = values.map((v, i) => `${(i / Math.max(1, values.length - 1)) * w},${h - (v / max) * (h - 6) - 3}`).join(" ");
  return (
    <svg width={w} height={h} style={{ background: "#f7f8fa", borderRadius: 6 }}>
      <polyline points={pts} fill="none" stroke={color} strokeWidth={2} />
    </svg>
  );
}

export default function Dashboard() {
  const [runs, setRuns] = useState<Run[]>([]);
  const [commands, setCommands] = useState<Command[]>([]);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    const load = () =>
      fetch("/api/runs")
        .then((r) => r.json())
        .then((d) => {
          setRuns(d.runs ?? []);
          setCommands(d.commands ?? []);
        })
        .catch(() => {});
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, []);

  const send = (command: string) =>
    fetch("/api/commands", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ command, target: "fieldnode-router" }),
    }).then(() => setMsg(`sent: ${command}`));

  const stats = useMemo(() => {
    const byStatus: Record<string, number> = {};
    const loops: number[] = [];
    for (const r of runs) {
      byStatus[r.status] = (byStatus[r.status] ?? 0) + 1;
      loops.push(r.loops_used ?? 0);
    }
    const approved = runs.filter((r) => r.approved).length;
    return { byStatus, loops, approved, total: runs.length };
  }, [runs]);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", padding: 24, maxWidth: 1100, margin: "0 auto" }}>
      <h1 style={{ marginBottom: 4 }}>FieldNode Agent Dashboard</h1>
      <p style={{ color: "#666", marginTop: 0 }}>Live view of the fieldnode-loop workflow runs. Refreshes every 10 s.</p>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(4, 1fr)", gap: 12, margin: "16px 0" }}>
        {[ ["Total runs", stats.total], ["Approved", stats.approved], ["Escalated", stats.byStatus["escalated"] ?? 0], ["Pending commands", commands.filter((c) => c.status === "pending").length] ].map(([k, v]) => (
          <div key={k} style={{ background: "#f7f8fa", border: "1px solid #e3e6ea", borderRadius: 8, padding: "12px 16px" }}>
            <div style={{ fontSize: 26, fontWeight: 700 }}>{v as number}</div>
            <div style={{ fontSize: 13, color: "#666" }}>{k as string}</div>
          </div>
        ))}
      </div>

      <div style={{ display: "flex", gap: 8, marginBottom: 8, alignItems: "center", flexWrap: "wrap" }}>
        <b>Router control:</b>
        {["pause", "resume", "status", "abort"].map((c) => (
          <button key={c} onClick={() => send(c)} style={{ padding: "6px 14px", borderRadius: 6, border: "1px solid #ccc", background: "#fff", cursor: "pointer" }}>
            {c}
          </button>
        ))}
        {msg && <span style={{ color: "#2fa36b", fontSize: 13 }}>{msg}</span>}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24, margin: "16px 0" }}>
        <section style={{ background: "#fff", border: "1px solid #e3e6ea", borderRadius: 8, padding: 16 }}>
          <h3 style={{ marginTop: 0 }}>Runs by status</h3>
          <BarChart data={Object.entries(stats.byStatus)} color="#4f7cff" unit="runs" />
        </section>
        <section style={{ background: "#fff", border: "1px solid #e3e6ea", borderRadius: 8, padding: 16 }}>
          <h3 style={{ marginTop: 0 }}>Loops used per run (latest on the right)</h3>
          {stats.loops.length ? <Sparkline values={stats.loops} color="#8a5cf6" /> : <p>No runs yet.</p>}
          <p style={{ fontSize: 13, color: "#666" }}>Bounded loop: max 2, then the run escalates.</p>
        </section>
      </div>

      <h2>Run log</h2>
      <table style={{ borderCollapse: "collapse", width: "100%", fontSize: 13 }}>
        <thead>
          <tr style={{ background: "#f0f2f5", textAlign: "left" }}>
            {["run", "time (UTC)", "label", "cmd", "status", "loops", "approved", "verdict scores", "summary"].map((h) => (
              <th key={h} style={{ border: "1px solid #e3e6ea", padding: "6px 8px" }}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {[...runs].reverse().map((r) => (
            <tr key={r.run_id}>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px", fontFamily: "monospace", fontSize: 12 }}>{r.run_id}</td>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px", whiteSpace: "nowrap" }}>{r.timestamp}</td>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px" }}>{r.run_label ?? ""}</td>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px" }}>{r.cmd}</td>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px" }}>
                <span style={{ background: STATUS_COLOR[r.status] ?? "#999", color: "#fff", borderRadius: 10, padding: "2px 10px", fontSize: 12 }}>{r.status}</span>
              </td>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px", textAlign: "center" }}>{r.loops_used}</td>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px", textAlign: "center" }}>{r.approved ? "yes" : "no"}</td>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px", fontSize: 11 }}>
                {r.validator_verdict?.scores ? Object.values(r.validator_verdict.scores as Record<string, string>).join(", ") : "-"}
              </td>
              <td style={{ border: "1px solid #e3e6ea", padding: "6px 8px", maxWidth: 320 }}>{(r.summary ?? "").slice(0, 140)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </main>
  );
}
