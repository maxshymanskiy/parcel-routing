import { useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { ApiError, errorMessage, request } from "../api/client";
import { refreshWork, setWorkingBatch } from "../api/queries";
import type { Batch, OrderBase, PackingSnapshot } from "../api/types";
import { useToast } from "../ui/Toast";

const conflict = (error: unknown) => error instanceof ApiError && error.detail === "BATCH_REVISION_CONFLICT";

/** Order moves shared by drag-and-drop, card buttons and the details panel. */
export function useOrderActions() {
  const client = useQueryClient();
  const notify = useToast();

  const freshBatch = useCallback(
    (id: string) => client.fetchQuery({ queryKey: ["batch", id], queryFn: () => request<Batch>(`/batches/${id}`), staleTime: 0 }),
    [client],
  );

  /** Batch writes carry a revision; on a conflict re-read the batch once and retry. */
  const withRevision = useCallback(
    async <T>(batchId: string, write: (revision: number) => Promise<T>) => {
      const known = client.getQueryData<Batch>(["batch", batchId]) ?? (await freshBatch(batchId));
      try {
        return await write(known.revision);
      } catch (error) {
        if (!conflict(error)) throw error;
        return write((await freshBatch(batchId)).revision);
      }
    },
    [client, freshBatch],
  );

  const settle = useCallback(() => void refreshWork(client), [client]);

  const startPreparation = useCallback(
    async (order: OrderBase) => {
      try {
        const snapshot = await request<PackingSnapshot>(`/orders/${order.order_id}/preparation`, "POST");
        settle();
        return snapshot;
      } catch (error) {
        notify(errorMessage(error, "Не вдалося почати підготовку. Оновіть дошку."), "error");
        settle();
        return null;
      }
    },
    [notify, settle],
  );

  const addToBatch = useCallback(
    async (orders: OrderBase[], batchId: string | null) => {
      const order_ids = orders.map((order) => order.order_id);
      const label = orders.length === 1 ? orders[0].external_order_id : `${orders.length} замовлень`;
      try {
        const batch = batchId
          ? await withRevision(batchId, (revision) => request<Batch>(`/batches/${batchId}/orders`, "POST", { revision, order_ids }))
          : await request<Batch>("/batches", "POST", { order_ids });
        client.setQueryData(["batch", batch.id], batch);
        setWorkingBatch(batch.id);
        notify(batchId ? `${label} додано до партії.` : `Створено партію з ${label}.`, "success");
        return batch;
      } catch (error) {
        notify(errorMessage(error, "Не вдалося додати до партії."), "error");
        return null;
      } finally {
        settle();
      }
    },
    [client, notify, settle, withRevision],
  );

  const returnToPreparation = useCallback(
    async (order: OrderBase, batchId: string) => {
      try {
        const batch = await withRevision(batchId, (revision) =>
          request<Batch>(`/batches/${batchId}/orders/${order.order_id}?revision=${revision}`, "DELETE"),
        );
        client.setQueryData(["batch", batch.id], batch);
        notify(`${order.external_order_id} повернено на підготовку.`, "success");
        return true;
      } catch (error) {
        notify(errorMessage(error, "Не вдалося повернути замовлення."), "error");
        return false;
      } finally {
        settle();
      }
    },
    [client, notify, settle, withRevision],
  );

  return { startPreparation, addToBatch, returnToPreparation, withRevision, settle };
}
