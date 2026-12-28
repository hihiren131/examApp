"use client";
import { FormEvent, useEffect, useRef, useState } from "react";
import Script from "next/script";
import { api } from "@/lib/api";

export type SecuritySettings = {
  enable_otp: boolean;
  enable_captcha: boolean;
  captcha_site_key: string;
};
type AdminSecurity = SecuritySettings & { otp_configured: boolean; captcha_configured: boolean };

type Turnstile = {
  render: (container: HTMLElement, options: {
    sitekey: string; action: string; callback: (token: string) => void;
    "expired-callback": () => void; "error-callback": () => void; theme: string;
  }) => string;
  remove: (id: string) => void;
};
declare global {
  interface Window { turnstile?: Turnstile }
}

export function Captcha({ settings, action, onToken, reset }: {
  settings: SecuritySettings; action: string; onToken: (token: string) => void; reset: number;
}) {
  const target = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState(false);
  const callback = useRef(onToken);
  callback.current = onToken;
  const enabled = settings.enable_captcha;
  const sitekey = settings.captcha_site_key;
  useEffect(() => {
    if (window.turnstile) setLoaded(true);
  }, []);
  useEffect(() => {
    callback.current("");
    setError(false);
    if (!enabled || !loaded || !sitekey || !target.current || !window.turnstile) return;
    const widget = window.turnstile;
    let id: string;
    try {
      id = widget.render(target.current, {
        sitekey, action, theme: "light",
        callback: token => { setError(false); callback.current(token); },
        "expired-callback": () => callback.current(""),
        "error-callback": () => { callback.current(""); setError(true); },
      });
    } catch {
      setError(true);
      return;
    }
    return () => { widget.remove(id); };
  }, [enabled, sitekey, loaded, action, reset]);

  if (!enabled) return null;
  return <div className="auth-captcha">
    <Script id="exam-turnstile-script" src="https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit"
      onReady={() => setLoaded(true)} onError={() => setError(true)} strategy="afterInteractive"/>
    <div ref={target}/>
    {(!sitekey || error) && <p className="message" role="alert">Human verification is unavailable. Refresh and retry.</p>}
    {!loaded && !error && sitekey && <p className="sub" role="status">Loading human verification…</p>}
  </div>;
}

export function SecurityAdmin() {
  const [value, setValue] = useState<AdminSecurity | null>(null);
  const [otp, setOtp] = useState(false);
  const [captcha, setCaptcha] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  function apply(next: AdminSecurity) {
    setValue(next); setOtp(next.enable_otp); setCaptcha(next.enable_captcha);
  }
  async function load() {
    setFailed(false); setNotice("");
    try { apply(await api<AdminSecurity>("/admin/security-settings")); }
    catch (error) { setFailed(true); setNotice(error instanceof Error ? error.message : "Could not load security settings."); }
  }
  useEffect(() => { void load(); }, []);
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setNotice(""); setFailed(false);
    try {
      apply(await api<AdminSecurity>("/admin/security-settings", {
        method: "PUT", body: JSON.stringify({ enable_otp: otp, enable_captcha: captcha, password }),
      }));
      setPassword(""); setNotice("Security settings saved.");
    } catch (error) { setFailed(true); setNotice(error instanceof Error ? error.message : "Could not save security settings."); }
    finally { setBusy(false); }
  }
  return <section className="section-card security-panel">
    <h2>Authentication security</h2>
    {value ? <form onSubmit={save}>
      <label className="security-toggle"><input type="checkbox" checked={otp} onChange={e => setOtp(e.target.checked)} disabled={busy || (!value.otp_configured && !otp)}/>
        <span><strong>Email OTP</strong><small>Require email verification for new student signups. Enable verified-student password recovery.</small></span>
        <span className="security-state">{otp ? "On" : "Off"}</span></label>
      {!value.otp_configured && <p className="sub">Configure Brevo credentials in the backend before enabling.</p>}
      <label className="security-toggle"><input type="checkbox" checked={captcha} onChange={e => setCaptcha(e.target.checked)} disabled={busy || (!value.captcha_configured && !captcha)}/>
        <span><strong>CAPTCHA</strong><small>Protect sign-in, signup, code requests and password reset.</small></span>
        <span className="security-state">{captcha ? "On" : "Off"}</span></label>
      {!value.captcha_configured && <p className="sub">Configure Cloudflare Turnstile keys in the backend before enabling.</p>}
      {(!otp || !captcha) && <p className="staff-callout">One or more protections are off. Use this only for controlled testing. Rate limits remain active.</p>}
      <label htmlFor="security-password">Confirm administrator password</label>
      <input id="security-password" type="password" value={password} onChange={e => setPassword(e.target.value)} autoComplete="current-password" required maxLength={128} disabled={busy}/>
      <button className="primary" disabled={busy || !password || (otp === value.enable_otp && captcha === value.enable_captcha)}>{busy ? "Saving…" : "Save security settings"}</button>
    </form> : !failed ? <p role="status">Loading security settings…</p> : <button className="secondary" onClick={load}>Retry</button>}
    {notice && <p className={failed ? "message" : "message success"} role={failed ? "alert" : "status"}>{notice}</p>}
  </section>;
}

export function PasswordRecovery({ settings, onBack }: { settings: SecuritySettings; onBack: () => void }) {
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [sent, setSent] = useState(false);
  const [token, setToken] = useState("");
  const [reset, setReset] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [failed, setFailed] = useState(false);
  const [done, setDone] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setNotice(""); setFailed(false);
    if (sent && password !== confirmation) { setNotice("Passwords do not match."); setFailed(true); return; }
    setBusy(true);
    try {
      if (!sent) {
        const result = await api<{message:string}>("/auth/reset-code", {
          method: "POST", body: JSON.stringify({email, captcha_token: token || null}),
        });
        setSent(true); setNotice(result.message);
      } else {
        const result = await api<{message:string}>("/auth/reset-password", {
          method: "POST", body: JSON.stringify({email, otp: code, password, captcha_token: token || null}),
        });
        setDone(true); setNotice(result.message);
      }
    } catch (error) {
      setFailed(true); setNotice(error instanceof Error ? error.message : "Please try again.");
    } finally { setBusy(false); setToken(""); setReset(v => v + 1); }
  }
  return <div className="content">
    <h1>Reset password</h1>
    <p className="sub">Available for students with a verified email address. Other accounts should contact an administrator.</p>
    {!done && <form onSubmit={submit}>
      <label htmlFor="reset-email">Email address</label>
      <input id="reset-email" type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)} required maxLength={320} disabled={busy || sent}/>
      {sent && <>
        <label htmlFor="reset-code">Email verification code</label>
        <input id="reset-code" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" value={code} onChange={e => setCode(e.target.value)} required maxLength={6} disabled={busy}/>
        <label htmlFor="reset-password">New password</label>
        <input id="reset-password" type="password" autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)} minLength={12} maxLength={128} required disabled={busy}/>
        <label htmlFor="reset-confirm">Confirm password</label>
        <input id="reset-confirm" type="password" autoComplete="new-password" value={confirmation} onChange={e => setConfirmation(e.target.value)} minLength={12} maxLength={128} required disabled={busy}/>
      </>}
      <Captcha settings={settings} action={sent ? "reset" : "reset_send"} onToken={setToken} reset={reset}/>
      <button className="primary" disabled={busy || (settings.enable_captcha && !token)}>{busy ? "Please wait…" : sent ? "Reset password" : "Send verification code"}</button>
      {sent && <p className="switch"><button type="button" className="link" disabled={busy} onClick={() => { setSent(false); setToken(""); setCode(""); setPassword(""); setConfirmation(""); setNotice(""); }}>Request another code</button></p>}
    </form>}
    {notice && <p className={failed ? "message" : "message success"} role={failed ? "alert" : "status"}>{notice}</p>}
    <p className="switch"><button className="link" type="button" onClick={onBack} disabled={busy}>Back to sign in</button></p>
  </div>;
}
