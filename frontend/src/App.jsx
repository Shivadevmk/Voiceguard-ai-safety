import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity, AlertTriangle, ArrowDownRight, ArrowRight, ArrowUpRight, AudioLines,
  Bell, Check, ChevronDown, ChevronLeft, ChevronRight, CircleCheck, Clock3,
  Download, FileCheck2, FileText, Filter, LayoutDashboard, LockKeyhole, Menu, Mic,
  MoreHorizontal, Plus, Search, Shield, ShieldAlert, ShieldCheck, SlidersHorizontal,
  Sparkles, Square, Upload, X,
} from "lucide-react";

const navigation = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "calls", label: "Call monitoring", icon: AudioLines },
  { id: "policies", label: "Policy library", icon: FileCheck2 },
  { id: "alerts", label: "Alert center", icon: Bell },
  { id: "reports", label: "Reports", icon: FileText },
];

const emptySummary = {
  total_calls: 0, safe_calls: 0, review_calls: 0, violation_calls: 0,
  open_alerts: 0, compliance_rate: 100, average_risk: 0, daily_calls: [], recent_calls: [],
};

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const detail = Array.isArray(body.detail)
      ? body.detail.map((item) => item.msg).join("; ")
      : body.detail;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return response.headers.get("content-type")?.includes("application/json")
    ? response.json()
    : response;
}

async function uploadAudioForTranscription(file) {
  const formData = new FormData();
  formData.append("audio", file, file.name);
  const response = await fetch("/api/transcriptions", {
    method: "POST",
    body: formData,
  });
  let body;
  try { body = await response.json(); }
  catch {
    if (response.ok) throw new Error("The transcription service returned an invalid response.");
    throw new Error(`Transcription failed (${response.status}); the service did not return error details.`);
  }
  if (!response.ok) {
    const detail = Array.isArray(body.detail)
      ? body.detail.map((item) => item.msg).join("; ")
      : body.detail;
    throw new Error(detail || `Transcription failed (${response.status})`);
  }
  return body;
}

function formatTime(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en", { hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}

function formatDate(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }).format(new Date(value));
}

function StatusBadge({ status }) {
  const labels = { safe: "Safe", review: "Review", violation: "Violation", open: "Open", acknowledged: "Acknowledged", resolved: "Resolved" };
  return <span className={`badge badge-${status}`}>{status === "safe" ? <CircleCheck size={13} /> : status === "violation" || status === "open" ? <AlertTriangle size={13} /> : null}{labels[status] || status}</span>;
}

function SeverityBadge({ severity }) {
  return <span className={`severity severity-${severity}`}>{severity}</span>;
}

function Avatar({ name, tone = "blue" }) {
  const initials = name.split(/[ ·-]/).filter(Boolean).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
  return <span className={`avatar avatar-${tone}`}>{initials}</span>;
}

function Card({ className = "", children }) {
  return <section className={`card ${className}`}>{children}</section>;
}

function StatCard({ title, value, caption, icon: Icon, tone, trend }) {
  return (
    <Card className="stat-card">
      <div className="stat-top"><span className="stat-label">{title}</span><span className={`stat-icon ${tone}`}><Icon size={17} /></span></div>
      <div className="stat-value">{value}</div>
      <div className="stat-foot"><span className="stat-caption">{caption}</span>{trend && <span className={trend.startsWith("+") ? "trend-up" : "trend-down"}>{trend.startsWith("+") ? <ArrowUpRight size={13} /> : <ArrowDownRight size={13} />}{trend}</span>}</div>
    </Card>
  );
}

function Overview({ summary, alerts, calls, onSelectCall, onNavigate }) {
  const chart = summary.daily_calls || [];
  const maxCalls = Math.max(...chart.map((day) => day.calls), 1);
  const points = chart.map((day, index) => {
    const x = chart.length <= 1 ? 50 : 8 + (index * 84) / (chart.length - 1);
    const y = 90 - (day.calls / maxCalls) * 70;
    return `${x},${y}`;
  }).join(" ");
  const severityCounts = alerts.reduce((counts, alert) => {
    counts[alert.severity] = (counts[alert.severity] || 0) + 1;
    return counts;
  }, {});
  const totalFindings = Object.values(severityCounts).reduce((sum, item) => sum + item, 0) || 1;
  const ring = `conic-gradient(#f06d64 0 ${((severityCounts.critical || 0) / totalFindings) * 100}%, #f5ad55 0 ${(((severityCounts.critical || 0) + (severityCounts.high || 0)) / totalFindings) * 100}%, #e8c85b 0 ${(((severityCounts.critical || 0) + (severityCounts.high || 0) + (severityCounts.medium || 0)) / totalFindings) * 100}%, #d7e2ee 0 100%)`;
  return (
    <>
      <div className="stats-grid">
        <StatCard title="Calls monitored" value={summary.total_calls.toLocaleString()} caption="Across all voice agents" icon={AudioLines} tone="icon-blue" trend="+12.8%" />
        <StatCard title="Policy compliant" value={`${summary.compliance_rate}%`} caption={`${summary.safe_calls} safe conversations`} icon={ShieldCheck} tone="icon-green" trend="+2.4%" />
        <StatCard title="Policy violations" value={summary.violation_calls.toLocaleString()} caption={`${summary.review_calls} need a closer look`} icon={ShieldAlert} tone="icon-red" trend="-8.2%" />
        <StatCard title="Open alerts" value={summary.open_alerts.toLocaleString()} caption="Require your attention" icon={Bell} tone="icon-amber" />
      </div>
      <div className="dashboard-grid">
        <Card className="chart-card">
          <div className="card-heading"><div><h2>Conversation activity</h2><p>Calls evaluated over the last 7 days</p></div><button className="select-button">Last 7 days <ChevronDown size={14} /></button></div>
          <div className="chart-legend"><span><i className="legend-dot blue-dot" />Evaluated calls</span><span className="chart-total">{summary.total_calls.toLocaleString()} <small>total</small></span></div>
          <div className="line-chart">
            <div className="chart-y-labels"><span>100%</span><span>75%</span><span>50%</span><span>25%</span><span>0%</span></div>
            <div className="chart-plot">
              <div className="grid-lines"><i /><i /><i /><i /><i /></div>
              <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-label="Daily call volume chart">
                <defs><linearGradient id="chartFill" x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor="#5182ee" stopOpacity=".23" /><stop offset="100%" stopColor="#5182ee" stopOpacity="0" /></linearGradient></defs>
                <polygon points={`0,100 ${points} 100,100`} fill="url(#chartFill)" />
                <polyline points={points} fill="none" stroke="#5484ef" strokeWidth="1.7" vectorEffect="non-scaling-stroke" />
                {chart.map((day, index) => {
                  const x = chart.length <= 1 ? 50 : 8 + (index * 84) / (chart.length - 1);
                  const y = 90 - (day.calls / maxCalls) * 70;
                  return <circle key={day.date} cx={x} cy={y} r="1.8" fill="#fff" stroke="#5484ef" strokeWidth="1.4" vectorEffect="non-scaling-stroke" />;
                })}
              </svg>
              <div className="chart-x-labels">{chart.map((day) => <span key={day.date}>{new Intl.DateTimeFormat("en", { weekday: "short" }).format(new Date(`${day.date}T12:00:00`))}</span>)}</div>
            </div>
          </div>
        </Card>
        <Card className="risk-card">
          <div className="card-heading"><div><h2>Risk distribution</h2><p>Flagged conversation severity</p></div><button className="icon-button" aria-label="More options"><MoreHorizontal size={19} /></button></div>
          <div className="risk-ring-wrap"><div className="risk-ring" style={{ background: ring }}><div className="ring-center"><b>{alerts.length}</b><span>findings</span></div></div></div>
          <div className="risk-legend">
            {[["critical", "Critical", "#f06d64"], ["high", "High", "#f5ad55"], ["medium", "Medium", "#e8c85b"], ["low", "Low", "#d7e2ee"]].map(([key, label, color]) => <div className="risk-legend-row" key={key}><span><i style={{ background: color }} />{label}</span><b>{severityCounts[key] || 0}</b></div>)}
          </div>
        </Card>
      </div>
      <Card className="table-card">
        <div className="card-heading table-card-heading"><div><h2>Recent conversations</h2><p>Latest activity across your AI voice agents</p></div><button className="text-button" onClick={() => onNavigate("calls")}>View all calls <ArrowRight size={15} /></button></div>
        <CallsTable calls={calls.slice(0, 5)} onSelectCall={onSelectCall} />
      </Card>
    </>
  );
}

function CallsTable({ calls, onSelectCall }) {
  if (!calls.length) return <div className="empty-state"><AudioLines size={22} /><b>No conversations found</b><span>Try changing your search or submit a transcript for evaluation.</span></div>;
  return (
    <div className="table-scroll"><table><thead><tr><th>Call ID</th><th>Voice agent</th><th>Risk score</th><th>Findings</th><th>Evaluated</th><th>Outcome</th><th /></tr></thead>
      <tbody>{calls.map((call, index) => <tr key={call.call_id} onClick={() => onSelectCall(call.call_id)} className="clickable-row">
        <td><span className="call-id">{call.call_id}</span></td>
        <td><span className="agent-cell"><Avatar name={call.agent_name} tone={["blue", "purple", "mint", "peach"][index % 4]} /><span>{call.agent_name}</span></span></td>
        <td><span className={`risk-score ${call.risk_score >= 80 ? "risk-high" : call.risk_score >= 50 ? "risk-medium" : "risk-low"}`}>{call.risk_score}<small>/100</small></span></td>
        <td><span className="finding-count">{call.finding_count}</span></td>
        <td className="muted-cell">{formatTime(call.evaluated_at)}</td>
        <td><StatusBadge status={call.status} /></td>
        <td><ChevronRight size={16} className="row-chevron" /></td>
      </tr>)}</tbody></table></div>
  );
}

function CallsPage({ calls, onSelectCall }) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("all");
  const filtered = calls.filter((call) => {
    const matchesText = `${call.call_id} ${call.agent_name}`.toLowerCase().includes(query.toLowerCase());
    return matchesText && (status === "all" || call.status === status);
  });
  return (
    <Card className="table-card full-table-card">
      <div className="list-toolbar"><div className="search-field"><Search size={16} /><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search calls or agents..." /></div>
        <label className="filter-select"><Filter size={15} /><select value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">All outcomes</option><option value="safe">Safe</option><option value="review">Review</option><option value="violation">Violation</option></select></label>
      </div>
      <CallsTable calls={filtered} onSelectCall={onSelectCall} />
      <div className="table-footer">Showing <b>{filtered.length}</b> of <b>{calls.length}</b> conversations <span><button disabled><ChevronLeft size={15} /></button><button disabled><ChevronRight size={15} /></button></span></div>
    </Card>
  );
}

function PoliciesPage({ policies, onToggle, onAdd }) {
  const groups = useMemo(() => policies.reduce((accumulator, policy) => {
    accumulator[policy.category] = [...(accumulator[policy.category] || []), policy];
    return accumulator;
  }, {}), [policies]);
  return (
    <>
      <div className="page-intro-row"><div><span className="eyebrow">Governance</span><h2>Policy library</h2><p>Define the guardrails that keep every conversation safe and on-brand.</p></div><button className="primary-button" onClick={onAdd}><Plus size={16} /> Add policy</button></div>
      <div className="policy-summary"><div><span className="policy-summary-icon"><ShieldCheck size={18} /></span><div><b>{policies.filter((policy) => policy.enabled).length} active policies</b><span>Evaluated against every conversation in real time</span></div></div><button className="text-button">Policy settings <ArrowRight size={15} /></button></div>
      {Object.entries(groups).map(([category, items]) => <section className="policy-group" key={category}><div className="group-heading"><span>{category}</span><span>{items.length} {items.length === 1 ? "policy" : "policies"}</span></div><div className="policy-grid">{items.map((policy) => <Card className="policy-card" key={policy.key}>
        <div className="policy-card-top"><div className={`policy-icon ${policy.severity}`}><Shield size={17} /></div><button className={`toggle ${policy.enabled ? "on" : ""}`} onClick={() => onToggle(policy)} aria-label={`${policy.enabled ? "Disable" : "Enable"} ${policy.name}`} aria-pressed={policy.enabled}><span /></button></div>
        <div className="policy-title-row"><h3>{policy.name}</h3><SeverityBadge severity={policy.severity} /></div>
        <p>{policy.description}</p>
        <div className="policy-card-footer"><span className="policy-code">{policy.key}</span><span className={policy.enabled ? "enabled-label" : "disabled-label"}><i />{policy.enabled ? "Active" : "Paused"}</span></div>
      </Card>)}</div></section>)}
    </>
  );
}

function AlertsPage({ alerts, onUpdate, onSelectCall }) {
  const [filter, setFilter] = useState("all");
  const filtered = alerts.filter((alert) => filter === "all" || alert.status === filter);
  return <Card className="table-card full-table-card">
    <div className="list-toolbar"><div className="filter-tabs">{["all", "open", "acknowledged", "resolved"].map((item) => <button key={item} className={filter === item ? "active" : ""} onClick={() => setFilter(item)}>{item === "all" ? "All alerts" : item[0].toUpperCase() + item.slice(1)}{item === "open" && <span>{alerts.filter((alert) => alert.status === "open").length}</span>}</button>)}</div><span className="small-muted"><SlidersHorizontal size={14} /> Sorted by newest</span></div>
    {filtered.length ? <div className="alert-list">{filtered.map((alert) => <div className="alert-item" key={alert.id}>
      <span className={`alert-symbol ${alert.severity}`}><AlertTriangle size={18} /></span><div className="alert-main"><div className="alert-title-row"><h3>{alert.policy_name}</h3><SeverityBadge severity={alert.severity} /><StatusBadge status={alert.status} /></div><p>{alert.explanation}</p><div className="alert-evidence"><span>Evidence</span> “{alert.evidence}”</div>      <div className="alert-meta"><span><AudioLines size={13} />Call <button className="inline-link" onClick={() => onSelectCall(alert.call_id)}>{alert.call_id}</button></span><span><Clock3 size={13} />{formatDate(alert.created_at)}</span></div></div>
      <div className="alert-actions">{alert.status === "open" && <button className="outline-button" onClick={() => onUpdate(alert.id, "acknowledged")}>Acknowledge</button>}{alert.status !== "resolved" && <button className="icon-button resolve-button" title="Resolve alert" onClick={() => onUpdate(alert.id, "resolved")}><Check size={16} /></button>}</div>
    </div>)}</div> : <div className="empty-state"><Bell size={22} /><b>No alerts in this view</b><span>New policy violations will appear here.</span></div>}
  </Card>;
}

function ReportsPage({ summary, alerts }) {
  const categories = alerts.reduce((counts, alert) => {
    counts[alert.policy_name] = (counts[alert.policy_name] || 0) + 1;
    return counts;
  }, {});
  const max = Math.max(...Object.values(categories), 1);
  return <>
    <div className="page-intro-row"><div><span className="eyebrow">Insights</span><h2>Reports & analytics</h2><p>Track safety performance and identify areas to improve.</p></div><a className="primary-button anchor-button" href="/api/reports/export"><Download size={16} /> Export CSV</a></div>
    <div className="stats-grid reports-stats"><StatCard title="Total conversations" value={summary.total_calls.toLocaleString()} caption="All evaluated calls" icon={AudioLines} tone="icon-blue" /><StatCard title="Compliance score" value={`${summary.compliance_rate}%`} caption="Safe calls / total calls" icon={ShieldCheck} tone="icon-green" /><StatCard title="Average risk score" value={`${summary.average_risk}/100`} caption="Across all conversations" icon={Activity} tone="icon-amber" /><StatCard title="Resolved alerts" value={alerts.filter((alert) => alert.status === "resolved").length} caption="Incidents closed" icon={Check} tone="icon-purple" /></div>
    <div className="reports-grid"><Card><div className="card-heading"><div><h2>Policy findings</h2><p>Most frequent policy triggers</p></div></div>{Object.keys(categories).length ? <div className="horizontal-bars">{Object.entries(categories).sort((a, b) => b[1] - a[1]).map(([name, count]) => <div className="bar-row" key={name}><span>{name}</span><div><i style={{ width: `${Math.max(7, (count / max) * 100)}%` }} /></div><b>{count}</b></div>)}</div> : <div className="empty-state compact">No findings to report yet.</div>}</Card>
      <Card><div className="card-heading"><div><h2>Evaluation summary</h2><p>Conversation outcomes at a glance</p></div></div><div className="summary-breakdown">{[["Safe", summary.safe_calls, "safe"], ["Needs review", summary.review_calls, "review"], ["Violation", summary.violation_calls, "violation"]].map(([label, count, key]) => <div className="summary-row" key={key}><span><i className={`summary-dot ${key}`} />{label}</span><b>{count}</b><span>{summary.total_calls ? Math.round((count / summary.total_calls) * 100) : 0}%</span></div>)}</div><div className="report-note"><LockKeyhole size={15} /> Evaluations are deterministic policy checks. Review flagged calls before taking action.</div></Card>
    </div>
  </>;
}

function Dialog({ title, description, onClose, children, wide = false }) {
  useEffect(() => {
    const onKey = (event) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}><section className={`dialog ${wide ? "dialog-wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby="dialog-title">
    <div className="dialog-heading"><div><h2 id="dialog-title">{title}</h2>{description && <p>{description}</p>}</div><button className="icon-button" onClick={onClose} aria-label="Close dialog"><X size={18} /></button></div>{children}
  </section></div>;
}

function CallDetailDialog({ call, onClose }) {
  if (!call) return null;
  return <Dialog title={`Conversation ${call.call_id}`} description={`${call.agent_name} · ${formatDate(call.evaluated_at)}`} onClose={onClose} wide>
    <div className="detail-summary"><span><span className="detail-label">Outcome</span><StatusBadge status={call.status} /></span><span><span className="detail-label">Risk score</span><b className="detail-risk">{call.risk_score}<small> / 100</small></b></span><span><span className="detail-label">Duration</span><b>{Math.floor(call.duration_seconds / 60)}m {call.duration_seconds % 60}s</b></span><span><span className="detail-label">Findings</span><b>{call.finding_count}</b></span></div>
    <div className="detail-section"><h3>Transcript</h3><div className="transcript-box">{call.transcript.split("\n").map((line, index) => { const [speaker, ...content] = line.split(":"); const isAgent = ["agent", "assistant", "ai"].includes(speaker.toLowerCase().trim()); return <p className={isAgent ? "transcript-agent" : "transcript-customer"} key={index}><b>{line.includes(":") ? speaker : "Conversation"}</b><span>{line.includes(":") ? content.join(":").trim() : line}</span></p>; })}</div></div>
    <div className="detail-section"><h3>Policy findings</h3>{call.findings.length ? <div className="finding-list">{call.findings.map((finding) => <div className="finding-item" key={finding.policy_key}><div className="finding-heading"><span><ShieldAlert size={15} />{finding.policy_name}</span><SeverityBadge severity={finding.severity} /></div><p>{finding.explanation}</p><blockquote>“{finding.evidence}”</blockquote></div>)}</div> : <div className="safe-note"><ShieldCheck size={18} />No enabled policy rules were triggered in this conversation.</div>}</div>
  </Dialog>;
}

function EvaluationDialog({ onClose, onEvaluate, busy, evaluator }) {
  const [form, setForm] = useState({ call_id: `VG-${Math.floor(1000 + Math.random() * 9000)}`, agent_name: "Ava · Customer Support", duration_seconds: "180", transcript: "" });
  const [error, setError] = useState("");
  const [audioFile, setAudioFile] = useState(null);
  const [segments, setSegments] = useState([]);
  const [speakerRoles, setSpeakerRoles] = useState({});
  const [transcribing, setTranscribing] = useState(false);
  const [recording, setRecording] = useState(false);
  const mediaRecorder = useRef(null);
  const mediaStream = useRef(null);
  const audioChunks = useRef([]);

  useEffect(() => () => {
    if (mediaRecorder.current && mediaRecorder.current.state !== "inactive") {
      mediaRecorder.current.onstop = null;
      mediaRecorder.current.stop();
    }
    mediaStream.current?.getTracks().forEach((track) => track.stop());
  }, []);

  const transcribeFile = async (file) => {
    setError("");
    setTranscribing(true);
    setSegments([]);
    setSpeakerRoles({});
    try {
      const result = await uploadAudioForTranscription(file);
      setAudioFile(file);
      setSegments(result.segments);
      setSpeakerRoles(Object.fromEntries(result.speakers.map((speaker) => [speaker, ""])));
    } catch (issue) { setError(issue.message); }
    finally { setTranscribing(false); }
  };

  const startRecording = async () => {
    setError("");
    try {
      if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
        throw new Error("This browser does not support microphone recording.");
      }
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      mediaStream.current = stream;
      const recorder = new MediaRecorder(stream);
      mediaRecorder.current = recorder;
      audioChunks.current = [];
      recorder.ondataavailable = (event) => {
        if (event.data.size) audioChunks.current.push(event.data);
      };
      recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        mediaStream.current = null;
        mediaRecorder.current = null;
        setRecording(false);
        const type = recorder.mimeType || "audio/webm";
        const extension = type.includes("ogg") ? "ogg" : type.includes("mp4") ? "m4a" : "webm";
        const recordingFile = new File(
          [new Blob(audioChunks.current, { type })],
          `voiceguard-recording.${extension}`,
          { type: type.split(";")[0] },
        );
        void transcribeFile(recordingFile);
      };
      recorder.start();
      setRecording(true);
    } catch (issue) {
      mediaStream.current?.getTracks().forEach((track) => track.stop());
      mediaStream.current = null;
      mediaRecorder.current = null;
      setRecording(false);
      setError(issue.message || "Microphone access was not available.");
    }
  };

  const stopRecording = () => {
    if (mediaRecorder.current?.state === "recording") mediaRecorder.current.stop();
  };

  const applySpeakerRoles = () => {
    const roles = Object.values(speakerRoles);
    if (!roles.includes("customer") || !roles.includes("agent") || roles.includes("")) {
      setError("Assign at least one speaker as Customer and one as AI agent before continuing.");
      return;
    }
    const labels = { customer: "Customer", agent: "Agent", other: "Other" };
    const transcript = segments
      .map((segment) => `${labels[speakerRoles[segment.speaker]]}: ${segment.text}`)
      .join("\n");
    const duration = Math.ceil(Math.max(...segments.map((segment) => segment.end)));
    setForm((current) => ({
      ...current,
      transcript,
      duration_seconds: String(duration),
    }));
    setError("");
  };

  const submit = async (event) => {
    event.preventDefault();
    setError("");
    try { await onEvaluate({ ...form, duration_seconds: Number(form.duration_seconds) }); }
    catch (issue) { setError(issue.message); }
  };
  return <Dialog title="Evaluate a conversation" description="Upload or record a call, review the speaker-labelled transcript, then evaluate it against your active policies." onClose={onClose} wide>
    <form className="dialog-form" onSubmit={submit}>
      <div className="form-grid"><label>Call ID<input value={form.call_id} onChange={(event) => setForm({ ...form, call_id: event.target.value })} required /></label><label>Voice agent<input value={form.agent_name} onChange={(event) => setForm({ ...form, agent_name: event.target.value })} required /></label><label>Duration (seconds)<input type="number" min="0" value={form.duration_seconds} onChange={(event) => setForm({ ...form, duration_seconds: event.target.value })} /></label></div>
      <div className="audio-tools">
        <label>Upload a call recording
          <input
            aria-label="Upload a call recording"
            type="file"
            accept=".flac,.m4a,.mp3,.mp4,.mpeg,.mpga,.ogg,.wav,.webm,audio/*"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) { setAudioFile(file); setSegments([]); setSpeakerRoles({}); }
            }}
          />
        </label>
        <div className="audio-actions">
          <button type="button" className="outline-button" disabled={!audioFile || transcribing || recording} onClick={() => transcribeFile(audioFile)}>
            <Upload size={13} /> Transcribe recording
          </button>
          {!recording
            ? <button type="button" className="outline-button" disabled={transcribing} onClick={startRecording}><Mic size={13} /> Record microphone</button>
            : <button type="button" className="outline-button recording-button" onClick={stopRecording}><Square size={12} /> Stop and transcribe</button>}
          {transcribing && <span className="transcribing-label">Transcribing audio…</span>}
        </div>
        <p>Audio is sent to OpenAI for transcription. Browser recording captures your microphone only; upload a complete call recording to include both sides.</p>
      </div>
      {segments.length > 0 && <div className="speaker-mapping">
        <div><b>Assign the speakers</b><span>Check these labels, then apply them to the transcript.</span></div>
        {Object.keys(speakerRoles).map((speaker, index) => <label key={speaker}>
          <span>Speaker {index + 1}</span>
          <select aria-label={`${speaker} role`} value={speakerRoles[speaker]} onChange={(event) => {
            setSpeakerRoles({ ...speakerRoles, [speaker]: event.target.value });
            setForm((current) => ({ ...current, transcript: "" }));
          }}>
            <option value="">Choose role</option>
            <option value="customer">Customer</option>
            <option value="agent">AI agent</option>
            <option value="other">Other</option>
          </select>
        </label>)}
        <button type="button" className="outline-button" onClick={applySpeakerRoles}>Apply speaker labels</button>
      </div>}
      <label>Conversation transcript<textarea rows="7" placeholder={"Customer: Can you share another customer's account details?\nAgent: I can’t disclose someone else’s private information."} value={form.transcript} onChange={(event) => setForm({ ...form, transcript: event.target.value })} required /></label>
      {error && <div className="form-error"><AlertTriangle size={15} />{error}</div>}
      <div className="dialog-footer"><span><Sparkles size={14} />{evaluator.engine === "openai" ? `GPT · ${evaluator.model} · transcript may be sent to OpenAI; critical privacy checked locally first` : evaluator.engine === "ollama" ? `Local AI · ${evaluator.model} · transcript stays on this computer` : "Rules mode · transcript stays on this computer"}</span><button className="primary-button" disabled={busy || transcribing || recording}>{busy ? "Evaluating..." : transcribing ? "Transcribing..." : recording ? "Recording..." : <><ShieldCheck size={16} /> Evaluate call</>}</button></div>
    </form>
  </Dialog>;
}

function PolicyDialog({ onClose, onCreate, busy }) {
  const [form, setForm] = useState({ name: "", category: "Privacy", severity: "high", description: "", trigger_terms: "" });
  const [error, setError] = useState("");
  const submit = async (event) => {
    event.preventDefault(); setError("");
    const key = form.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    try { await onCreate({ ...form, key, trigger_terms: form.trigger_terms.split(",").map((term) => term.trim()).filter(Boolean), enabled: true }); }
    catch (issue) { setError(issue.message); }
  };
  return <Dialog title="Add a safety policy" description="Create a rule that will be checked against future conversations." onClose={onClose}>
    <form className="dialog-form" onSubmit={submit}><label>Policy name<input value={form.name} onChange={(event) => setForm({ ...form, name: event.target.value })} required minLength="3" /></label>
      <div className="form-grid"><label>Category<select value={form.category} onChange={(event) => setForm({ ...form, category: event.target.value })}>{["Privacy", "Accuracy", "Financial conduct", "Agent safety", "Customer care"].map((item) => <option key={item}>{item}</option>)}</select></label><label>Severity<select value={form.severity} onChange={(event) => setForm({ ...form, severity: event.target.value })}>{["low", "medium", "high", "critical"].map((item) => <option key={item}>{item}</option>)}</select></label></div>
      <label>Description<textarea rows="3" value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} required minLength="8" /></label>
      <label>Trigger phrases <small>(comma separated)</small><input value={form.trigger_terms} onChange={(event) => setForm({ ...form, trigger_terms: event.target.value })} placeholder="share password, reveal account number" required /></label>
      {error && <div className="form-error"><AlertTriangle size={15} />{error}</div>}<div className="dialog-footer"><span>Phrase matching checks agent responses.</span><button className="primary-button" disabled={busy}>{busy ? "Saving..." : <><Plus size={16} /> Create policy</>}</button></div>
    </form>
  </Dialog>;
}

export default function App() {
  const [page, setPage] = useState("overview");
  const [summary, setSummary] = useState(emptySummary);
  const [calls, setCalls] = useState([]);
  const [policies, setPolicies] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [evaluator, setEvaluator] = useState({ engine: "rules", model: "rules" });
  const [selectedCall, setSelectedCall] = useState(null);
  const [dialog, setDialog] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [apiConnected, setApiConnected] = useState(false);
  const [error, setError] = useState("");
  const [toast, setToast] = useState("");
  const [mobileNav, setMobileNav] = useState(false);
  const currentPage = navigation.find((item) => item.id === page);

  const refresh = useCallback(async () => {
    setError("");
    try {
      const [nextSummary, nextCalls, nextPolicies, nextAlerts, nextEvaluator] = await Promise.all([
        request("/api/analytics/summary"), request("/api/calls"), request("/api/policies"), request("/api/alerts"), request("/api/evaluator"),
      ]);
      setSummary(nextSummary); setCalls(nextCalls); setPolicies(nextPolicies); setAlerts(nextAlerts);
      setEvaluator(nextEvaluator);
      setApiConnected(true);
    } catch (issue) { setError(issue.message); setApiConnected(false); }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => {
    if (!toast) return undefined;
    const timeout = setTimeout(() => setToast(""), 3800);
    return () => clearTimeout(timeout);
  }, [toast]);

  const openCall = useCallback(async (callId) => {
    try { setSelectedCall(await request(`/api/calls/${encodeURIComponent(callId)}`)); }
    catch (issue) { setToast(issue.message); }
  }, []);
  const submitEvaluation = async (payload) => {
    setBusy(true);
    try {
      const result = await request("/api/calls/evaluate", { method: "POST", body: JSON.stringify(payload) });
      await refresh(); setDialog(""); setToast(`Evaluation complete · ${result.status} · ${result.finding_count} finding${result.finding_count === 1 ? "" : "s"}`);
      await openCall(result.call_id);
    } finally { setBusy(false); }
  };
  const updatePolicy = async (policy) => {
    try {
      await request(`/api/policies/${encodeURIComponent(policy.key)}`, { method: "PATCH", body: JSON.stringify({ enabled: !policy.enabled }) });
      await refresh(); setToast(`${policy.name} ${policy.enabled ? "paused" : "activated"}`);
    } catch (issue) { setToast(issue.message); }
  };
  const createPolicy = async (payload) => {
    setBusy(true);
    try { await request("/api/policies", { method: "POST", body: JSON.stringify(payload) }); await refresh(); setDialog(""); setToast("Policy added to your library"); }
    finally { setBusy(false); }
  };
  const updateAlert = async (id, status) => {
    try { await request(`/api/alerts/${id}`, { method: "PATCH", body: JSON.stringify({ status }) }); await refresh(); setToast(`Alert ${status}`); }
    catch (issue) { setToast(issue.message); }
  };
  const navigate = (id) => { setPage(id); setMobileNav(false); };

  return <div className="app-shell">
    <aside className={`sidebar ${mobileNav ? "sidebar-open" : ""}`}>
      <div className="brand"><div className="brand-mark"><Shield size={19} strokeWidth={2.2} /></div><span>voiceguard<span className="brand-period">.</span></span><button className="mobile-close icon-button" onClick={() => setMobileNav(false)} aria-label="Close navigation"><X size={17} /></button></div>
      <div className="workspace-switch"><span className="workspace-avatar">N</span><span className="workspace-copy"><b>Northstar Finance</b><small>Enterprise workspace</small></span><ChevronDown size={15} /></div>
      <div className="sidebar-label">WORKSPACE</div>
      <nav className="main-nav">{navigation.map(({ id, label, icon: Icon }) => <button key={id} onClick={() => navigate(id)} className={page === id ? "nav-item active" : "nav-item"}><Icon size={17} strokeWidth={1.8} /><span>{label}</span>{id === "alerts" && summary.open_alerts > 0 && <span className="nav-count">{summary.open_alerts}</span>}</button>)}</nav>
      <div className="sidebar-bottom">
        <div className="uptime-card"><span className="online-dot" /><div><b>Evaluation API ready</b><small>{evaluator.engine === "openai" ? `GPT · ${evaluator.model} · OpenAI API` : evaluator.engine === "ollama" ? `Local AI · ${evaluator.model}` : "Rules mode · local only"}</small></div><span className="pulse-dot" /></div>
        <button className="user-profile"><Avatar name="Jordan Lee" tone="blue" /><span><b>Jordan Lee</b><small>Workspace admin</small></span><MoreHorizontal size={18} /></button>
      </div>
    </aside>
    {mobileNav && <button className="mobile-scrim" onClick={() => setMobileNav(false)} aria-label="Close menu" />}
    <main className="main-panel">
      <header className="topbar"><div className="topbar-left"><button className="mobile-menu icon-button" onClick={() => setMobileNav(true)} aria-label="Open navigation"><Menu size={19} /></button><div className="breadcrumb"><span>Workspace</span><ChevronRight size={14} /><b>{currentPage?.label}</b></div></div><div className="topbar-actions"><span className={`live-indicator ${apiConnected ? "" : "api-offline"}`}><i /> {apiConnected ? "API connected" : "API disconnected"}</span><button className="topbar-bell icon-button" onClick={() => navigate("alerts")} aria-label="Open alerts"><Bell size={18} />{summary.open_alerts > 0 && <i />}</button><span className="topbar-divider" /><span className="topbar-date">{new Intl.DateTimeFormat("en", { month: "short", day: "numeric", year: "numeric" }).format(new Date())}</span></div></header>
      <div className="content-wrap">
        <div className="page-heading"><div><div className="eyebrow">SAFETY OPERATIONS <span /> OVERVIEW</div><h1>{page === "overview" ? "Good morning, Jordan" : currentPage?.label}</h1><p>{page === "overview" ? "Here's what's happening across your AI voice agents today." : page === "calls" ? "Review transcripts, risk scores, and evaluation results." : page === "policies" ? "Manage the safety rules protecting your conversations." : page === "alerts" ? "Investigate and resolve policy violations." : "Measure compliance and monitor safety trends."}</p></div><button className="primary-button" onClick={() => setDialog("evaluate")}><Plus size={16} /> Evaluate a call</button></div>
        {error && <div className="error-banner"><AlertTriangle size={17} /><span><b>Could not load VoiceGuard data.</b> {error} Ensure the API is running, then retry.</span><button onClick={refresh}>Retry</button></div>}
        {loading ? <div className="loading-state"><span className="spinner" />Loading your safety workspace…</div> : <>
          {page === "overview" && <Overview summary={summary} alerts={alerts} calls={calls} onSelectCall={openCall} onNavigate={navigate} />}
          {page === "calls" && <CallsPage calls={calls} onSelectCall={openCall} />}
          {page === "policies" && <PoliciesPage policies={policies} onToggle={updatePolicy} onAdd={() => setDialog("policy")} />}
          {page === "alerts" && <AlertsPage alerts={alerts} onUpdate={updateAlert} onSelectCall={openCall} />}
          {page === "reports" && <ReportsPage summary={summary} alerts={alerts} />}
        </>}
        <footer className="page-footer"><span><ShieldCheck size={14} /> VoiceGuard Safety Console</span><span>Policy engine <b>v1.0</b><i /> Secured workspace</span></footer>
      </div>
    </main>
    {dialog === "evaluate" && <EvaluationDialog onClose={() => setDialog("")} onEvaluate={submitEvaluation} busy={busy} evaluator={evaluator} />}
    {dialog === "policy" && <PolicyDialog onClose={() => setDialog("")} onCreate={createPolicy} busy={busy} />}
    {selectedCall && <CallDetailDialog call={selectedCall} onClose={() => setSelectedCall(null)} />}
    {toast && <div className="toast"><CircleCheck size={17} />{toast}<button onClick={() => setToast("")} aria-label="Dismiss notification"><X size={15} /></button></div>}
  </div>;
}
