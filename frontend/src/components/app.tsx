"use client";

import { useCallback, useEffect, useState } from "react";
import {
  type Company,
  errorMessage,
  listCompanies,
  listInvitations,
  type ReceivedInvitation,
} from "@/lib/api";
import { authMessage } from "@/lib/auth-errors";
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
    Promise.all([listCompanies(), listInvitations()]).then(
      ([companies, invitations]) => {
        setError(undefined);
        setAccount({ companies, invitations });
      },
      (cause) => setError(errorMessage(cause)),
    );
  }, []);
  useEffect(load, [load]);

  if (error) {
    return (
      <CardScreen>
        <p role="alert">{error}</p>
        <div className="mt-5 flex items-center gap-5">
          <button type="button" className="button" onClick={load}>
            Reintentar
          </button>
          <SignOutButton />
        </div>
      </CardScreen>
    );
  }
  if (!account) return <Notice>Cargando tus empresas…</Notice>;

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

  const company = companies.find(({ id }) => id === companyId) ?? companies[0];
  if (!company) return <CompanyForm onCreated={load} />;

  return (
    <Workspace
      key={company.id}
      company={company}
      companies={companies}
      user={user}
      onSelectCompany={setCompanyId}
    />
  );
}

export function SignOutButton() {
  return (
    <button
      type="button"
      className="flex min-h-9 items-center gap-2 font-semibold text-faded transition-colors hover:text-ink"
      onClick={() => supabase.auth.signOut({ scope: "local" })}
    >
      <Icon name="exit" />
      Cerrar sesión
    </button>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return <main className="px-6 pt-[40vh] text-center text-faded">{children}</main>;
}
