import { useState, type FormEvent } from "react";
import { api, type AgencyOption, type MembershipRole } from "../api";

interface AuthScreenProps {
  onAuthenticated: (session: {
    token: string;
    role: MembershipRole;
    email: string;
    agencyId: string;
  }) => void;
}

export function AuthScreen({ onAuthenticated }: AuthScreenProps) {
  const [portal, setPortal] = useState<"staff" | "client">("staff");
  const [email, setEmail] = useState("admin@alpha.com");
  const [password, setPassword] = useState("password123");
  const [agencyOptions, setAgencyOptions] = useState<AgencyOption[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function submitLogin(selectedSlug?: string) {
    setError(null);
    setLoading(true);
    try {
      const res = await api.login(portal, email, password, selectedSlug);
      if (res.requires_agency_selection) {
        setAgencyOptions(res.agencies);
        return;
      }
      if (res.access_token && res.role && res.agency_id) {
        onAuthenticated({
          token: res.access_token,
          role: res.role,
          email,
          agencyId: res.agency_id,
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submitLogin();
  }

  function fillDemo(nextPortal: "staff" | "client", demoEmail: string) {
    setPortal(nextPortal);
    setEmail(demoEmail);
    setPassword("password123");
    setAgencyOptions([]);
    setError(null);
  }

  return (
    <div
      style={{
        minHeight: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        padding: 24,
      }}
    >
      <div className="card" style={{ width: "100%", maxWidth: 420 }}>
        <div style={{ marginBottom: 20 }}>
          <div style={{ fontSize: 18, fontWeight: 600, letterSpacing: "-0.02em" }}>
            AgencyDesk
          </div>
          <div style={{ fontSize: 13, color: "var(--text-muted)", marginTop: 4 }}>
            Multi-tenant workspace &amp; client portal
          </div>
        </div>

        {/* Separate login gates for Staff vs Client (FS-1) */}
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "1fr 1fr",
            gap: 8,
            marginBottom: 18,
          }}
        >
          <button
            type="button"
            className={`btn ${portal === "staff" ? "btn-primary" : ""}`}
            onClick={() => {
              setPortal("staff");
              setAgencyOptions([]);
              setError(null);
            }}
          >
            Staff Portal
          </button>
          <button
            type="button"
            className={`btn ${portal === "client" ? "btn-primary" : ""}`}
            onClick={() => {
              setPortal("client");
              setAgencyOptions([]);
              setError(null);
            }}
          >
            Client Portal
          </button>
        </div>

        {error && (
          <div className="error-box" style={{ marginBottom: 14 }}>
            {error}
          </div>
        )}

        {agencyOptions.length > 0 ? (
          <div>
            <div style={{ fontSize: 13, color: "var(--text-muted)", marginBottom: 12 }}>
              Select which agency workspace to enter:
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
              {agencyOptions.map((opt) => (
                <button
                  key={opt.agency_id}
                  type="button"
                  className="btn"
                  style={{ justifyContent: "space-between" }}
                  disabled={loading}
                  onClick={() => void submitLogin(opt.agency_slug)}
                >
                  <span>{opt.agency_name}</span>
                  <span className="badge">{opt.role}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
            <div>
              <label className="label">Email</label>
              <input
                className="input"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="label">Password</label>
              <input
                className="input"
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? "Signing in..." : `Sign in to ${portal === "staff" ? "Staff" : "Client"} Portal`}
            </button>
          </form>
        )}

        <div
          style={{
            marginTop: 20,
            paddingTop: 16,
            borderTop: "1px solid var(--border)",
          }}
        >
          <div style={{ fontSize: 11, color: "var(--text-subtle)", marginBottom: 8 }}>
            Seeded Demo Accounts (password123)
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => fillDemo("staff", "admin@alpha.com")}
            >
              Alpha Admin
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => fillDemo("staff", "member@alpha.com")}
            >
              Alpha Member
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => fillDemo("client", "client@acme.com")}
            >
              Acme Client
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => fillDemo("client", "multi@agencydesk.dev")}
            >
              Multi-Agency User
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
