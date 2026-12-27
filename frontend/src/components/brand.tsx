"use client";

import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  type BrandData,
  type BrandLogo,
  downloadSample,
  errorMessage,
  getBrand,
  getLogo,
  saveBrand,
} from "@/lib/api";
import { textColor } from "@/lib/colors";
import { BrandPreview } from "./brand-preview";
import { FORMAT } from "./file-card";
import { Icon } from "./icons";
import { UploadButton } from "./upload-button";

const LOGO_TYPES = ["image/png", "image/jpeg", "image/webp"];
const MAX_LOGO_BYTES = 2 * 1024 * 1024;
const BAD_LOGO = "El logo tiene que ser una imagen PNG, JPG o WEBP.";

const FIELDS = [
  { name: "legal_name", label: "Nombre legal", max: 120, wide: true },
  { name: "tax_number", label: "CUIT", max: 30 },
  { name: "phone", label: "Teléfono", max: 50 },
  { name: "address", label: "Dirección", max: 200, wide: true },
  { name: "email", label: "Correo", max: 120 },
  { name: "website", label: "Sitio web", max: 120 },
  { name: "footer", label: "Pie de página", max: 200, wide: true },
] as const;

const TEXT_BUTTON =
  "rounded-full px-3 py-1.5 text-sm font-medium text-faded transition-colors enabled:hover:bg-soft enabled:hover:text-ink disabled:opacity-50";

/** Lo que llevan los Word y los PDF que se piden en el chat. */
export function Brand({ companyId }: { companyId: string }) {
  const [data, setData] = useState<BrandData>();
  const [logo, setLogo] = useState<BrandLogo>();
  const [logoError, setLogoError] = useState<string>();
  const [loadError, setLoadError] = useState<string>();
  const [error, setError] = useState<string>();
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState<"save" | "docx" | "pdf">();

  const load = useCallback(async () => {
    setLoadError(undefined);
    try {
      const { has_logo, ...found } = await getBrand(companyId);
      // Si no se puede traer, sigue guardado: no se lo muestra como si no hubiera.
      setLogo(has_logo ? await getLogo(companyId).catch(() => ({})) : undefined);
      setData(found);
    } catch (cause) {
      setLoadError(errorMessage(cause));
    }
  }, [companyId]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- Lo cambia recién al responder.
    void load();
  }, [load]);

  const url = logo?.url;
  useEffect(() => () => {
    if (url) URL.revokeObjectURL(url);
  }, [url]);

  function change(changes: Partial<BrandData>) {
    setSaved(false);
    setData((current) => current && { ...current, ...changes });
  }

  function changeLogo(next?: BrandLogo, problem?: string) {
    setSaved(false);
    setLogo(next);
    setLogoError(problem);
  }

  function chooseLogo([file]: File[]) {
    if (!file) return;
    if (!LOGO_TYPES.includes(file.type)) setLogoError(BAD_LOGO);
    else if (file.size > MAX_LOGO_BYTES) setLogoError("El logo supera el máximo de 2 MB.");
    else changeLogo({ file, url: URL.createObjectURL(file) });
  }

  async function run(task: "save" | "docx" | "pdf", action: () => Promise<unknown>) {
    setBusy(task);
    setError(undefined);
    try {
      await action();
      return true;
    } catch (cause) {
      setError(errorMessage(cause));
      return false;
    } finally {
      setBusy(undefined);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!data || !(await run("save", () => saveBrand(companyId, data, logo)))) return;
    setLogo(logo && { url: logo.url });
    setSaved(true);
  }

  return (
    <div className="flex-1 overflow-y-auto px-4">
      <div className="mx-auto max-w-2xl animate-rise py-10 xl:max-w-5xl">
        <h1 className="text-4xl font-bold">Imagen de la empresa</h1>
        <p className="mt-3 max-w-2xl text-faded">
          Lo que llevan los Word y los PDF que pidan en el chat. Todo es opcional: lo que dejes vacío
          sale como siempre.
        </p>
        {loadError && (
          <p role="alert" className="mt-4 text-fault">
            {loadError}{" "}
            <button type="button" onClick={load} className="link">
              Reintentar
            </button>
          </p>
        )}
        {data && (
          <div className="mt-8 grid items-start gap-8 xl:grid-cols-[1fr_26rem]">
            <form onSubmit={submit} className="card p-5 sm:p-6">
              <fieldset disabled={Boolean(busy)}>
                <h2 className="font-semibold">Logo</h2>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  {logo && (
                    <span className="mr-2 grid h-16 max-w-48 place-items-center rounded-control border border-edge p-2 text-sm text-faded">
                      {url ? (
                        // eslint-disable-next-line @next/next/no-img-element -- Está en la memoria.
                        <img
                          src={url}
                          alt="Logo de la empresa"
                          onError={() => changeLogo(undefined, BAD_LOGO)}
                          className="max-h-full max-w-full object-contain"
                        />
                      ) : (
                        "No se pudo mostrar"
                      )}
                    </span>
                  )}
                  <UploadButton
                    label={logo ? "Cambiar logo" : "Elegir logo"}
                    single="Elegir el archivo del logo"
                    accept={LOGO_TYPES.join()}
                    disabled={Boolean(busy)}
                    onFiles={chooseLogo}
                    className="button-quiet"
                  >
                    {logo ? "Cambiar logo" : "Elegir logo"}
                  </UploadButton>
                  {logo && (
                    <button type="button" onClick={() => changeLogo()} className={TEXT_BUTTON}>
                      Quitar logo
                    </button>
                  )}
                </div>
                <p
                  role={logoError && "alert"}
                  className={`mt-2 text-sm ${logoError ? "text-fault" : "text-faded"}`}
                >
                  {logoError ?? "PNG, JPG o WEBP, de hasta 2 MB."}
                </p>

                <div className="mt-6 grid gap-4 sm:grid-cols-2">
                  {FIELDS.map(({ name, label, max, ...field }) => (
                    <label key={name} className={`font-semibold ${"wide" in field ? "sm:col-span-2" : ""}`}>
                      {label}
                      <input
                        value={data[name]}
                        maxLength={max}
                        onChange={({ target }) => change({ [name]: target.value })}
                        className="field mt-1.5 font-normal"
                      />
                    </label>
                  ))}
                  <label className="font-semibold">
                    Letra
                    <select
                      value={data.font}
                      onChange={({ target }) => change({ font: target.value as BrandData["font"] })}
                      className="field mt-1.5 h-[2.875rem] font-normal"
                    >
                      <option value="">La de siempre</option>
                      <option value="arial">Arial</option>
                      <option value="times">Times New Roman</option>
                      <option value="verdana">Verdana</option>
                    </select>
                  </label>
                  <div>
                    <label htmlFor="brand-color" className="font-semibold">
                      Color de títulos y tablas
                    </label>
                    <div className="mt-1.5 flex items-center gap-2">
                      <input
                        id="brand-color"
                        type="color"
                        value={data.color || "#dcefe4"}
                        onChange={({ target }) => change({ color: target.value })}
                        className="h-[2.875rem] w-16 cursor-pointer rounded-control border border-edge bg-sheet p-1.5"
                      />
                      {data.color ? (
                        <button
                          type="button"
                          onClick={() => change({ color: "" })}
                          className={TEXT_BUTTON}
                        >
                          Quitar color
                        </button>
                      ) : (
                        <span className="text-sm text-faded">Los de siempre</span>
                      )}
                    </div>
                  </div>
                </div>
                {data.color && textColor(data.color) !== data.color && (
                  <p className="mt-3 text-sm text-faded">
                    Es un color claro: en los títulos sale más oscuro, para que se lean.
                  </p>
                )}
                <div className="mt-6 flex flex-wrap items-center gap-4">
                  <button type="submit" className="button">
                    {busy === "save" ? "Guardando…" : "Guardar"}
                  </button>
                  <p role="status" className="text-sm font-semibold text-pen">
                    {saved && "Guardado. También vale para los archivos que ya armaste."}
                  </p>
                </div>
                {error && (
                  <p role="alert" className="mt-4 text-fault">
                    {error}
                  </p>
                )}
              </fieldset>
            </form>

            <section aria-label="Vista previa" className="xl:sticky xl:top-6">
              <BrandPreview data={data} logoUrl={url} />
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <span className="mr-1 text-sm font-semibold">Descargar un ejemplo</span>
                {(["docx", "pdf"] as const).map((format) => (
                  <button
                    key={format}
                    type="button"
                    disabled={Boolean(busy)}
                    aria-label={`Descargar un ejemplo en ${FORMAT[format]}`}
                    onClick={() => run(format, () => downloadSample(companyId, data, logo, format))}
                    className="button-quiet flex items-center gap-2 px-4"
                  >
                    <Icon name="download" />
                    {busy === format ? "Bajando…" : FORMAT[format]}
                  </button>
                ))}
              </div>
              <p className="mt-2 text-sm text-faded">Lleva lo que ves acá, aunque no lo guardes.</p>
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
