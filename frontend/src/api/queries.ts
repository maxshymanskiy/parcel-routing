import { useInfiniteQuery, useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";
import { request } from "./client";
import type {
  Batch,
  BatchListItem,
  Calculation,
  Integration,
  OrderBase,
  Page,
  PreparingOrder,
  SentOrder,
  Stage,
  TransferOrder,
} from "./types";

type StageItem = { accepted: OrderBase; preparing: PreparingOrder; batched: TransferOrder; sent: SentOrder };

export function useOrders<S extends Stage>(stage: S, enabled = true) {
  return useInfiniteQuery({
    queryKey: ["orders", stage],
    enabled,
    initialPageParam: 0,
    queryFn: ({ pageParam }) => request<Page<StageItem[S]>>(`/orders?state=${stage}&limit=50&offset=${pageParam}`),
    getNextPageParam: (page) => page.next_offset ?? undefined,
    select: (data) => ({ items: data.pages.flatMap((page) => page.items), hasMore: data.pages.at(-1)?.next_offset != null }),
  });
}

/** Every preparing order: the batch creation dialog lists all of them, not only the first page. */
export async function allPreparing() {
  const items: PreparingOrder[] = [];
  let offset: number | null = 0;
  while (offset !== null) {
    const page: Page<PreparingOrder> = await request(`/orders?state=preparing&limit=100&offset=${offset}`);
    items.push(...page.items);
    offset = page.next_offset;
  }
  return items;
}

export function useBatches() {
  return useQuery({ queryKey: ["batches"], queryFn: async () => (await request<{ items: BatchListItem[] }>("/batches")).items });
}

export function useBatch(id: string | null | undefined) {
  return useQuery({ queryKey: ["batch", id], enabled: !!id, queryFn: () => request<Batch>(`/batches/${id}`) });
}

export function hasPendingParcels(batch: Batch | undefined) {
  return !!batch?.orders.some((order) => order.parcels.some((parcel) => !parcel.handed_over_at));
}

/** Plan calculation is keyed by batch revision, so the board and the batch page share one result. */
export function usePlan(batch: Batch | undefined) {
  return useQuery({
    queryKey: ["plan", batch?.id, batch?.revision],
    enabled: hasPendingParcels(batch),
    staleTime: 60_000,
    retry: false,
    queryFn: () => request<Calculation>(`/batches/${batch!.id}/calculate`, "POST", { revision: batch!.revision }),
  });
}

export function useIntegration() {
  return useQuery({ queryKey: ["integration"], queryFn: () => request<Integration>("/integration") });
}

export function refreshWork(client: QueryClient) {
  return Promise.all(
    ["orders", "batches", "batch", "plan", "registrations", "versions", "suggestions"].map((key) => client.invalidateQueries({ queryKey: [key] })),
  );
}

export function useRefreshWork() {
  const client = useQueryClient();
  return useCallback(() => refreshWork(client), [client]);
}

/* The working batch the board shows in its third column; remembered per browser tab. */
const storageKey = "parcelRouting.batch";
const subscribers = new Set<() => void>();

export function setWorkingBatch(id: string | null) {
  if (id) sessionStorage.setItem(storageKey, id);
  else sessionStorage.removeItem(storageKey);
  subscribers.forEach((notify) => notify());
}

export function useWorkingBatch(): [string | null, (id: string | null) => void] {
  const id = useSyncExternalStore(
    (notify) => {
      subscribers.add(notify);
      return () => void subscribers.delete(notify);
    },
    () => sessionStorage.getItem(storageKey),
  );
  return [id, setWorkingBatch];
}
