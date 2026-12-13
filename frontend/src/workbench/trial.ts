import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useState, useSyncExternalStore } from "react";
import { errorMessage, request } from "../api/client";
import { hasPendingParcels } from "../api/queries";
import type { Assignment, Batch, Suggestion, SuggestionPage } from "../api/types";
import { carrier } from "../format";
import { useToast } from "../ui/Toast";
import { useOrderActions } from "./actions";

/*
 * «Найкращий варіант» puts one batch into a trial view: the batch shows the cheaper points
 * in place of the current ones, highlighted and unsaved, until the manager records whether
 * each buyer agreed. The trial is shared by the board and the batch page of this browser tab.
 */
let trialBatchId: string | null = null;
const subscribers = new Set<() => void>();

function setTrialBatch(id: string | null) {
  trialBatchId = id;
  subscribers.forEach((notify) => notify());
}

export function useTrial(batch: Batch | undefined) {
  const activeId = useSyncExternalStore(
    (notify) => {
      subscribers.add(notify);
      return () => void subscribers.delete(notify);
    },
    () => trialBatchId,
  );
  const on = !!batch && batch.is_open && activeId === batch.id;
  const suggestions = useQuery({
    queryKey: ["suggestions", batch?.id, batch?.revision],
    enabled: on && hasPendingParcels(batch),
    staleTime: 60_000,
    retry: false,
    // While the batch is recalculated keep the last proposals of the same batch on screen.
    placeholderData: (previous, query) => (query?.queryKey[1] === batch?.id ? previous : undefined),
    queryFn: () => request<SuggestionPage>(`/batches/${batch!.id}/suggestions`, "POST", { revision: batch!.revision }),
  });
  const page = on ? suggestions.data : undefined;
  const items = page?.items ?? [];
  const savings = items.filter((item) => item.reason === "SAVING");
  return {
    on,
    page,
    loading: on && suggestions.isFetching,
    /** Proposals of an older revision: shown, but answers wait for the fresh ones. */
    stale: on && suggestions.isPlaceholderData,
    error: on ? suggestions.error : null,
    byOrder: new Map(items.map((item) => [item.order_id, item])),
    /** What the batch would save if every buyer agreed. */
    saving: savings.reduce((sum, item) => sum + Math.max(item.customer_saving_kop, 0) + (item.store_saving_kop ?? 0), 0),
    start: () => batch && setTrialBatch(batch.id),
    stop: () => setTrialBatch(null),
  };
}

export type TrialView = ReturnType<typeof useTrial>;

/** Records the buyer's answer for one trial order; the batch is recalculated afterwards. */
export function useTrialDecision(batchId: string, page: SuggestionPage | undefined) {
  const notify = useToast();
  const client = useQueryClient();
  const { settle } = useOrderActions();
  const [busy, setBusy] = useState<string | null>(null);

  const decide = useCallback(
    async (item: Suggestion, kind: "approved" | "declined") => {
      if (!page) return;
      setBusy(item.order_id);
      try {
        await request(`/batches/${batchId}/orders/${item.order_id}/decisions`, "POST", {
          revision: page.revision,
          token: item.token,
          kind,
          ...(kind === "approved" ? { choice: item.choice } : {}),
        });
        // The answered order leaves the trial at once, before the batch is recalculated.
        client.setQueriesData<SuggestionPage>({ queryKey: ["suggestions", batchId] }, (old) =>
          old ? { ...old, items: old.items.filter((other) => other.order_id !== item.order_id) } : old,
        );
        notify(
          kind === "approved" ? `${item.external_order_id}: згоду записано, пункт змінено.` : `${item.external_order_id}: відмову записано, пункт покупця залишається.`,
          "success",
        );
      } catch (failure) {
        notify(errorMessage(failure, "Дані партії змінилися. Пробний варіант оновлено."), "error");
      } finally {
        settle();
        setBusy(null);
      }
    },
    [batchId, page, client, notify, settle],
  );

  return { decide, busy };
}

/** Distinct points of a set of boxes, as one line each. */
export function pointLines(rows: Assignment[]) {
  return [...new Map(rows.map((row) => [row.point_id, `${carrier(row.carrier_code)} · ${row.point_address ?? "адресу не вказано"}`])).values()];
}

/** True when a box goes to a point other than the one the buyer chose. */
export function routeChanged(rows: Assignment[] | undefined, initialPointId: string) {
  return !!rows?.some((row) => row.point_id !== initialPointId);
}
