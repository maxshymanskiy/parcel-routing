import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { request } from "../api/client";
import type { Batch, BatchOrder, OrderBase, PackingSnapshot, Stage } from "../api/types";
import { useToast } from "../ui/Toast";
import { useOrderActions } from "./actions";
import { HandoverDialog } from "./HandoverDialog";
import { OrderDrawer } from "./OrderDrawer";
import { PackingDialog } from "./PackingDialog";
import { SuggestionsDialog } from "./SuggestionsDialog";
import { TrialDialog } from "./TrialDialog";

export interface Selection {
  order: OrderBase;
  stage: Stage;
  batchId?: string;
}

interface Workbench {
  /** Opens packing; an accepted order is moved to preparation first. */
  pack: (order: OrderBase, stage: Stage) => Promise<void>;
  details: (selection: Selection) => void;
  compare: (batch: Batch, orderId: string) => void;
  /** Confirms boxes taken by the carrier. */
  handover: (order: BatchOrder) => void;
  /** Searches cheaper points for every order of the batch. */
  suggest: (batch: Batch) => void;
}

const WorkbenchContext = createContext<Workbench | null>(null);

export function WorkbenchProvider({ children }: { children: ReactNode }) {
  const notify = useToast();
  const { startPreparation, settle } = useOrderActions();
  const [packing, setPacking] = useState<{ order: OrderBase; snapshot: PackingSnapshot } | null>(null);
  const [selection, setSelection] = useState<Selection | null>(null);
  const [trial, setTrial] = useState<{ batch: Batch; orderId: string } | null>(null);
  const [handing, setHanding] = useState<BatchOrder | null>(null);
  const [suggesting, setSuggesting] = useState<Batch | null>(null);

  const pack = useCallback(
    async (order: OrderBase, stage: Stage) => {
      let snapshot: PackingSnapshot | null;
      if (stage === "accepted") {
        snapshot = await startPreparation(order);
      } else {
        snapshot = await request<PackingSnapshot>(`/orders/${order.order_id}/parcels`).catch(() => {
          notify("Не вдалося відкрити пакування. Оновіть дошку.", "error");
          return null;
        });
      }
      if (snapshot) {
        setSelection(null);
        setPacking({ order, snapshot });
      }
    },
    [notify, startPreparation],
  );

  const compare = useCallback((batch: Batch, orderId: string) => {
    setSelection(null);
    setTrial({ batch, orderId });
  }, []);

  return (
    <WorkbenchContext.Provider
      value={{
        pack,
        details: setSelection,
        compare,
        handover: (order) => {
          setSelection(null);
          setHanding(order);
        },
        suggest: setSuggesting,
      }}
    >
      {children}
      <OrderDrawer selection={selection} onClose={() => setSelection(null)} />
      <PackingDialog order={packing?.order ?? null} snapshot={packing?.snapshot ?? null} onClose={() => setPacking(null)} onSaved={settle} />
      <HandoverDialog order={handing} onClose={() => setHanding(null)} />
      <SuggestionsDialog batch={suggesting} onClose={() => setSuggesting(null)} />
      {trial && <TrialDialog batch={trial.batch} orderId={trial.orderId} onClose={() => setTrial(null)} />}
    </WorkbenchContext.Provider>
  );
}

export function useWorkbench() {
  return useContext(WorkbenchContext)!;
}
