import { act, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import ActiveStage from "./ActiveStage";

it("uses the recorded stage time and stops updating when the active state unmounts", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-14T12:00:10Z"));
  try {
    const view = render(
      <ActiveStage
        label="W kolejce"
        since={Date.parse("2026-12-14T12:00:00Z")}
      />,
    );
    expect(screen.getByRole("status")).toHaveTextContent("W kolejce");
    expect(screen.getByText("Czas w etapie 0:10")).toBeInTheDocument();
    act(() => vi.advanceTimersByTime(2000));
    expect(screen.getByText("Czas w etapie 0:12")).toBeInTheDocument();
    view.unmount();
    expect(vi.getTimerCount()).toBe(0);
  } finally {
    vi.useRealTimers();
  }
});
