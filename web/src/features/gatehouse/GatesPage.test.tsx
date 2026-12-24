import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import type { MyStanding } from "../../api/generated/model";
import { COMMUNITY_ID, STANDING, communityHandlers } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { setAccessToken } from "../../auth/session";

const PAGE = `/c/${COMMUNITY_ID}/porteria/porterias`;
const GATES_URL = "*/api/communities/:id/gates";
const GUARD: MyStanding = { ...STANDING, permissions: ["gatehouse.operate"] };
const MANAGER: MyStanding = { ...STANDING, permissions: ["units.manage", "gatehouse.operate"] };
const MAIN = { id: "00000000-0000-4000-8000-0000000000d1", name: "Portería principal" };
const CARS = { id: "00000000-0000-4000-8000-0000000000d2", name: "Portería vehicular" };

/** A backend whose list grows with what is created; `sent` keeps the bodies it received. */
function open(standing: MyStanding, initial: { id: string; name: string }[] = [MAIN, CARS]) {
  setAccessToken("token-1");
  const gates = [...initial];
  const sent: unknown[] = [];
  server.use(
    ...communityHandlers(standing),
    http.get(GATES_URL, () => HttpResponse.json(gates)),
    http.post<{ id: string }, { name: string }>(GATES_URL, async ({ request }) => {
      const body = await request.json();
      sent.push(body);
      const gate = { id: `00000000-0000-4000-8000-0000000000e${sent.length}`, name: body.name };
      gates.push(gate);
      return HttpResponse.json(gate, { status: 201 });
    }),
  );
  renderAt(PAGE);
  return { gates, sent };
}

function refuse(method: "get" | "post", status: number) {
  server.use(
    http[method](GATES_URL, () => HttpResponse.json({ detail: "English detail" }, { status })),
    http.post("*/api/identity/refresh", () => HttpResponse.json({ detail: "x" }, { status: 401 })),
  );
}

const card = () => screen.findByRole("region", { name: "Porterías del conjunto" });
const names = (region: HTMLElement) =>
  within(region)
    .getAllByRole("listitem")
    .map((item) => item.textContent);

async function create(name: string) {
  const user = userEvent.setup();
  const field = await screen.findByLabelText("Nueva portería");
  if (name !== "") {
    await user.type(field, name);
  }
  await user.click(screen.getByRole("button", { name: "Crear" }));
  return { user, field };
}

describe("gates screen", () => {
  it("lists the gates with their count, and lets the administration create one", async () => {
    const { sent } = open(MANAGER);
    const region = await card();
    expect(await within(region).findByText("2 porterías")).toBeInTheDocument();
    expect(names(region)).toEqual(["Portería principal", "Portería vehicular"]);
    expect(within(region).getByText("El nombre no se puede cambiar después.")).toBeInTheDocument();

    const { field } = await create("  Portería peatonal ");
    expect(await within(region).findByText("3 porterías")).toBeInTheDocument();
    expect(names(region)).toContain("Portería peatonal");
    expect(sent).toEqual([{ name: "Portería peatonal" }]);
    expect(field).toHaveValue("");
    expect(within(region).getByText("«Portería peatonal» quedó creada.")).toBeInTheDocument();
  });

  it("gives the gate staff the list, never the form", async () => {
    open(GUARD, [MAIN]);
    const region = await card();
    expect(await within(region).findByText("1 portería")).toBeInTheDocument();
    expect(names(region)).toEqual(["Portería principal"]);
    expect(screen.queryByLabelText("Nueva portería")).not.toBeInTheDocument();
  });

  it("hides the form from a platform administrator who only reads", async () => {
    open({ ...MANAGER, person_id: null, is_platform_administrator: true, read_only: true });
    expect(await screen.findByText("2 porterías")).toBeInTheDocument();
    expect(screen.queryByLabelText("Nueva portería")).not.toBeInTheDocument();
  });

  it("says there are none yet, and what to do by who reads it", async () => {
    open(MANAGER, []);
    expect(await screen.findByText(/Aún no hay porterías\. Crea la primera/)).toBeInTheDocument();
    expect(screen.getByLabelText("Nueva portería")).toBeInTheDocument();
  });

  it("tells the gate staff who creates them when there are none", async () => {
    open(GUARD, []);
    expect(
      await screen.findByText("Aún no hay porterías. Las crea la administración del conjunto."),
    ).toBeInTheDocument();
  });

  it("says once what is loading", async () => {
    open(GUARD);
    const { promise: held, resolve: release } = Promise.withResolvers<undefined>();
    server.use(
      http.get(GATES_URL, async () => {
        await held;
        return HttpResponse.json([MAIN]);
      }),
    );
    expect(await screen.findByText("Cargando las porterías…")).toBeInTheDocument();
    release(undefined);
    expect(await screen.findByText("1 portería")).toBeInTheDocument();
    expect(screen.queryByText("Cargando las porterías…")).not.toBeInTheDocument();
  });

  it.each([
    [401, "Tu sesión terminó. Ingresa de nuevo para continuar."],
    [403, "No tienes permiso para ver o crear porterías en este conjunto."],
    [404, "No encontramos este conjunto."],
    [422, "No encontramos este conjunto."],
  ])("explains a %i of the list, with no useless retry", async (status, message) => {
    open(MANAGER);
    refuse("get", status);
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByText("English detail")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Nueva portería")).not.toBeInTheDocument();
    expect(screen.queryAllByRole("link", { name: "Ingresar" })).toHaveLength(
      status === 401 ? 1 : 0,
    );
  });

  it("offers to retry when the list fails to load", async () => {
    open(GUARD);
    server.use(http.get(GATES_URL, () => new HttpResponse(null, { status: 500 }), { once: true }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos completar la acción. Inténtalo de nuevo.",
    );
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("2 porterías")).toBeInTheDocument();
  });

  it("offers to retry when the server could not be reached", async () => {
    open(GUARD);
    server.use(http.get(GATES_URL, () => HttpResponse.error(), { once: true }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos conectarnos. Revisa tu internet e inténtalo de nuevo.",
    );
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("2 porterías")).toBeInTheDocument();
  });

  it("asks for the name before sending anything", async () => {
    const { sent } = open(MANAGER);
    const { user, field } = await create("   ");
    expect(screen.getByRole("alert")).toHaveTextContent("Escribe el nombre de la portería.");
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(field).toHaveFocus();
    expect(field).toHaveAccessibleDescription(
      "Escribe el nombre de la portería. El nombre no se puede cambiar después.",
    );
    expect(field).toHaveAttribute("maxlength", "100");
    expect(sent).toEqual([]);
    await user.type(field, "Norte");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(field).not.toHaveAttribute("aria-invalid", "true");
    expect(field).toHaveAccessibleDescription("El nombre no se puede cambiar después.");
  });

  it("explains a repeated name, keeps it written and reads the list again", async () => {
    const { gates } = open(MANAGER, [MAIN]);
    expect(await screen.findByText("1 portería")).toBeInTheDocument();
    refuse("post", 409);
    gates.push(CARS); // someone else created it meanwhile
    const { user, field } = await create("Portería vehicular");
    expect(await screen.findByText("Ya hay una portería con ese nombre.")).toBeInTheDocument();
    expect(field).toHaveValue("Portería vehicular");
    expect(field).toHaveAttribute("aria-invalid", "true");
    expect(await screen.findByText("2 porterías")).toBeInTheDocument();
    await user.type(field, " 2");
    expect(screen.queryByText("Ya hay una portería con ese nombre.")).not.toBeInTheDocument();
  });

  it.each([
    [401, "Tu sesión terminó. Ingresa de nuevo para continuar."],
    [403, "No tienes permiso para ver o crear porterías en este conjunto."],
    [404, "No encontramos este conjunto."],
    [422, "Ese nombre no sirve. Usa de 1 a 100 caracteres, solo texto."],
    [500, "No pudimos completar la acción. Inténtalo de nuevo."],
  ])("explains a %i when creating, and keeps the name", async (status, message) => {
    open(MANAGER);
    await screen.findByText("2 porterías");
    refuse("post", status);
    const { field } = await create("Norte");
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByText("English detail")).not.toBeInTheDocument();
    expect(field).toHaveValue("Norte");
    // Only a problem of the name marks the field.
    expect(field).toHaveAttribute("aria-invalid", String(status === 422));
    expect(screen.queryAllByRole("link", { name: "Ingresar" })).toHaveLength(
      status === 401 ? 1 : 0,
    );
  });

  it("says when the server could not be reached", async () => {
    open(MANAGER);
    await screen.findByText("2 porterías");
    server.use(http.post(GATES_URL, () => HttpResponse.error()));
    await create("Norte");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos conectarnos. Revisa tu internet e inténtalo de nuevo.",
    );
  });

  it("sends a gate once however many times it is submitted", async () => {
    const { sent } = open(MANAGER);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Nueva portería"), "Norte{Enter}{Enter}");
    expect(await screen.findByText("3 porterías")).toBeInTheDocument();
    expect(sent).toEqual([{ name: "Norte" }]);
  });
});
