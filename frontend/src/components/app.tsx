"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  access,
  type Company,
  errorMessage,
  listCompanies,
  listInvitations,
  type ReceivedInvitation,
  waitForServer,
} from "@/lib/api";
import { authMessage } from "@/lib/auth-errors";
import { DEMO } from "@/lib/demo";
import { cameToResetPassword, linkErrorCode, supabase } from "@/lib/supabase";
import { AuthForm } from "./auth-form";
import { CardScreen } from "./card-screen";
import { CompanyForm } from "./company-form";
import { Icon } from "./icons";
import { Invitation } from "./invitation";
import { NewPasswordForm } from "./new-password-form";
import { Workspace } from "./workspace";

export type User = { id: string; email: string };

export function App() {
  // undefined: todavía no se sabe si hay sesión.
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [resetting, setResetting] = useState(cameToResetPassword);
  const [linkError, setLinkError] = useState(linkErrorCode && authMessage(linkErrorCode));

  useEffect(() => {
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
      if (session) setLinkError(undefined);
      setUser((current) => {
        if (!session) return null;
        // Renovar el token no cambia de usuario: así no se vuelve a cargar todo.
        return current?.id === session.user.id
          ? current
          : { id: session.user.id, email: session.user.email ?? "" };
      });
    });
    return () => data.subscription.unsubscribe();
  }, []);

  if (user === undefined) return <Notice>Cargando…</Notice>;
  if (user === null) return <AuthForm linkError={linkError} />;
  if (resetting) return <NewPasswordForm email={user.email} onDone={() => setResetting(false)} />;
  return <SignedIn key={user.id} user={user} />;
}

function SignedIn({ user }: { user: User }) {
  const [account, setAccount] = useState<{
    companies: Company[];
    invitations: ReceivedInvitation[];
  }>();
  const [companyId, setCompanyId] = useState<string>();
  const [error, setError] = useState<string>();

  const load = useCallback(() => {
    (DEMO ? waitForServer() : Promise.resolve())
      .then(() => Promise.all([listCompanies(), listInvitations()]))
      .then(
        ([companies, invitations]) => setAccount({ companies, invitations }),
        (cause) => setError(errorMessage(cause)),
      );
  }, []);
  useEffect(load, [load]);

  const company = account?.companies.find(({ id }) => id === companyId) ?? account?.companies[0];
  const [notice, setNotice] = useState<string>();
  const opened = useRef(company);
  useEffect(() => {
    opened.current = company;
  });

  // Otra persona pudo haberle cambiado el rol, o haberla sacado, con la app abierta.
  useEffect(() => {
    const check = () =>
      void listCompanies().then(
        (companies) => {
          const news = opened.current && whatChanged(opened.current, companies);
          if (news) setNotice(news);
          setAccount((current) => current && { ...current, companies });
        },
        () => {}, // Se vuelve a mirar la próxima vez.
      );
    const back = () => document.visibilityState === "visible" && check();
    access.addEventListener("check", check);
    document.addEventListener("visibilitychange", back);
    return () => {
      access.removeEventListener("check", check);
      document.removeEventListener("visibilitychange", back);
    };
  }, []);

  if (error) {
    return (
      <CardScreen>
        <p role="alert">{error}</p>
        <div className="mt-5 flex items-center gap-5">
          <button
            type="button"
            className="button"
            onClick={() => {
              setError(undefined);
              load();
            }}
          >
            Reintentar
          </button>
          <SignOutButton />
        </div>
      </CardScreen>
    );
  }
  if (!account) return <Loading />;

  const { companies, invitations } = account;
  if (invitations.length > 0) {
    return (
      <Invitation
        key={invitations[0].id}
        invitation={invitations[0]}
        onAnswered={(joined) => {
          if (joined) setCompanyId(joined);
          load();
        }}
      />
    );
  }

  return (
    <>
      {company ? (
        <Workspace
          // Con otro rol se ven otras carpetas: empieza de nuevo, sin nada de lo anterior.
          key={`${company.id} ${company.is_admin}`}
          company={company}
          companies={companies}
          user={user}
          onSelectCompany={setCompanyId}
        />
      ) : (
        <CompanyForm onCreated={load} />
      )}
      <div role="status">
        {notice && (
          <div className="fixed inset-x-4 top-4 z-30 mx-auto flex max-w-md animate-rise items-center gap-3 rounded-card border border-edge bg-sheet py-3 pr-3 pl-5 shadow-xl">
            <p className="min-w-0 flex-1 font-semibold wrap-anywhere">{notice}</p>
            <button
              type="button"
              aria-label="Cerrar aviso"
              onClick={() => setNotice(undefined)}
              className="icon-button"
            >
              <Icon name="close" />
            </button>
          </div>
        )}
      </div>
    </>
  );
}

function whatChanged(before: Company, companies: Company[]): string | undefined {
  const after = companies.find(({ id }) => id === before.id);
  if (!after) return `Ya no sos parte de ${before.name}.`;
  if (before.is_admin && !after.is_admin) return `Ya no administrás ${before.name}.`;
  if (!before.is_admin && after.is_admin) return `Ahora administrás ${before.name}.`;
}

export function SignOutButton({ label = "Cerrar sesión" }: { label?: string }) {
  return (
    <button
      type="button"
      className="flex min-h-9 items-center gap-2 font-semibold text-faded transition-colors hover:text-ink"
      onClick={() => supabase.auth.signOut({ scope: "local" })}
    >
      <Icon name="exit" />
      {label}
    </button>
  );
}

/** Si tarda, en la app publicada es porque el servidor estaba apagado. */
function Loading() {
  const [late, setLate] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setLate(true), 4000);
    return () => clearTimeout(timer);
  }, []);
  return (
    <Notice>
      <span role="status">
        {DEMO && late
          ? "El servidor estaba dormido. Puede tardar un par de minutos en despertar…"
          : "Cargando…"}
      </span>
    </Notice>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return <main className="px-6 pt-[40vh] text-center text-faded">{children}</main>;
}
