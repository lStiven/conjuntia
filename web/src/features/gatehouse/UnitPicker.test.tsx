import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  ALL_UNITS,
  CAMILA,
  LAURA,
  RESIDENTS,
  UNITS,
  alert,
  button,
  id,
  open,
  pickUnit,
  refuse,
  workingCamera,
} from "../../../tests/door";
import { server } from "../../../tests/server";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(workingCamera);

/** The resident form over a community with these units. */
const withUnits = async (units: unknown[]) => {
  const { user } = open();
  server.use(http.get(UNITS, () => HttpResponse.json(units)));
  await user.click(await button("Residente"));
  return user;
};

describe("finding the unit", () => {
  const many = Array.from({ length: 15 }, (_, n) => ({
    id: id(String(100 + n)),
    tower: "1",
    number: String(100 + n),
  }));

  it("narrows by number and takes the exact one with Enter", async () => {
    const user = await withUnits([...many, { id: id("9"), tower: "1", number: "10" }]);
    const field = await screen.findByLabelText("Apartamento"); // one tower: no question
    expect(screen.getByRole("heading", { level: 1 })).toHaveFocus(); // nothing takes it by itself
    const shown = within(screen.getByRole("list", { name: "Apartamentos que coinciden" }));
    expect(shown.getAllByRole("button")).toHaveLength(12);
    expect(screen.queryByText(/No hay un apartamento/)).not.toBeInTheDocument();
    expect(field).toHaveAttribute("inputmode", "numeric");
    expect(screen.queryByRole("group", { name: "Torre" })).not.toBeInTheDocument();
    expect(screen.getByText(/Hay 4 más/)).toBeInTheDocument();
    await user.type(field, "11");
    const chips = within(screen.getByRole("list", { name: "Apartamentos que coinciden" }));
    expect(chips.getAllByRole("button")).toHaveLength(5);
    await user.type(field, "{Enter}"); // still five: nothing is chosen for them
    expect(field).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await user.clear(field);
    await user.type(field, "10{Enter}");
    expect(await screen.findByText("Torre 1 · Apto 10")).toBeInTheDocument();
  });

  it("does not speak of more units when they all fit", async () => {
    await withUnits(many.slice(0, 12));
    const list = within(await screen.findByRole("list", { name: "Apartamentos que coinciden" }));
    expect(list.getAllByRole("button")).toHaveLength(12);
    expect(screen.queryByText(/Hay \d+ más/)).not.toBeInTheDocument();
  });

  it("takes the only one left, and says when there is none", async () => {
    const user = await withUnits([{ id: id("1"), tower: "", number: "A-12" }]);
    const field = await screen.findByLabelText("Apartamento");
    expect(field).toHaveAttribute("inputmode", "text");
    await user.type(field, "z");
    expect(screen.getByText("No hay un apartamento con ese número.")).toBeInTheDocument();
    await user.clear(field);
    await user.type(field, " a{Enter}");
    expect(await screen.findByText("Unidad A-12")).toBeInTheDocument();
  });

  it("shows only the units of the tower chosen, with letters when any has them", async () => {
    const user = await withUnits([
      { id: id("1"), tower: "1", number: "101" },
      { id: id("2"), tower: "2", number: "202B" },
    ]);
    const tower = await screen.findByRole("radio", { name: "1" });
    expect(screen.queryByText("Cargando las unidades…")).not.toBeInTheDocument();
    expect(screen.queryByText(/aún no tiene unidades/)).not.toBeInTheDocument();
    expect(tower).not.toBeChecked();
    await user.click(tower);
    expect(tower).toBeChecked();
    expect(screen.getByRole("button", { name: "101" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "202B" })).not.toBeInTheDocument();
    expect(screen.queryByText(/más\. Escribe/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Apartamento")).toHaveAttribute("inputmode", "text");
  });

  it("says when the community has no units", async () => {
    await withUnits([]);
    expect(await screen.findByText(/aún no tiene unidades/)).toBeInTheDocument();
    expect(screen.queryByText("Elige la torre para ver sus apartamentos.")).not.toBeInTheDocument();
  });

  it("explains why the units could not be read, and retries", async () => {
    const { user } = open();
    refuse("get", UNITS, 500);
    await user.click(await button("Residente"));
    expect(await alert()).toHaveTextContent("No pudimos completar la acción.");
    server.use(http.get(UNITS, () => HttpResponse.json(ALL_UNITS)));
    await user.click(await button("Reintentar"));
    expect(
      await screen.findByText("Elige la torre para ver sus apartamentos."),
    ).toBeInTheDocument();
  });

  it.each([
    [[], "Residente", /no tiene adultos registrados/],
    [[CAMILA], "Sin código, por citófono", /Nadie de esta unidad puede autorizar/],
  ])("says when there is nobody to choose", async (people, way, message) => {
    const { user } = open();
    server.use(http.get(RESIDENTS, () => HttpResponse.json(people)));
    await user.click(await button(way));
    await pickUnit(user);
    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  it("explains why the residents could not be read, and retries", async () => {
    const { user } = open();
    refuse("get", RESIDENTS, 404);
    await user.click(await button("Residente"));
    await pickUnit(user);
    expect(await alert()).toHaveTextContent("No encontramos la unidad o la portería.");
    await user.click(await button("Cambiar"));
    refuse("get", RESIDENTS, 500);
    await pickUnit(user);
    await user.click(await button("Reintentar"));
    server.use(http.get(RESIDENTS, () => HttpResponse.json([LAURA])));
    await user.click(await button("Reintentar"));
    expect(await screen.findByRole("radio", { name: "Laura Gómez" })).toBeInTheDocument();
  });
});
