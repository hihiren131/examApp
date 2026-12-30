"use client";
import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { PublicCatalogue, StudentPortal, type CatalogueTarget } from "./components/Catalogue";
import StaffDashboard from "./components/StaffDashboard";
import SignupForm from "./components/SignupForm";
import { Captcha, PasswordRecovery, SecurityAdmin, SecuritySettings } from "./components/AuthSecurity";
import PaymentAdmin from "./components/PaymentAdmin";

type Role = "admin" | "teacher" | "student";
type User = { id: number; email: string; username: string | null; role: Role };
const roles: Role[] = ["admin", "teacher", "student"];
const labels: Record<Role, string> = { admin: "Admin", teacher: "Teacher", student: "Student" };
type UserColumn = "id" | "username" | "email" | "role" | "actions";
const userColumnLabels: Record<UserColumn,string> = {
  id:"User ID", username:"Username", email:"Email", role:"Role", actions:"Actions",
};
const userColumnOptions: UserColumn[] = ["id","username","email","role","actions"];
const defaultUserColumns: UserColumn[] = ["username","email","role","actions"];
const userColumnsStorageKey = "examapp.admin.user-columns.v1";

function AdminDashboard({ user }: { user: User }) {
  const [users, setUsers] = useState<User[]>([]);
  const [email, setEmail] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState<Role>("student");
  const [createOpen, setCreateOpen] = useState(false);
  const [columnOpen, setColumnOpen] = useState(false);
  const [visibleColumns, setVisibleColumns] = useState<UserColumn[]>(defaultUserColumns);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState("");
  const [notice, setNotice] = useState<{ message: string; error: boolean } | null>(null);
  const [editing, setEditing] = useState<User | null>(null);
  const [editEmail, setEditEmail] = useState("");
  const [editUsername, setEditUsername] = useState("");
  const [editRole, setEditRole] = useState<Role>("student");
  const [editPassword, setEditPassword] = useState("");
  const [removing, setRemoving] = useState<User | null>(null);
  const roleOrder: Record<Role, number> = {admin:0, teacher:1, student:2};
  const orderedUsers = [...users].sort((a,b)=>roleOrder[a.role]-roleOrder[b.role] || a.email.localeCompare(b.email));
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(userColumnsStorageKey);
      if (raw) {
        const stored: unknown = JSON.parse(raw);
        if (Array.isArray(stored)) {
          const safe = userColumnOptions.filter(column=>stored.includes(column));
          if (safe.length) setVisibleColumns(safe);
        }
      }
    } catch { /* Private browsing or invalid preferences: keep the defaults. */ }
  }, []);
  function toggleColumn(column:UserColumn) {
    setVisibleColumns(current=>{
      if(current.includes(column)&&current.length===1)return current;
      const next=userColumnOptions.filter(c=>c===column?!current.includes(column):current.includes(c));
      try { window.localStorage.setItem(userColumnsStorageKey,JSON.stringify(next)); }
      catch { /* Preference still works for this session. */ }
      return next;
    });
  }
  function closeCreate() {
    if(busy)return;
    setCreateOpen(false);setPassword("");setNotice(null);
  }
  function beginEdit(account:User) {
    setRemoving(null);setEditing(account);setEditEmail(account.email);
    setEditUsername(account.username||"");setEditRole(account.role);setEditPassword("");setNotice(null);
  }
  async function saveEdit(event:FormEvent<HTMLFormElement>) {
    event.preventDefault();if(!editing||busy)return;
    setBusy(true);setNotice(null);
    try {
      const account=await api<User>(`/admin/users/${editing.id}`,{
        method:"PUT",body:JSON.stringify({email:editEmail,username:editUsername.trim()||null,
          role:editRole,...(editPassword?{password:editPassword}:{})})
      });
      setEditing(null);setEditPassword("");
      setNotice({message:`Updated account ${account.email}.`,error:false});
      await loadUsers();
    } catch(error){setNotice({message:error instanceof Error?error.message:"Unable to update account.",error:true});}
    finally {setBusy(false);}
  }
  async function confirmDelete() {
    if(!removing||busy)return;
    setBusy(true);setNotice(null);
    try {
      await api(`/admin/users/${removing.id}`,{method:"DELETE"});
      setNotice({message:`Deleted account ${removing.email}.`,error:false});
      setRemoving(null);await loadUsers();
    } catch(error){setNotice({message:error instanceof Error?error.message:"Unable to delete account.",error:true});}
    finally {setBusy(false);}
  }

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
      setCreateOpen(false);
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
    <SecurityAdmin/>
    <PaymentAdmin/>
    <section className="section-card admin-users-section">
      <div className="admin-users-toolbar">
        <div className="section-heading"><h2>Users</h2><span className="count">{users.length}</span></div>
        <div className="admin-user-actions">
          <button type="button" className="secondary" onClick={()=>setColumnOpen(v=>!v)} aria-expanded={columnOpen} aria-controls="user-column-options">Columns</button>
          <button type="button" className="secondary" onClick={()=>void loadUsers()} disabled={loading||busy}>Refresh</button>
          <button type="button" className="primary" onClick={()=>{setCreateOpen(true);setColumnOpen(false);setNotice(null);}}>+ Create User</button>
        </div>
      </div>
      {columnOpen && <fieldset className="admin-column-picker" id="user-column-options">
        <legend>Choose visible columns</legend>
        {userColumnOptions.map(column=><label key={column} className="admin-column-option">
          <input type="checkbox" checked={visibleColumns.includes(column)} disabled={visibleColumns.length===1&&visibleColumns.includes(column)} onChange={()=>toggleColumn(column)}/>
          <span>{userColumnLabels[column]}</span>
        </label>)}
        <button type="button" className="secondary" onClick={()=>{setVisibleColumns(defaultUserColumns);try{window.localStorage.setItem(userColumnsStorageKey,JSON.stringify(defaultUserColumns));}catch{/* optional storage */}}}>Restore defaults</button>
      </fieldset>}
      {notice && !createOpen && <p className={notice.error ? "message" : "message success"} role={notice.error ? "alert" : "status"}>{notice.message}</p>}
      {loading ? <p className="sub" role="status">Loading users…</p> : listError ? <p className="message" role="alert">{listError}</p> :
        <div className="table-scroll"><table className="admin-user-table"><thead><tr>{visibleColumns.map(column=><th key={column} scope="col">{userColumnLabels[column]}</th>)}</tr></thead><tbody>
          {orderedUsers.map(account=><tr key={account.id}>{visibleColumns.map(column=><td key={column}>
            {column==="id"?account.id:column==="username"?(account.username||"—"):column==="email"?<>{account.email}{account.id===user.id&&<small className="you"> (you)</small>}</>:column==="role"?<span className={`role-badge ${account.role}`}>{labels[account.role]}</span>:
            <div className="admin-user-actions"><button type="button" className="secondary" disabled={busy} onClick={()=>beginEdit(account)}>Edit</button><button type="button" className="secondary" disabled={busy||account.id===user.id} onClick={()=>{setEditing(null);setRemoving(account);setNotice(null);}}>Delete</button></div>}
          </td>)}</tr>)}
        </tbody></table>{users.length===0&&<p className="sub">No accounts found.</p>}</div>}
      {createOpen && <div className="admin-modal-backdrop">
        <div className="admin-create-dialog" role="dialog" aria-modal="true" aria-labelledby="create-user-title" onKeyDown={event=>{
          if(event.key==="Escape"){event.stopPropagation();closeCreate();return;}
          if(event.key==="Tab"){
            const controls=Array.from(event.currentTarget.querySelectorAll<HTMLElement>('button:not([disabled]),input:not([disabled]),select:not([disabled])'));
            const first=controls[0],last=controls[controls.length-1];
            if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}
            else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
          }
        }}>
          <div className="admin-modal-heading"><h2 id="create-user-title">Create User</h2><button type="button" className="secondary" aria-label="Close Create User dialog" disabled={busy} onClick={closeCreate}>✕</button></div>
          <p className="sub">Create an Admin, Teacher or Student account.</p>
          <form onSubmit={createUser}>
            <label htmlFor="new-role">Account role</label>
            <select id="new-role" value={role} onChange={e=>setRole(e.target.value as Role)} disabled={busy}>{roles.map(r=><option key={r} value={r}>{labels[r]}</option>)}</select>
            <label htmlFor="new-username">Username (optional)</label>
            <input id="new-username" type="text" autoComplete="off" autoFocus placeholder="e.g. student01" value={username} onChange={e=>setUsername(e.target.value)} minLength={3} maxLength={64} pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{2,63}" disabled={busy}/>
            <label htmlFor="new-email">Email address</label>
            <input id="new-email" type="email" placeholder="name@example.com" value={email} onChange={e=>setEmail(e.target.value)} required disabled={busy}/>
            <label htmlFor="new-password">Initial password</label>
            <input id="new-password" type="password" autoComplete="new-password" placeholder="At least 8 characters" value={password} onChange={e=>setPassword(e.target.value)} minLength={8} maxLength={128} required disabled={busy}/>
            {notice&&<p className={notice.error?"message":"message success"} role={notice.error?"alert":"status"}>{notice.message}</p>}
            <div className="admin-user-actions admin-modal-footer">
              <button type="button" className="secondary" onClick={closeCreate} disabled={busy}>Cancel</button>
              <button type="submit" className="primary" disabled={busy}>{busy?"Creating…":"Create User"}</button>
            </div>
          </form>
        </div>
      </div>}
        {editing && <form className="admin-edit-form" onSubmit={saveEdit}>
          <h3>Edit account: {editing.username||editing.email}</h3>
          <p className="sub">Update the account or assign a new password. Existing exam data is retained.</p>
          <label htmlFor="edit-email">Email</label><input id="edit-email" type="email" value={editEmail} onChange={e=>setEditEmail(e.target.value)} required disabled={busy}/>
          <label htmlFor="edit-username">Username (optional)</label><input id="edit-username" value={editUsername} onChange={e=>setEditUsername(e.target.value)} minLength={3} maxLength={64} pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{2,63}" disabled={busy}/>
          <label htmlFor="edit-role">Role</label><select id="edit-role" value={editRole} onChange={e=>setEditRole(e.target.value as Role)} disabled={busy||editing.id===user.id}>{roles.map(r=><option key={r} value={r}>{labels[r]}</option>)}</select>
          <label htmlFor="edit-password">New password (optional, at least 12 characters)</label>
          <input id="edit-password" type="password" value={editPassword} onChange={e=>setEditPassword(e.target.value)} minLength={12} maxLength={128} autoComplete="new-password" placeholder="Leave blank to keep current password" disabled={busy||editing.id===user.id}/>
          <div className="admin-user-actions"><button type="submit" className="primary" disabled={busy}>{busy?"Saving…":"Save changes"}</button><button type="button" className="secondary" disabled={busy} onClick={()=>{setEditing(null);setEditPassword("");}}>Cancel</button></div>
        </form>}
        {removing && <div className="admin-edit-form" role="group" aria-label="Confirm account deletion">
          <h3>Delete {removing.username||removing.email}?</h3>
          <p>This action permanently deletes the account. Accounts with exams, attempts or enrollments cannot be deleted.</p>
          <div className="admin-user-actions"><button className="primary" disabled={busy} onClick={()=>void confirmDelete()}>Confirm delete</button><button className="secondary" disabled={busy} onClick={()=>setRemoving(null)}>Cancel</button></div>
        </div>}
    </section>
  </>;
}

export default function Home() {
  const [user, setUser] = useState<User | null>(null);
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [checking, setChecking] = useState(true);
  const [signup, setSignup] = useState(false);
  const [showAuth,setShowAuth]=useState(false);
  const [catalogueTarget,setCatalogueTarget]=useState<CatalogueTarget|null>(null);
  const [recovery, setRecovery] = useState(false);
  const [settings, setSettings] = useState<SecuritySettings | null>(null);
  const [settingsError, setSettingsError] = useState(false);
  const [captchaToken, setCaptchaToken] = useState("");
  const [captchaReset, setCaptchaReset] = useState(0);
  async function loadSettings() {
    setSettingsError(false);
    try { setSettings(await api<SecuritySettings>("/auth/security-settings")); }
    catch { setSettingsError(true); setSettings(null); }
  }
  const [signupNotice, setSignupNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    api<User>("/auth/me").then(setUser).catch(() => setUser(null)).finally(() => setChecking(false));
    void loadSettings();
  }, []);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setMessage(""); setSignupNotice(""); setBusy(true);
    try {
      setUser(await api<User>("/auth/login", { method: "POST", body: JSON.stringify({ identifier, password, captcha_token: captchaToken || null }) }));
      setPassword("");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Unable to sign in."); void loadSettings(); }
    finally { setBusy(false); setCaptchaToken(""); setCaptchaReset(v => v + 1); }
  }

  async function logout() {
    setBusy(true); setMessage("");
    try { await api("/auth/logout", { method: "POST" }); setUser(null); setCatalogueTarget(null); setShowAuth(false); setSignup(false); setRecovery(false); setPassword(""); void loadSettings(); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Unable to log out."); }
    finally { setBusy(false); }
  }

  if(!checking&&!user&&!showAuth)return <PublicCatalogue onLogin={target=>{setCatalogueTarget(target??null);setShowAuth(true);setSignup(false);setRecovery(false);void loadSettings();}} onSignup={()=>{setCatalogueTarget(null);setShowAuth(true);setSignup(true);setRecovery(false);void loadSettings();}}/>;
  return <main className="page">
    <section className={`panel ${user?.role === "student" ? "student-panel" : user ? "staff-panel" : signup ? "signup-panel" : ""}`}>
      <header className="header">
        <div className="brand"><div className="brandIcon">E</div><span>exam<span className="brandAccent">App</span></span></div>
        {user && <button className="secondary" onClick={logout} disabled={busy}>{busy ? "Please wait…" : "Log out"}</button>}
      </header>
      {checking ? <div className="content"><p role="status">Checking your session…</p></div> :
      user ? <div className="content">
        <div className="signed-in"><span className="role-badge" >{labels[user.role]}</span><span>{user.username || user.email}</span></div>
        {user.role === "student" ? <StudentPortal name={user.username||user.email} target={catalogueTarget}/> : <StaffDashboard role={user.role} users={user.role === "admin" ? <AdminDashboard user={user}/> : undefined}/>}
        {message && <p className="message" role="alert">{message}</p>}
      </div> :
      !settings ? <div className="content"><p role="status">{settingsError ? "Could not load security settings." : "Loading security settings…"}</p>{settingsError && <button className="secondary" onClick={loadSettings}>Retry</button>}</div> :
      recovery ? <PasswordRecovery settings={settings} onBack={() => { setRecovery(false); void loadSettings(); }}/> :
      signup ? <SignupForm settings={settings} onBack={() => { setSignup(false); setMessage(""); void loadSettings(); }} onSuccess={newUsername => {
        setSignup(false); setIdentifier(newUsername); setPassword(""); setMessage("");
        setSignupNotice("Your student account is ready. Sign in to continue.");
      }}/> :
      <div className="content">
        <h1>Sign in</h1>
        <p className="sub">Enter your username or email and password to continue.</p>
        <form onSubmit={login}>
          <label htmlFor="identifier">Username or email</label>
          <input id="identifier" type="text" autoComplete="username" placeholder="Username or email" value={identifier} onChange={e => setIdentifier(e.target.value)} maxLength={320} required disabled={busy}/>
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" placeholder="Enter your password" value={password} onChange={e => setPassword(e.target.value)} minLength={1} maxLength={128} required disabled={busy}/>
          <Captcha settings={settings} action="login" onToken={setCaptchaToken} reset={captchaReset}/>
          <button className="primary" disabled={busy || (settings.enable_captcha && !captchaToken)}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
        {message && <p className="message" role="alert">{message}</p>}
        {signupNotice && <p className="message success" role="status">{signupNotice}</p>}
        {settings.enable_otp && <p className="switch"><button type="button" className="link" disabled={busy} onClick={() => { setRecovery(true); setMessage(""); setPassword(""); setCaptchaToken(""); }}>Forgot password?</button></p>}
        <p className="switch">Need an account? <button type="button" className="link" onClick={() => { setSignup(true); setMessage(""); setPassword(""); setSignupNotice(""); setCaptchaToken(""); void loadSettings(); }} disabled={busy}>Create a student account</button></p>
      </div>}
      {!checking&&!user&&<button className="catalogue-text catalogue-back" onClick={()=>{setShowAuth(false);setCatalogueTarget(null);setSignup(false);setRecovery(false);setPassword("");setMessage("");setSignupNotice("");setCaptchaToken("");}}>← Back to home</button>}
    </section>
  </main>;
}
