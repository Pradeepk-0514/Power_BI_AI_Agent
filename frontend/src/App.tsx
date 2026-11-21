import { FormEvent, ReactNode, useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes, useNavigate } from "react-router-dom";
import {
  BarChart3, Bot, Download, FileSpreadsheet, Gauge, History,
  LayoutDashboard, Settings, Upload, UserRound,
} from "lucide-react";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { api } from "./api";

type Chart = {
  title: string;
  visual_type: string;
  x_axis: { field: string };
  y_axis: { field: string };
  data?: Array<Record<string, unknown>>;
};

type Analysis = {
  status: string;
  clarification: Array<{ message: string }>;
  kpis: Array<{ name: string; aggregation: string }>;
  insights: Array<{ insight: string; type: string }>;
  charts: Chart[];
};

const nav = [
  { to: "/", label: "Overview", icon: LayoutDashboard },
  { to: "/upload", label: "Datasets", icon: Upload },
  { to: "/analytics", label: "AI Analytics", icon: Bot },
  { to: "/dashboard", label: "Dashboard", icon: BarChart3 },
  { to: "/insights", label: "Insights", icon: Gauge },
  { to: "/export", label: "Power BI Export", icon: Download },
  { to: "/history", label: "History", icon: History },
  { to: "/settings", label: "Settings", icon: Settings },
];

function Shell({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const rawUser = localStorage.getItem("user");
  const user = rawUser ? JSON.parse(rawUser) : null;
  const logout = () => {
    localStorage.clear();
    sessionStorage.clear();
    navigate("/login");
  };
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark">P</div><div><strong>Power BI</strong><span>AI Agent</span></div></div>
        <nav>{nav.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.to === "/"}>
            <item.icon size={18} />{item.label}
          </NavLink>
        ))}</nav>
        <button className="profile" onClick={logout}>
          <span><UserRound size={18} /></span>
          <div><strong>{user?.name || "Demo User"}</strong><small>Sign out</small></div>
        </button>
      </aside>
      <main>{children}</main>
    </div>
  );
}

function Protected({ children }: { children: ReactNode }) {
  return localStorage.getItem("access_token") || sessionStorage.getItem("demo")
    ? <Shell>{children}</Shell>
    : <Navigate to="/login" replace />;
}

function Login() {
  const navigate = useNavigate();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    try {
      const path = mode === "login" ? "/api/auth/login" : "/api/auth/register";
      const body = mode === "login" ? { email, password } : { name, email, password };
      const response = await api.post(path, body);
      localStorage.setItem("access_token", response.data.access_token);
      localStorage.setItem("user", JSON.stringify(response.data.user));
      navigate("/");
    } catch (caught) {
      const detail = (caught as { response?: { data?: { detail?: string } } }).response?.data?.detail;
      setError(detail || "Unable to continue");
    }
  };

  return (
    <div className="login-page">
      <form className="login-card" onSubmit={submit}>
        <div className="brand-mark large">P</div>
        <h1>{mode === "login" ? "Welcome back" : "Create account"}</h1>
        <p>Turn your data into decisions.</p>
        {mode === "register" && <label>Full name<input value={name} onChange={(e) => setName(e.target.value)} required /></label>}
        <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
        <label>Password<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} /></label>
        {error && <div className="error">{error}</div>}
        <button className="primary" type="submit">{mode === "login" ? "Sign in" : "Create account"}</button>
        <button className="text-button" type="button" onClick={() => setMode(mode === "login" ? "register" : "login")}>
          {mode === "login" ? "New here? Create an account" : "Already registered? Sign in"}
        </button>
        <button className="text-button" type="button" onClick={() => { sessionStorage.setItem("demo", "1"); navigate("/"); }}>
          Continue without account
        </button>
      </form>
    </div>
  );
}

function Overview() {
  const navigate = useNavigate();
  return (
    <div className="page">
      <header className="page-header"><div><p className="eyebrow">Workspace</p><h1>Good morning</h1></div><button className="primary" onClick={() => navigate("/upload")}><Upload size={17} />Upload dataset</button></header>
      <section className="metric-grid">
        <article><span>Datasets</span><strong>—</strong><small>Ready for analysis</small></article>
        <article><span>Projects</span><strong>—</strong><small>Power BI exports</small></article>
        <article><span>Insights</span><strong>—</strong><small>Evidence-backed findings</small></article>
        <article><span>Dashboards</span><strong>—</strong><small>Saved workspaces</small></article>
      </section>
      <section className="content-grid">
        <article className="panel"><div className="panel-title"><div><p>AI workspace</p><h2>Ask a question about your data</h2></div></div><button className="primary" onClick={() => navigate("/analytics")}>Open analytics</button></article>
        <article className="panel"><div className="panel-title"><div><p>Recent activity</p><h2>No activity yet</h2></div></div><p className="muted">Upload a dataset to begin your first analysis.</p></article>
      </section>
    </div>
  );
}

function UploadPage() {
  const [file, setFile] = useState<File | null>(null);
  const [datasetId, setDatasetId] = useState("");
  const [filename, setFilename] = useState("");
  const [error, setError] = useState("");

  const upload = async (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    setError("");
    const form = new FormData();
    form.append("file", file);
    try {
      const response = await api.post("/api/upload", form);
      setDatasetId(response.data.dataset_id);
      setFilename(response.data.filename);
      localStorage.setItem("dataset_id", response.data.dataset_id);
    } catch (caught) {
      const detail = (caught as { response?: { data?: { detail?: string } } }).response?.data?.detail;
      setError(detail || "Upload failed");
    }
  };

  const analyze = async () => {
    if (datasetId) await api.post(`/api/dataset/${datasetId}/analyze`);
  };

  return (
    <div className="page">
      <header className="page-header"><div><p className="eyebrow">Data management</p><h1>Upload a dataset</h1></div></header>
      <form className="upload-panel" onSubmit={upload}>
        <label className="drop-zone"><FileSpreadsheet size={34} /><strong>{file ? file.name : "Choose a CSV or Excel file"}</strong><span>CSV, XLS, or XLSX</span><input type="file" accept=".csv,.xlsx,.xls" onChange={(e) => setFile(e.target.files?.[0] || null)} /></label>
        {error && <div className="error">{error}</div>}
        <button className="primary" type="submit" disabled={!file}>Upload dataset</button>
        {datasetId && <div className="success-row"><span>Uploaded: {filename}</span><button type="button" className="secondary" onClick={analyze}>Analyze dataset</button></div>}
      </form>
    </div>
  );
}

function Analytics() {
  const [datasetId, setDatasetId] = useState(localStorage.getItem("dataset_id") || "");
  const [prompt, setPrompt] = useState("");
  const [answer, setAnswer] = useState<Analysis | null>(null);
  const [loading, setLoading] = useState(false);

  const run = async (event: FormEvent) => {
    event.preventDefault();
    if (!datasetId || !prompt) return;
    setLoading(true);
    try {
      const response = await api.post("/api/analytics/orchestrate", { dataset_id: datasetId, prompt });
      setAnswer(response.data);
    } catch (caught) {
      setAnswer(null);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="page">
      <header className="page-header"><div><p className="eyebrow">AI workspace</p><h1>Analytics assistant</h1></div></header>
      <section className="chat-layout">
        <aside className="chat-sidebar"><label>Dataset ID<input value={datasetId} onChange={(e) => setDatasetId(e.target.value)} /></label><p>Ask for trends, comparisons, KPIs, or summaries.</p></aside>
        <div className="chat-main">
          {answer && <div className="answer-card">{answer.status === "needs_clarification"
            ? <div className="error">{answer.clarification.map((item) => item.message).join(" ")}</div>
            : <><h3>Analysis complete</h3><div className="kpi-row">{answer.kpis.map((kpi) => <article key={kpi.name}><span>{kpi.name}</span><strong>{kpi.aggregation}</strong></article>)}</div>{answer.insights.map((item, index) => <p key={index}>• {item.insight}</p>)}</>}
          </div>}
          <form className="chat-form" onSubmit={run}><input value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="Analyze sales performance..." /><button className="primary" disabled={loading}>{loading ? "Analyzing..." : "Send"}</button></form>
        </div>
      </section>
    </div>
  );
}

function DashboardPage() {
  const [datasetId] = useState(localStorage.getItem("dataset_id") || "");
  const [charts, setCharts] = useState<Chart[]>([]);
  const [status, setStatus] = useState("");
  const generate = async () => {
    if (!datasetId) return;
    const response = await api.post("/api/analytics/orchestrate", { dataset_id: datasetId, prompt: "Analyze sales performance and compare regions" });
    setCharts(response.data.charts || []);
  };
  const save = async () => {
    await api.post("/api/dashboards", { dataset_id: datasetId, title: "AI Generated Dashboard", configuration: { charts } });
    setStatus("Dashboard saved");
  };
  return (
    <div className="page">
      <header className="page-header"><div><p className="eyebrow">Interactive dashboard</p><h1>Performance overview</h1></div><div className="button-row"><button className="secondary" onClick={generate}>Generate</button><button className="primary" onClick={save}>Save</button></div></header>
      {status && <div className="success-row">{status}</div>}
      <section className="chart-grid">
        {charts.map((chart, index) => (
          <article className="panel" key={`${chart.title}-${index}`}><h3>{chart.title}</h3>{(chart.data?.length || 0) > 0
            ? <ResponsiveContainer width="100%" height={280}>{chart.visual_type === "line_chart"
              ? <LineChart data={chart.data}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey={chart.x_axis.field} /><YAxis /><Tooltip /><Line type="monotone" dataKey={chart.y_axis.field} stroke="#7c5cff" /></LineChart>
              : <BarChart data={chart.data}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey={chart.x_axis.field} /><YAxis /><Tooltip /><Bar dataKey={chart.y_axis.field} fill="#7c5cff" /></BarChart>}</ResponsiveContainer>
            : <p className="muted">Generate a dashboard to load chart data.</p>}</article>
        ))}
        {charts.length === 0 && <article className="panel empty"><BarChart3 size={30} /><h3>Build your first dashboard</h3><p className="muted">Select a dataset and generate the dashboard.</p></article>}
      </section>
    </div>
  );
}

function InsightsPage() {
  const [insights, setInsights] = useState<Array<{ insight: string; type: string }>>([]);
  const generate = async () => {
    const datasetId = localStorage.getItem("dataset_id");
    if (!datasetId) return;
    const response = await api.post("/api/analytics/orchestrate", { dataset_id: datasetId, prompt: "Find sales trends and performance comparisons" });
    setInsights(response.data.insights || []);
  };
  return <div className="page"><header className="page-header"><div><p className="eyebrow">Recommendations</p><h1>Insights</h1></div><button className="primary" onClick={generate}>Discover insights</button></header><section className="insight-list">{insights.map((item, index) => <article className="panel" key={index}><span className="tag">{item.type || "Insight"}</span><p>{item.insight}</p></article>)}{insights.length === 0 && <article className="panel empty"><Gauge size={30} /><h3>No insights yet</h3><p className="muted">Run discovery against an analyzed dataset.</p></article>}</section></div>;
}

function ExportPage() {
  const [datasetId, setDatasetId] = useState(localStorage.getItem("dataset_id") || "");
  const [prompt, setPrompt] = useState("Create a sales performance dashboard");
  const [status, setStatus] = useState("");
  const generate = async () => {
    setStatus("Generating project...");
    const response = await api.post("/api/powerbi/project", { dataset_id: datasetId, prompt });
    const projectName = response.data.project_name;
    localStorage.setItem("project_name", projectName);
    const validation = await api.get(`/api/powerbi/project/${projectName}/validate`);
    setStatus(validation.data.valid ? "Generated and structurally validated" : "Generated with missing files");
  };
  const download = () => {
    const projectName = localStorage.getItem("project_name");
    if (projectName) window.open(`${api.defaults.baseURL}/api/powerbi/project/${projectName}/download`, "_blank");
  };
  return <div className="page"><header className="page-header"><div><p className="eyebrow">Power BI</p><h1>Project export</h1></div></header><section className="panel export-panel"><label>Dataset ID<input value={datasetId} onChange={(e) => setDatasetId(e.target.value)} /></label><label>Dashboard prompt<textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} /></label><div className="button-row"><button className="primary" onClick={generate}><Download size={17} />Generate project</button><button className="secondary" onClick={download}>Download ZIP</button></div>{status && <div className="success-row">{status}</div>}</section></div>;
}

function HistoryPage() {
  const [dashboards, setDashboards] = useState<Array<{ dashboard_id: number; title: string; created_at: string }>>([]);
  useEffect(() => { api.get("/api/dashboards").then((response) => setDashboards(response.data)).catch(() => setDashboards([])); }, []);
  return <div className="page"><header className="page-header"><div><p className="eyebrow">Saved work</p><h1>Project history</h1></div></header><section className="history-list">{dashboards.map((item) => <article className="panel" key={item.dashboard_id}><div><strong>{item.title}</strong><span>{new Date(item.created_at).toLocaleString()}</span></div><button className="secondary">Open</button></article>)}{dashboards.length === 0 && <article className="panel empty"><History size={30} /><h3>No saved projects</h3></article>}</section></div>;
}

function SettingsPage() {
  return <div className="page"><header className="page-header"><div><p className="eyebrow">Configuration</p><h1>Settings</h1></div></header><section className="settings-grid"><article className="panel"><h3>API connection</h3><p className="muted">Configured through VITE_API_URL.</p></article><article className="panel"><h3>LLM provider</h3><p className="muted">Configure LLM_PROVIDER and provider credentials on the backend.</p></article><article className="panel"><h3>Storage</h3><p className="muted">Datasets are stored in the configured backend uploads directory.</p></article></section></div>;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/" element={<Protected><Overview /></Protected>} />
      <Route path="/upload" element={<Protected><UploadPage /></Protected>} />
      <Route path="/analytics" element={<Protected><Analytics /></Protected>} />
      <Route path="/dashboard" element={<Protected><DashboardPage /></Protected>} />
      <Route path="/insights" element={<Protected><InsightsPage /></Protected>} />
      <Route path="/export" element={<Protected><ExportPage /></Protected>} />
      <Route path="/history" element={<Protected><HistoryPage /></Protected>} />
      <Route path="/settings" element={<Protected><SettingsPage /></Protected>} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
