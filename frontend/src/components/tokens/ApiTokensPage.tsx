import React, { useCallback, useEffect, useState } from "react";
import { api } from "../../services/api";
import type { ApiTokenMetadata, CreatedApiTokenResponse } from "../../types/api";

interface ApiTokensPageProps {
  token: string;
}

const EXPIRATION_OPTIONS: { label: string; value: string }[] = [
  { label: "1 day", value: "1" },
  { label: "7 days", value: "7" },
  { label: "30 days", value: "30" },
  { label: "90 days", value: "90" },
  { label: "Never", value: "never" },
];

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export const ApiTokensPage: React.FC<ApiTokensPageProps> = ({ token }) => {
  const [label, setLabel] = useState("");
  const [expiresChoice, setExpiresChoice] = useState("30");
  const [tokens, setTokens] = useState<ApiTokenMetadata[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [newlyCreated, setNewlyCreated] = useState<CreatedApiTokenResponse | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const loadTokens = useCallback(async () => {
    setLoadingList(true);
    try {
      const list = await api.listTokens(token);
      setTokens(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load API tokens.");
    } finally {
      setLoadingList(false);
    }
  }, [token]);

  useEffect(() => {
    loadTokens();
  }, [loadTokens]);

  const handleCopy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => {
        setCopiedKey((prev) => (prev === key ? null : prev));
      }, 2000);
    } catch {
      setError("Could not copy automatically. Please select and copy manually.");
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const cleanLabel = label.trim();
    if (!cleanLabel) {
      setError("Please enter a token label (e.g. Claude Code Laptop).");
      return;
    }

    const expiresInDays = expiresChoice === "never" ? null : Number(expiresChoice);
    setSubmitting(true);
    try {
      const created = await api.createToken(token, {
        label: cleanLabel,
        expires_in_days: expiresInDays,
      });
      setNewlyCreated(created);
      setLabel("");
      await loadTokens();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate token.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleRevoke = async (id: string) => {
    setError(null);
    setRevokingId(id);
    try {
      const updated = await api.revokeToken(token, id);
      setTokens((prev) => prev.map((t) => (t.id === id ? updated : t)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not revoke token.");
    } finally {
      setRevokingId(null);
    }
  };

  const cursorJsonText = newlyCreated
    ? JSON.stringify(newlyCreated.cursor_config, null, 2)
    : "";

  return (
    <div className="tokens-page">
      <div className="tokens-header">
        <h2>MCP &amp; API Bearer Tokens</h2>
        <p>
          Generate secure personal Bearer tokens to connect Claude Code, Cursor, Windsurf, or
          MCP Inspector to your Twiggy Genie remote MCP server.
        </p>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {/* One-time reveal card after generating a token */}
      {newlyCreated ? (
        <section className="tokens-card tokens-reveal-card">
          <div className="tokens-warning">
            <strong>Copy your token now — it will only be shown once.</strong>
            <span>
              For your security, Twiggy Genie stores only a SHA-256 hash of this token in Neon
              PostgreSQL. If you lose it, revoke it and generate a new one.
            </span>
          </div>

          <div className="tokens-reveal-block">
            <div className="tokens-block-head">
              <span>Bearer Token ({newlyCreated.label})</span>
              <button
                type="button"
                className="tokens-copy-btn"
                onClick={() => handleCopy("token", newlyCreated.token)}
              >
                {copiedKey === "token" ? "✓ Copied" : "Copy Token"}
              </button>
            </div>
            <pre className="tokens-code">
              <code>{newlyCreated.token}</code>
            </pre>
          </div>

          <div className="tokens-reveal-block">
            <div className="tokens-block-head">
              <span>Claude Code CLI</span>
              <button
                type="button"
                className="tokens-copy-btn"
                onClick={() => handleCopy("claude", newlyCreated.claude_code_config)}
              >
                {copiedKey === "claude" ? "✓ Copied" : "Copy Command"}
              </button>
            </div>
            <pre className="tokens-code">
              <code>{newlyCreated.claude_code_config}</code>
            </pre>
          </div>

          <div className="tokens-reveal-block">
            <div className="tokens-block-head">
              <span>Cursor / Windsurf / Generic HTTP MCP JSON</span>
              <button
                type="button"
                className="tokens-copy-btn"
                onClick={() => handleCopy("cursor", cursorJsonText)}
              >
                {copiedKey === "cursor" ? "✓ Copied" : "Copy JSON"}
              </button>
            </div>
            <pre className="tokens-code">
              <code>{cursorJsonText}</code>
            </pre>
          </div>

          <div className="tokens-reveal-actions">
            <button
              type="button"
              className="btn-primary tokens-orange-btn"
              onClick={() => {
                setNewlyCreated(null);
                setCopiedKey(null);
              }}
            >
              Done
            </button>
          </div>
        </section>
      ) : (
        /* Generate New Bearer Token card */
        <section className="tokens-card">
          <div className="tokens-card-title">Generate New Bearer Token</div>
          <form className="tokens-gen-form" onSubmit={handleGenerate}>
            <div className="field tokens-field-grow">
              <label htmlFor="tok-label">Token Label</label>
              <input
                id="tok-label"
                value={label}
                onChange={(e) => setLabel(e.target.value)}
                placeholder="e.g. Claude Code CLI, Cursor Laptop"
                maxLength={120}
              />
            </div>
            <div className="field tokens-field-exp">
              <label htmlFor="tok-exp">Expiration</label>
              <select
                id="tok-exp"
                value={expiresChoice}
                onChange={(e) => setExpiresChoice(e.target.value)}
              >
                {EXPIRATION_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
            <button
              type="submit"
              className="btn-primary tokens-orange-btn tokens-submit-btn"
              disabled={submitting}
            >
              {submitting ? "Generating…" : "Generate Token"}
            </button>
          </form>
        </section>
      )}

      {/* Existing Tokens Management section */}
      <section className="tokens-card">
        <div className="tokens-card-head-row">
          <div className="tokens-card-title" style={{ margin: 0 }}>
            Your Bearer Tokens
          </div>
          <span className="meta-text">{tokens.length} total</span>
        </div>

        {loadingList ? (
          <div className="meta-text">Loading tokens…</div>
        ) : tokens.length === 0 ? (
          <div className="tokens-empty">
            No API tokens yet. Generate one above to connect an external MCP client.
          </div>
        ) : (
          <div className="tokens-table-wrap">
            <table className="tokens-table">
              <thead>
                <tr>
                  <th>Label</th>
                  <th>Token Prefix</th>
                  <th>Created</th>
                  <th>Expires</th>
                  <th>Last Used</th>
                  <th>Status</th>
                  <th style={{ textAlign: "right" }}>Action</th>
                </tr>
              </thead>
              <tbody>
                {tokens.map((t) => (
                  <tr key={t.id}>
                    <td className="tokens-td-label">{t.label}</td>
                    <td>
                      <code className="tokens-prefix">{t.token_prefix}</code>
                    </td>
                    <td>{formatDate(t.created_at)}</td>
                    <td>{t.expires_at ? formatDate(t.expires_at) : "Never"}</td>
                    <td>{t.last_used_at ? formatDate(t.last_used_at) : "Never used"}</td>
                    <td>
                      <span className={`tokens-status tokens-status-${t.status}`}>
                        {t.status}
                      </span>
                    </td>
                    <td style={{ textAlign: "right" }}>
                      {t.status === "revoked" ? (
                        <span className="meta-text">Revoked</span>
                      ) : (
                        <button
                          type="button"
                          className="btn-danger-outline tokens-revoke-btn"
                          disabled={revokingId === t.id}
                          onClick={() => handleRevoke(t.id)}
                        >
                          {revokingId === t.id ? "Revoking…" : "Revoke"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
