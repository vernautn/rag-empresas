"use client";

import { useCallback, useEffect, useState } from "react";
import { type Company, errorMessage, listCompanies } from "@/lib/api";
import { supabase } from "@/lib/supabase";
import { AuthForm } from "./auth-form";
import { CompanyForm } from "./company-form";
import { Workspace } from "./workspace";

type User = { id: string; email: string };

export function App() {
  // undefined: todavía no se sabe si hay sesión.
  const [user, setUser] = useState<User | null | undefined>(undefined);

  useEffect(() => {
    const { data } = supabase.auth.onAuthStateChange((_event, session) => {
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
  if (user === null) return <AuthForm />;
  return <SignedIn key={user.id} email={user.email} />;
}

function SignedIn({ email }: { email: string }) {
  const [companies, setCompanies] = useState<Company[]>();
  const [companyId, setCompanyId] = useState<string>();
  const [error, setError] = useState<string>();

  const load = useCallback(() => {
    listCompanies().then(
      (found) => {
        setError(undefined);
        setCompanies(found);
      },
      (cause) => setError(errorMessage(cause)),
    );
  }, []);
  useEffect(load, [load]);

  if (error) {
    return (
      <Notice>
        <p role="alert">{error}</p>
        <div className="mt-5 flex items-center gap-5">
          <button type="button" className="button" onClick={load}>
            Reintentar
          </button>
          <SignOutButton />
        </div>
      </Notice>
    );
  }
  if (!companies) return <Notice>Cargando tus empresas…</Notice>;

  const company = companies.find(({ id }) => id === companyId) ?? companies[0];
  if (!company) return <CompanyForm onCreated={(created) => setCompanies([created])} />;

  return (
    <Workspace
      key={company.id}
      company={company}
      companies={companies}
      email={email}
      onSelectCompany={setCompanyId}
    />
  );
}

export function SignOutButton() {
  return (
    <button
      type="button"
      className="text-pen underline underline-offset-4"
      onClick={() => supabase.auth.signOut({ scope: "local" })}
    >
      Cerrar sesión
    </button>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return <main className="mx-auto max-w-md px-6 pt-[30vh]">{children}</main>;
}
