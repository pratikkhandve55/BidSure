import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ShieldCheck, Landmark } from "lucide-react";
import { api } from "./api";
import { useApp } from "./context";
import { Brand } from "./Shell";
import { Err, Field, Submit } from "./ui";
import { roleName, type Role, type Session } from "./types";
export default function Auth() {
  const { mode, login } = useApp(),
    loc = useLocation(),
    nav = useNavigate(),
    path = loc.pathname.slice(1),
    [error, err] = useState(""),
    [message, msg] = useState(""),
    [token, st] = useState(""),
    [working, set] = useState(false);
  const { register, handleSubmit } = useForm<Record<string, string>>();
  const title =
    path === "register"
      ? "Create vendor account"
      : path === "forgot"
        ? "Request a password reset"
        : path === "reset"
          ? "Set a new password"
          : "Sign in to BidSure";
  async function submit(f: Record<string, string>) {
    set(true);
    err("");
    try {
      if (path !== "reset" && !z.email().safeParse(f.email).success)
        throw Error("Enter a valid email address.");
      if (path === "forgot") {
        const r = await api<{ message: string; demo_token?: string }>(
          "/auth/forgot",
          "POST",
          { email: f.email },
          false,
        );
        msg(r.message);
        st(r.demo_token || "");
        return;
      }
      if (path === "reset") {
        await api(
          "/auth/reset",
          "POST",
          {
            token: new URLSearchParams(loc.search).get("token") || f.token,
            password: f.password,
          },
          false,
        );
        nav("/login");
        return;
      }
      const s = await api<Session>(
        path === "register" ? "/auth/register" : "/auth/login",
        "POST",
        f,
        false,
      );
      await login(s);
      nav("/");
    } catch (e) {
      err((e as Error).message);
    } finally {
      set(false);
    }
  }
  return (
    <div className="auth-view">
      <div className="auth-brand">
        <Brand />
        <div>
          <Landmark size={45} strokeWidth={1} />
          <h1>Procurement workspace</h1>
          <p>Tender management, document evidence and officer review.</p>
        </div>
        <small>
          {mode === "demo" ? "Local demonstration environment" : "BidSure AI"}
        </small>
      </div>
      <div className="auth-form">
        <div className="eyebrow">
          <span />
          Account access
        </div>
        <h1>{title}</h1>
        <form className="stack" onSubmit={handleSubmit(submit)}>
          {path === "register" && (
            <>
              <Field label="Full name">
                <input required minLength={2} {...register("name")} />
              </Field>
              <Field label="Organization">
                <input required minLength={2} {...register("organization")} />
              </Field>
            </>
          )}
          {path !== "reset" && (
            <Field label="Email address">
              <input
                type="email"
                autoComplete="email"
                required
                {...register("email")}
              />
            </Field>
          )}
          {path === "reset" &&
            !new URLSearchParams(loc.search).get("token") && (
              <Field label="Reset token">
                <input required {...register("token")} />
              </Field>
            )}
          {path !== "forgot" && (
            <Field label={path === "reset" ? "New password" : "Password"}>
              <input
                required
                type="password"
                autoComplete={
                  ["reset", "register"].includes(path)
                    ? "new-password"
                    : "current-password"
                }
                minLength={["reset", "register"].includes(path) ? 10 : 1}
                {...register("password")}
              />
            </Field>
          )}
          <Err text={error} />
          {message && (
            <div className="notice">
              {message}
              {token && (
                <Link to={"/reset?token=" + token}>
                  {" "}
                  Open demonstration reset link
                </Link>
              )}
            </div>
          )}
          <Submit working={working}>
            {path === "forgot"
              ? "Request reset"
              : path === "reset"
                ? "Save password"
                : path === "register"
                  ? "Register vendor"
                  : "Sign in"}
          </Submit>
        </form>
        <div className="auth-links">
          {path !== "login" && <Link to="/login">Back to sign in</Link>}
          {path === "login" && (
            <>
              <Link to="/register">Register as a vendor</Link>
              <Link to="/forgot">Forgot password?</Link>
            </>
          )}
        </div>
        {mode === "demo" && path === "login" && (
          <div className="demo-logins">
            <h3>Demonstration accounts</h3>
            <small>
              Use a fictional, local account to explore the workspace.
            </small>
            {(["officer", "vendor", "admin"] as Role[]).map((r) => (
              <button
                className="btn"
                key={r}
                disabled={working}
                onClick={async () => {
                  set(true);
                  try {
                    await login(
                      await api<Session>(
                        "/auth/demo/" + r,
                        "POST",
                        undefined,
                        false,
                      ),
                    );
                    nav("/");
                  } catch (e) {
                    err((e as Error).message);
                  } finally {
                    set(false);
                  }
                }}
              >
                {roleName[r]}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
