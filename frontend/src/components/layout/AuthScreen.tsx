import React, { useEffect, useRef, useState } from "react";
import { api } from "../../services/api";
import type { UserMe } from "../../types/api";

const GOOGLE_CLIENT_ID = (import.meta.env.VITE_GOOGLE_CLIENT_ID || "").trim();

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (cfg: {
            client_id: string;
            callback: (res: { credential?: string }) => void;
          }) => void;
          renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
        };
      };
    };
  }
}

interface AuthScreenProps {
  onAuthenticated: (token: string, user?: UserMe) => void;
}

export const AuthScreen: React.FC<AuthScreenProps> = ({ onAuthenticated }) => {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const googleBtnRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID || !googleBtnRef.current) return;
    const init = () => {
      if (!window.google?.accounts?.id || !googleBtnRef.current) return;
      window.google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: async (response) => {
          if (!response.credential) return;
          setLoading(true);
          setError(null);
          try {
            const res = await api.googleSignIn(response.credential);
            onAuthenticated(res.token, res.user);
          } catch (err) {
            setError(err instanceof Error ? err.message : "Google sign-in failed.");
          } finally {
            setLoading(false);
          }
        },
      });
      googleBtnRef.current.innerHTML = "";
      window.google.accounts.id.renderButton(googleBtnRef.current, {
        theme: "outline",
        size: "large",
        shape: "pill",
        width: 340,
        text: "continue_with",
      });
    };
    init();
    const timer = window.setTimeout(init, 700);
    return () => window.clearTimeout(timer);
  }, [onAuthenticated, mode]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!email.trim() || !email.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    if (mode === "register" && !name.trim()) {
      setError("Please enter your full name.");
      return;
    }
    if (!password || (mode === "register" && password.length < 6)) {
      setError("Password must be at least 6 characters.");
      return;
    }
    if (mode === "register" && password !== confirmPassword) {
      setError("Password and Confirm Password do not match.");
      return;
    }

    setLoading(true);
    setSuccessMsg(null);
    try {
      if (mode === "login") {
        const res = await api.loginAccount(email.trim(), password);
        onAuthenticated(res.token, res.user);
      } else {
        await api.registerAccount({
          name: name.trim(),
          email: email.trim(),
          password,
          confirm_password: confirmPassword,
        });
        setName("");
        setPassword("");
        setConfirmPassword("");
        setMode("login");
        setSuccessMsg("Account created successfully! Please sign in with your email and password.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleGoogleFallbackClick = () => {
    if (!GOOGLE_CLIENT_ID) {
      setError(
        "Google Sign-In requires VITE_GOOGLE_CLIENT_ID in .env (and GOOGLE_CLIENT_ID on the backend). Use Sign In or Create Account above anytime!"
      );
    }
  };

  return (
    <div className="split-auth-page">
      {/* Left Appetizing Food Hero Panel */}
      <section className="split-auth-hero">
        <img
          src="/images/cuisines/biryani.jpg"
          alt="Twiggy Genie food showcase"
          className="split-auth-bg"
        />
        <div className="split-auth-scrim" />
        <div className="split-auth-hero-content">
          <div className="split-auth-brand">
            <span className="split-brand-word">twiggy</span>
            <span className="split-brand-tag">genie</span>
          </div>
          <h1>Good food, ordered by voice or chat.</h1>
          <p>
            Discover top-rated restaurants, enforce your dietary &amp; allergen safety rules
            automatically, and track every order live.
          </p>
          <div className="split-feature-list">
            <div className="split-feature-pill">🎤 Multilingual Voice Ordering</div>
            <div className="split-feature-pill">🛡️ Allergen &amp; Jain Safe</div>
            <div className="split-feature-pill">⏱ Live Delivery Tracking</div>
          </div>
        </div>
      </section>

      {/* Right Clean Auth Form Panel */}
      <section className="split-auth-form-col">
        <div className="split-auth-card">
          <div className="split-auth-heading">
            <h2>{mode === "login" ? "Welcome back" : "Create your account"}</h2>
            <p>
              {mode === "login"
                ? "Sign in with your email or Google to continue."
                : "Join Twiggy Genie to order smarter in seconds."}
            </p>
          </div>

          <div className="auth-mode-tabs">
            <button
              type="button"
              className={`auth-mode-tab ${mode === "login" ? "active" : ""}`}
              onClick={() => {
                setMode("login");
                setError(null);
              }}
            >
              Sign In
            </button>
            <button
              type="button"
              className={`auth-mode-tab ${mode === "register" ? "active" : ""}`}
              onClick={() => {
                setMode("register");
                setError(null);
                setSuccessMsg(null);
              }}
            >
              Create Account
            </button>
          </div>

          {successMsg && (
            <div
              role="status"
              style={{
                background: "#ecfdf5",
                border: "1px solid #a7f3d0",
                color: "#065f46",
                borderRadius: "10px",
                padding: "10px 12px",
                fontSize: "13px",
                fontWeight: 600,
                marginBottom: "14px",
              }}
            >
              ✓ {successMsg}
            </div>
          )}
          {error && <div className="error-banner">{error}</div>}

          <form onSubmit={handleSubmit} className="split-form">
            {mode === "register" && (
              <div className="field">
                <label htmlFor="auth-fullname">Full Name</label>
                <input
                  id="auth-fullname"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Rohit Kumar"
                  autoFocus
                />
              </div>
            )}

            <div className="field">
              <label htmlFor="auth-email">Email Address</label>
              <input
                id="auth-email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                autoFocus={mode === "login"}
              />
            </div>

            <div className="field">
              <label htmlFor="auth-password">Password</label>
              <input
                id="auth-password"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "register" ? "Create a password (min 6 chars)" : "Enter your password"}
                autoComplete={mode === "register" ? "new-password" : "current-password"}
              />
            </div>

            {mode === "register" && (
              <div className="field">
                <label htmlFor="auth-confirm-password">Confirm Password</label>
                <input
                  id="auth-confirm-password"
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter your password"
                  autoComplete="new-password"
                />
              </div>
            )}

            <button className="btn-primary split-submit-btn" type="submit" disabled={loading}>
              {loading
                ? "Please wait…"
                : mode === "login"
                ? "Sign In →"
                : "Create Account →"}
            </button>
          </form>

          <div className="auth-divider">
            <span>OR</span>
          </div>

          {GOOGLE_CLIENT_ID ? (
            <div ref={googleBtnRef} style={{ display: "flex", justifyContent: "center" }} />
          ) : (
            <button type="button" className="btn-google" onClick={handleGoogleFallbackClick}>
              <svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true">
                <path
                  fill="#4285F4"
                  d="M23.49 12.27c0-.79-.07-1.54-.19-2.27H12v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82z"
                />
                <path
                  fill="#34A853"
                  d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96H1.29v3.09C3.26 21.3 7.31 24 12 24z"
                />
                <path
                  fill="#FBBC05"
                  d="M5.27 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.98-3.09z"
                />
                <path
                  fill="#EA4335"
                  d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z"
                />
              </svg>
              Continue with Google
            </button>
          )}
        </div>
      </section>
    </div>
  );
};
