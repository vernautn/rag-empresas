import { useCallback, useEffect, useEffectEvent, useState } from "react";
import {
  type CompanyDates,
  type CompanyDocument,
  type DateReview,
  errorMessage,
  listDates,
  reviewDate,
  seeDates,
  setNoticeDays,
} from "./api";

/** Los vencimientos que esa persona puede ver. Se vuelven a pedir cuando cambia algún documento. */
export function useDates(companyId: string, documents?: CompanyDocument[]) {
  const [found, setFound] = useState<CompanyDates>();
  const [error, setError] = useState<string>();

  const refresh = useCallback(
    () =>
      listDates(companyId).then(
        (dates) => {
          setError(undefined);
          setFound(dates);
        },
        (cause) => setError(errorMessage(cause)),
      ),
    [companyId],
  );
  const state = documents?.map((d) => [d.id, d.status, d.folder_id, d.dates_status].join()).join();
  const onChange = useEffectEvent(() => {
    if (documents) void refresh();
  });
  useEffect(() => onChange(), [state]);

  // Al volver a la pestaña: pudo pasar un día, o haberlo visto en otro navegador.
  useEffect(() => {
    const onVisible = () => {
      if (!document.hidden) void refresh();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [refresh]);

  const then = (change: Promise<void>) => change.then(refresh);
  return {
    found,
    error,
    refresh,
    /** Cuántos avisos tiene sin ver. */
    alerts: found?.dates.filter(({ alert }) => alert).length ?? 0,
    review: (id: number, review: DateReview) => then(reviewDate(companyId, id, review)),
    see: (ids: number[]) => then(seeDates(companyId, ids)),
    setNoticeDays: (days: number) => then(setNoticeDays(companyId, days)),
  };
}

export type DatesState = ReturnType<typeof useDates>;
