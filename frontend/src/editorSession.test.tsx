import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { SaveSessionDialog } from "./EditorDialogs";
import {
  applyPlan,
  freeInterval,
  protectedPayload,
  stepHistory,
  type EditorDraft,
  type Grant,
} from "./editorSession";

const original: EditorDraft = { masks: [], protectedPlans: [] };
const grant: Grant = {
  id: "one",
  segmentId: "protected",
  start: 1000,
  end: 2000,
  receipt: "1.signature",
  deadline: 150,
  watched: true,
};
const remove = {
  id: grant.id,
  start: 1100,
  end: 1800,
  operation: "remove",
} as const;

it("opens another part of a protected interval without overlapping planned changes", () => {
  const segment = { start: 1000, end: 5000 };
  const plans = [remove, { start: 3000, end: 4000 }];
  expect(freeInterval(segment, 2000, plans)).toEqual({
    start: 1800,
    end: 3000,
  });
  expect(freeInterval(segment, 4500, plans)).toEqual({
    start: 4000,
    end: 5000,
  });
});

it("replays ordinary and protected decisions together, checking grant expiry at serialization", () => {
  const mask = {
    id: "m",
    kind: "FACE",
    start_ms: 0,
    end_ms: 1000,
    bbox: { x: 0, y: 0, width: 10, height: 10 },
  } as const;
  const ordinary = { ...original, masks: [mask] };
  const mixed = applyPlan(ordinary, remove);
  const state = { past: [original, ordinary], present: mixed, future: [] };
  const undone = stepHistory(state, false);
  expect(undone.present).toEqual(ordinary);
  expect(stepHistory(undone, true).present).toEqual(mixed);
  expect(protectedPayload(mixed, [grant], 149)).toEqual([
    {
      decision: "remove",
      start_ms: 1100,
      end_ms: 1800,
      grant_start_ms: 1000,
      grant_end_ms: 2000,
      receipt: "1.signature",
      timed_boxes: [],
    },
  ]);
  expect(() => protectedPayload(mixed, [grant], 150)).toThrow(
    "ważnym dostępem",
  );
  expect(() =>
    protectedPayload(mixed, [{ ...grant, watched: false }], 149),
  ).toThrow("Odtwórz do końca");
});

it("shows scopes together and accepts the reason only with explicit confirmation", () => {
  const save = vi.fn();
  render(
    <SaveSessionDialog
      plans={[
        remove,
        { id: "two", operation: "replace", start: 2200, end: 2500 },
      ]}
      ordinary={[
        {
          id: "ordinary",
          start: 0,
          end: 1000,
          operation: "Dodanie zwykłej maski",
        },
      ]}
      busy={false}
      onClose={vi.fn()}
      onSave={save}
    />,
  );
  expect(screen.getByText("Usunięcie pełnej maski")).toBeInTheDocument();
  expect(screen.getByText("Zastąpienie pełnej maski")).toBeInTheDocument();
  const reason = screen.getByLabelText("Uzasadnienie wszystkich zmian ochrony");
  fireEvent.change(reason, { target: { value: "Zweryfikowano oba odcinki" } });
  fireEvent.submit(reason.closest("form")!);
  expect(save).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("checkbox"));
  fireEvent.submit(reason.closest("form")!);
  expect(save).toHaveBeenCalledExactlyOnceWith("Zweryfikowano oba odcinki");
});
