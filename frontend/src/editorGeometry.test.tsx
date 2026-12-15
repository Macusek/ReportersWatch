import { expect, it } from "vitest";
import { boxAt, sourcePoint, transformBox } from "./editorGeometry";

it("maps letterboxing, portrait layout and resized viewports to source pixels", () => {
  const source = { width: 1920, height: 1080 };
  const desktop = { left: 100, top: 50, width: 800, height: 600 };
  expect(sourcePoint(desktop, source, { x: 500, y: 80 })).toBeNull();
  expect(sourcePoint(desktop, source, { x: 500, y: 350 })).toEqual({
    x: 960,
    y: 540,
  });
  expect(sourcePoint(desktop, source, { x: 50, y: 50 }, true)).toEqual({
    x: 0,
    y: 0,
  });
  expect(
    sourcePoint({ left: 0, top: 0, width: 400, height: 300 }, source, {
      x: 200,
      y: 150,
    }),
  ).toEqual({ x: 960, y: 540 });
  expect(
    sourcePoint(
      { left: 0, top: 0, width: 480, height: 200 },
      { width: 720, height: 1280 },
      { x: 240, y: 100 },
    ),
  ).toEqual({ x: 360, y: 640 });
});

it("keeps all edges within the material and interpolates by milliseconds", () => {
  const box = { x: 20, y: 20, width: 40, height: 30 };
  const other = { x: 60, y: 40, width: 20, height: 50 };
  const bounds = { width: 100, height: 100 };
  const anchor = { x: 20, y: 20 };
  expect(transformBox(box, anchor, { x: 100, y: 100 }, "move", bounds)).toEqual(
    { x: 60, y: 70, width: 40, height: 30 },
  );
  expect(transformBox(box, anchor, { x: 0, y: 100 }, "nw", bounds)).toEqual({
    x: 0,
    y: 49,
    width: 60,
    height: 1,
  });
  expect(transformBox(box, anchor, { x: 100, y: 0 }, "e", bounds)).toEqual({
    ...box,
    width: 80,
  });
  expect(
    transformBox(box, { x: 100, y: 100 }, { x: 100, y: 100 }, "draw", bounds),
  ).toEqual({ x: 99, y: 99, width: 1, height: 1 });
  const keys = [
    { at_ms: 37, bbox: box },
    { at_ms: 203, bbox: other },
  ];
  expect(boxAt(box, keys, 120)).toEqual({
    x: 40,
    y: 30,
    width: 30,
    height: 40,
  });
  expect(boxAt(box, keys, 207)).toEqual(other);
});
