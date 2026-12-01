import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation, useNavigate } from "react-router";
import { login } from "@/api/staff";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/field";
import { ApiError } from "@/lib/api-client";
import { setStaffSession, useStaffToken } from "@/lib/auth";
import { errorText } from "@/lib/errors";

export function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const token = useStaffToken();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const from = (location.state as { from?: string } | null)?.from ?? "/jobs";

  if (token) return <Navigate to={from} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setPending(true);
    setError(null);
    try {
      const res = await login(email.trim(), password);
      setStaffSession(res.access_token, res.expires_in);
      navigate(from, { replace: true });
    } catch (err) {
      // One message for every credential failure (SEC-23): no account hints.
      setError(err instanceof ApiError && err.status === 401 ? t("auth.invalid") : errorText(t, err));
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <section className="flex flex-col px-8 py-8 sm:px-14">
        <div className="flex items-center justify-between">
          <span className="font-serif text-xl font-medium">{t("common.appName")}</span>
          <LanguageSwitch />
        </div>
        <div className="my-auto w-full max-w-sm py-16">
          <h1 className="font-serif text-[2.1rem] font-medium leading-tight tracking-tight">{t("auth.title")}</h1>
          <p className="mt-3 text-ink-soft">{t("auth.lead")}</p>
          <form onSubmit={submit} className="mt-10 flex flex-col gap-5" noValidate>
            <Field label={t("auth.email")}>
              {(id) => (
                <Input id={id} type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
              )}
            </Field>
            <Field label={t("auth.password")}>
              {(id) => (
                <Input
                  id={id}
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              )}
            </Field>
            {error && (
              <p role="alert" className="rounded-field bg-clay-soft px-3.5 py-2.5 text-sm text-clay-deep">
                {error}
              </p>
            )}
            <Button type="submit" variant="primary" size="lg" pending={pending} disabled={!email || !password} className="mt-2">
              {t("auth.submit")}
            </Button>
          </form>
        </div>
      </section>
      <LoginArt />
    </div>
  );
}

/**
 * The right half: the interview room seen from the recruiter's side,
 * a transcript line with its verified quote, drawn rather than described.
 */
function LoginArt() {
  return (
    <aside aria-hidden className="relative hidden overflow-hidden bg-rose-soft lg:block">
      <svg viewBox="0 0 600 700" className="absolute inset-0 size-full" preserveAspectRatio="xMidYMid slice">
        <rect width="600" height="700" fill="#f2e1e3" />
        <circle cx="470" cy="150" r="190" fill="#ecd3d6" />
        <rect x="80" y="170" width="380" height="250" rx="22" fill="#efe2df" />
        <rect x="80" y="170" width="380" height="250" rx="22" fill="none" stroke="#e3cfcb" />
        <path d="M195 420 C198 372 214 348 246 338 L262 333 L298 333 L314 338 C346 348 362 372 365 420Z" fill="#8b9671" />
        <path d="M268 300 L268 336 Q280 344 292 336 L292 300Z" fill="#e3b9a0" />
        <path d="M240 262 C238 226 256 208 280 208 C304 208 322 226 320 262 L322 312 C316 318 308 318 304 312 L304 270 L256 270 L256 312 C252 318 244 318 238 312Z" fill="#3f2d2a" />
        <path d="M246 264 C246 232 262 216 280 216 C298 216 314 232 314 264 C314 290 300 308 280 308 C260 308 246 290 246 264Z" fill="#e3b9a0" />
        <path d="M245 250 C246 226 262 212 283 212 C304 212 317 228 315 246 C306 234 292 230 276 232 C262 234 252 240 245 250Z" fill="#3f2d2a" />
        <circle cx="268" cy="262" r="9.5" fill="none" stroke="#5b4a4c" strokeWidth="1.6" />
        <circle cx="292" cy="262" r="9.5" fill="none" stroke="#5b4a4c" strokeWidth="1.6" />
        <circle cx="268" cy="262" r="2.6" fill="#2f2426" />
        <circle cx="292" cy="262" r="2.6" fill="#2f2426" />
        <path d="M272 287 Q280 291 288 287" stroke="#b56a6d" strokeWidth="2.2" fill="none" strokeLinecap="round" />
        <rect x="102" y="190" width="104" height="26" rx="13" fill="#ffffff" fillOpacity="0.85" />
        <rect x="114" y="200" width="80" height="6" rx="3" fill="#6e5f62" />

        <g transform="translate(120 470)">
          <rect width="400" height="150" rx="18" fill="#ffffff" />
          <rect x="22" y="24" width="64" height="8" rx="4" fill="#bfd4e2" />
          <rect x="22" y="44" width="300" height="8" rx="4" fill="#eadcda" />
          <rect x="22" y="60" width="250" height="8" rx="4" fill="#eadcda" />
          <rect x="22" y="88" width="64" height="8" rx="4" fill="#c9919a" />
          <rect x="16" y="102" width="320" height="30" rx="8" fill="#e9edde" />
          <rect x="28" y="114" width="230" height="7" rx="3.5" fill="#5f6b43" fillOpacity="0.55" />
          <circle cx="358" cy="117" r="13" fill="#9aa67a" />
          <path d="M352 117 l4 4 l8 -9" stroke="#fff" strokeWidth="2.4" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </g>
      </svg>
    </aside>
  );
}
