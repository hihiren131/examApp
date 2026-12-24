"use client";
import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import StudentExams from "./components/StudentExams";
import StaffDashboard from "./components/StaffDashboard";

type Role = "admin" | "teacher" | "student";
type User = { id: number; email: string; username: string | null; role: Role };
const roles: Role[] = ["admin", "teacher", "student"];
const labels: Record<Role, string> = { admin: "Admin", teacher: "Teacher", student: "Student" };

function AdminDashboard({ user }: { user: User }) {
  const [users, setUsers] = useState<User[]>([]);
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("student");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [notice, setNotice] = useState<{ message: string; error: boolean } | null>(null);

  async function loadUsers() {
    setLoading(true);
    setListError("");
    try { setUsers(await api<User[]>("/admin/users")); }
    catch (error) { setListError(error instanceof Error ? error.message : "Could not load accounts."); }
    finally { setLoading(false); }
  }

  useEffect(() => { void loadUsers(); }, []);

  async function createUser(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setNotice(null);
    try {
      const created = await api<User>("/admin/users", {
        method: "POST", body: JSON.stringify({ email, username: username.trim() || null, password, role }),
      });
      setNotice({ message: `${labels[created.role]} account created for ${created.email}.`, error: false });
      setEmail(""); setUsername(""); setPassword(""); setRole("student");
      await loadUsers();
    } catch (error) {
      setNotice({ message: error instanceof Error ? error.message : "Could not create account.", error: true });
    } finally { setBusy(false); }
  }

  return <>
    <div className="intro">
      <h1>User management</h1>
      <p className="sub">Create and view admin, teacher and student accounts.</p>
    </div>
    <div className="admin-grid">
      <section className="section-card">
        <h2>Create account</h2>
        <form onSubmit={createUser}>
          <label htmlFor="new-role">Account role</label>
          <select id="new-role" value={role} onChange={e => setRole(e.target.value as Role)} disabled={busy}>
            {roles.map(r => <option key={r} value={r}>{labels[r]}</option>)}
          </select>
          <label htmlFor="new-username">Username (optional)</label>
          <input id="new-username" type="text" autoComplete="off" placeholder="e.g. student01" value={username} onChange={e => setUsername(e.target.value)} minLength={3} maxLength={64} pattern="[A-Za-z0-9][A-Za-z0-9_.\-]{2,63}" disabled={busy}/>
          <label htmlFor="new-email">Email address</label>
          <input id="new-email" type="email" placeholder="name@example.com" value={email} onChange={e => setEmail(e.target.value)} required disabled={busy} />
          <label htmlFor="new-password">Initial password</label>
          <input id="new-password" type="password" autoComplete="new-password" placeholder="At least 8 characters" value={password} onChange={e => setPassword(e.target.value)} minLength={8} maxLength={128} required disabled={busy}/>
          <button className="primary" disabled={busy}>{busy ? "Creating…" : "Create user"}</button>
        </form>
        {notice && <p className={notice.error ? "message" : "message success"} role={notice.error ? "alert" : "status"}>{notice.message}</p>}
      </section>
      <section className="section-card">
        <div className="section-heading"><h2>Accounts</h2><span className="count">{users.length}</span><button className="link refresh" onClick={loadUsers} disabled={loading}>Refresh</button></div>
        {loading ? <p className="sub" role="status">Loading accounts…</p> : listError ? <p className="message" role="alert">{listError}</p> :
          <div className="table-scroll"><table><thead><tr><th>Username</th><th>Email</th><th>Role</th></tr></thead><tbody>
            {users.map(account => <tr key={account.id}><td>{account.username || "—"}</td><td>{account.email}{account.id === user.id && <small className="you"> (you)</small>}</td><td><span className={`role-badge ${account.role}`}>{labels[account.role]}</span></td></tr>)}
          </tbody></table>{users.length === 0 && <p className="sub">No accounts found.</p>}</div>}
      </section>
    </div>
  </>;
}

export default function Home() {
  const [role, setRole] = useState<Role>("student");
  const [user, setUser] = useState<User | null>(null);
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [checking, setChecking] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    api<User>("/auth/me").then(setUser).catch(() => setUser(null)).finally(() => setChecking(false));
  }, []);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMessage(""); setBusy(true);
    try {
      setUser(await api<User>("/auth/login", { method: "POST", body: JSON.stringify({ identifier, password, role }) }));
      setPassword("");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Unable to sign in."); }
    finally { setBusy(false); }
  }

  async function logout() {
    setBusy(true); setMessage("");
    try { await api("/auth/logout", { method: "POST" }); setUser(null); setPassword(""); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Unable to log out."); }
    finally { setBusy(false); }
  }

  return <main className="page">
    <section className={`panel ${user?.role === "student" ? "student-panel" : user ? "staff-panel" : ""}`}>
      <header className="header">
        <div className="brand"><div className="brandIcon">E</div><span>exam<span className="brandAccent">App</span></span></div>
        {user && <button className="secondary" onClick={logout} disabled={busy}>{busy ? "Please wait…" : "Log out"}</button>}
      </header>
      {checking ? <div className="content"><p role="status">Checking your session…</p></div> :
      user ? <div className="content">
        <div className="signed-in"><span className="role-badge" >{labels[user.role]}</span><span>{user.username || user.email}</span></div>
        {user.role === "student" ? <StudentExams/> : <StaffDashboard role={user.role} users={user.role === "admin" ? <AdminDashboard user={user}/> : undefined}/>}
        {message && <p className="message" role="alert">{message}</p>}
      </div> :
      <div className="content">
        <h1>Sign in</h1>
        <p className="sub">Choose your account type to continue.</p>
        <div className="roles" aria-label="Account type">{roles.map(r =>
          <button type="button" className={role === r ? "role selected" : "role"} key={r} aria-pressed={role === r} disabled={busy} onClick={() => {setRole(r); setPassword(""); setMessage("");}}>{labels[r]}</button>
        )}</div>
        <form onSubmit={login}>
          <label htmlFor="identifier">Username or email</label>
          <input id="identifier" type="text" autoComplete="username" placeholder="Username or email" value={identifier} onChange={e => setIdentifier(e.target.value)} maxLength={320} required disabled={busy}/>
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" placeholder="Enter your password" value={password} onChange={e => setPassword(e.target.value)} minLength={1} maxLength={128} required disabled={busy}/>
          <button className="primary" disabled={busy}>{busy ? "Signing in…" : `Sign in as ${labels[role]}`}</button>
        </form>
        {message && <p className="message" role="alert">{message}</p>}
        <p className="switch">Need an account? Contact your administrator.</p>
      </div>}
    </section>
  </main>;
}
