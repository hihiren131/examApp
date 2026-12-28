"use client";
import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Captcha, SecuritySettings } from "./AuthSecurity";

type Option = { code: string; name: string };

export default function SignupForm({ onBack, onSuccess, settings }: {
  settings: SecuritySettings;
  onBack: () => void;
  onSuccess: (username: string) => void;
}) {
  const [username, setUsername] = useState("");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [country, setCountry] = useState("IN");
  const [state, setState] = useState("IN-GJ");
  const [countries, setCountries] = useState<Option[]>([]);
  const [states, setStates] = useState<Option[]>([]);
  const [countriesLoading, setCountriesLoading] = useState(true);
  const [statesLoading, setStatesLoading] = useState(true);
  const [countryError, setCountryError] = useState("");
  const [stateError, setStateError] = useState("");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [otp, setOtp] = useState("");
  const [sentEmail, setSentEmail] = useState("");
  const [codeNotice, setCodeNotice] = useState("");
  const [sendToken, setSendToken] = useState("");
  const [signupToken, setSignupToken] = useState("");
  const [sendReset, setSendReset] = useState(0);
  const [signupReset, setSignupReset] = useState(0);
  const [sending, setSending] = useState(false);
  const [retryAt, setRetryAt] = useState(0);
  const [now, setNow] = useState(0);
  useEffect(() => {
    const interval = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(interval);
  }, []);
  async function sendCode() {
    const emailInput = document.getElementById("signup-email") as HTMLInputElement | null;
    if (!emailInput?.reportValidity()) return;
    setSending(true); setMessage(""); setCodeNotice("");
    try {
      const result = await api<{message: string}>("/auth/signup-code", {
        method: "POST", body: JSON.stringify({ email: email.trim(), captcha_token: sendToken || null }),
      });
      setSentEmail(email.trim().toLowerCase()); setOtp(""); setCodeNotice(result.message);
      setNow(Date.now()); setRetryAt(Date.now() + 60_000);
    } catch (error) { setMessage(error instanceof Error ? error.message : "Could not send code."); }
    finally { setSending(false); setSendToken(""); setSendReset(v => v + 1); }
  }

  useEffect(() => {
    let active = true;
    setCountriesLoading(true); setCountryError("");
    api<Option[]>("/auth/countries").then(data => {
      if (active) setCountries(data);
    }).catch(() => {
      if (active) setCountryError("Could not load countries. Please retry.");
    }).finally(() => { if (active) setCountriesLoading(false); });
    return () => { active = false; };
  }, [retry]);

  useEffect(() => {
    let active = true;
    setStatesLoading(true); setStateError(""); setStates([]);
    api<Option[]>(`/auth/countries/${country}/states`).then(data => {
      if (!active) return;
      setStates(data);
      setState(previous => data.some(option => option.code === previous) ? previous : "");
    }).catch(() => {
      if (active) setStateError("Could not load states or regions. Please retry.");
    }).finally(() => { if (active) setStatesLoading(false); });
    return () => { active = false; };
  }, [country, retry]);

  const locationsReady = !countriesLoading && !statesLoading && !countryError && !stateError &&
    countries.some(option => option.code === country);

  async function register(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    if (!locationsReady || (states.length > 0 && !states.some(option => option.code === state))) {
      setMessage("Select a valid country and state or region."); return;
    }
    if (!/^[A-Za-z][A-Za-z .'-]*$/.test(name.trim())) {
      setMessage("Enter your full name using English letters, spaces, periods, apostrophes or hyphens only."); return;
    }
    if (!/^[+0-9() .-]+$/.test(phone.trim())) {
      setMessage("Enter a valid phone number."); return;
    }
    if (!password.trim()) {
      setMessage("Password cannot contain only whitespace."); return;
    }
    if (password !== confirmPassword) {
      setMessage("Passwords do not match."); return;
    }
    if (settings.enable_otp && (sentEmail !== email.trim().toLowerCase() || !/^[0-9]{6}$/.test(otp))) {
      setMessage("Request and enter the email verification code."); return;
    }
    setBusy(true);
    try {
      await api("/auth/register", {
        method: "POST",
        body: JSON.stringify({
          username: username.trim(), name: name.trim(), email: email.trim(), phone: phone.trim(),
          password, country, state: states.length ? state : null,
          otp: settings.enable_otp ? otp : null, captcha_token: signupToken || null,
        }),
      });
      onSuccess(username.trim().toLowerCase());
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "Could not create your account.");
    } finally { setBusy(false); setSignupToken(""); setSignupReset(v => v + 1); }
  }

  return <div className="content signup-content">
    <h1>Create your student account</h1>
    <p className="sub">All fields are required unless a state or region is not available.</p>
    <form onSubmit={register} className="signup-form">
      <div className="signup-fields">
        <div className="signup-field">
          <label htmlFor="signup-username">Username</label>
          <input id="signup-username" autoComplete="username" value={username} onChange={e => setUsername(e.target.value)} minLength={3} maxLength={64} pattern="[A-Za-z0-9][A-Za-z0-9_.\-]{2,63}" title="3–64 characters; letters, numbers, dots, underscores and hyphens; start with a letter or number" placeholder="e.g. student01" required disabled={busy}/>
          <small>3–64 characters, letters, numbers, dots, underscores or hyphens.</small>
        </div>
        <div className="signup-field">
          <label htmlFor="signup-name">Full name</label>
          <input id="signup-name" autoComplete="name" value={name} onChange={e => setName(e.target.value)} maxLength={120} placeholder="Your full name in English" required disabled={busy}/>
          <small>English letters, spaces, periods, apostrophes or hyphens.</small>
        </div>
        <div className="signup-field">
          <label htmlFor="signup-email">Email address</label>
          <input id="signup-email" type="email" autoComplete="email" value={email} onChange={e => { setEmail(e.target.value); setOtp(""); setSentEmail(""); setCodeNotice(""); }} maxLength={320} placeholder="name@example.com" required disabled={busy || sending}/>
          {settings.enable_otp && <div className="signup-code">
            <Captcha settings={settings} action="signup_send" onToken={setSendToken} reset={sendReset}/>
            <button type="button" className="secondary" onClick={sendCode} disabled={busy || sending || now < retryAt || (settings.enable_captcha && !sendToken)}>
              {sending ? "Sending…" : now < retryAt ? `Resend in ${Math.ceil((retryAt - now) / 1000)}s` : sentEmail ? "Resend code" : "Send email code"}
            </button>
            {codeNotice && <small role="status">{codeNotice}</small>}
            <label htmlFor="signup-otp">Email verification code</label>
            <input id="signup-otp" autoComplete="one-time-code" inputMode="numeric" pattern="[0-9]{6}" maxLength={6} value={otp} onChange={e => setOtp(e.target.value)} placeholder="6-digit code" required disabled={busy || sending}/>
          </div>}
        </div>
        <div className="signup-field">
          <label htmlFor="signup-phone">Phone number</label>
          <input id="signup-phone" type="tel" autoComplete="tel" value={phone} onChange={e => setPhone(e.target.value)} minLength={3} maxLength={40} placeholder={country === "IN" ? "10-digit number or +91…" : "Local or international number"} required disabled={busy}/>
          <small>Include +country code for an international number.</small>
        </div>
        <div className="signup-field">
          <label htmlFor="signup-country">Country</label>
          <select id="signup-country" autoComplete="country" value={country} onChange={e => {
            setCountry(e.target.value); setState(e.target.value === "IN" ? "IN-GJ" : "");
            setStates([]); setStatesLoading(true); setStateError("");
          }} required disabled={busy || countriesLoading || !!countryError}>
            {!countries.length && <option value="IN">India</option>}
            {countries.map(option => <option key={option.code} value={option.code}>{option.name}</option>)}
          </select>
        </div>
        <div className="signup-field">
          <label htmlFor="signup-state">State / region</label>
          <select id="signup-state" autoComplete="address-level1" value={state} onChange={e => setState(e.target.value)}
            required={states.length > 0} disabled={busy || statesLoading || !!stateError || !states.length}>
            {statesLoading ? <option value={state}>Loading states…</option> :
              <option value="">{states.length ? "Select state / region" : "Not applicable"}</option>}
            {states.map(option => <option key={option.code} value={option.code}>{option.name}</option>)}
          </select>
        </div>
        <div className="signup-field">
          <label htmlFor="signup-password">Password</label>
          <input id="signup-password" type="password" autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)} minLength={12} maxLength={128} placeholder="At least 12 characters" required disabled={busy}/>
          <small>Use a long, unique password (12–128 characters).</small>
        </div>
        <div className="signup-field">
          <label htmlFor="signup-confirm">Confirm password</label>
          <input id="signup-confirm" type="password" autoComplete="new-password" value={confirmPassword} onChange={e => setConfirmPassword(e.target.value)} minLength={12} maxLength={128} required disabled={busy}/>
        </div>
      </div>
      {(countryError || stateError) && <p className="message" role="alert">{countryError || stateError} <button type="button" className="link" onClick={() => setRetry(value => value + 1)}>Retry</button></p>}
      {message && <p className="message" role="alert">{message}</p>}
      <Captcha settings={settings} action="signup" onToken={setSignupToken} reset={signupReset}/>
      <button className="primary" disabled={busy || sending || !locationsReady || (settings.enable_captcha && !signupToken)}>{busy ? "Creating account…" : "Create account"}</button>
    </form>
    <p className="switch">Already have an account? <button type="button" className="link" onClick={onBack} disabled={busy}>Sign in</button></p>
  </div>;
}
