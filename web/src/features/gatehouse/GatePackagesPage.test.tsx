import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  CARS,
  DELIVER,
  HOME,
  LAURA,
  MAIN,
  MANAGER,
  PACKAGES,
  REMEMBERED,
  RESIDENTS,
  UNITS,
  alert,
  button,
  heading,
  id,
  open as openAt,
  parcel,
  pickUnit,
  refuse,
  workingCamera,
  type User,
} from "../../../tests/door";
import { server } from "../../../tests/server";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(workingCamera);

const BOX = parcel();
const ENVELOPE = parcel({ id: id("f2"), unit_id: id("b0"), description: "Sobre" });
const open = (options: Parameters<typeof openAt>[0] = {}) =>
  openAt({ packages: [BOX, ENVELOPE], at: "porteria/paquetes", ...options });

const list = () => screen.findByRole("region", { name: "Sin entregar" });
const lines = async () =>
  within(await list())
    .queryAllByRole("listitem")
    .map((line) => line.textContent.replaceAll(/\s/g, " "));

describe("packages waiting", () => {
  it("lists them with their unit, and marks only its own entry in the menu", async () => {
    open();
    expect(await heading("Paquetes")).toHaveFocus();
    expect(await screen.findByText("Portería principal")).toBeInTheDocument();
    expect(await screen.findByText("2 sin entregar")).toBeInTheDocument();
    // Nothing just happened, so nothing green says so.
    expect(document.querySelector("output.notice")).toBeNull();
    expect(await lines()).toEqual([
      "Torre 2 · Apto 504Caja mediana · el 1 de diciembre a las 3:20 p. m.Entregar",
      "Torre 1 · Apto 101Sobre · el 1 de diciembre a las 3:20 p. m.Entregar",
    ]);
    const menu = screen.getByRole("navigation", { name: "Secciones del conjunto" });
    expect(within(menu).getByRole("link", { name: "Paquetes" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(menu).getByRole("link", { name: "Portería" })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it("finds them by apartment", async () => {
    const { user } = open();
    const search = await screen.findByLabelText("Buscar por apartamento");
    await user.type(search, " 50");
    expect(await lines()).toEqual([expect.stringContaining("Apto 504")]);
    expect(screen.queryByText(/de ese apartamento/)).not.toBeInTheDocument();
    await user.type(search, "9");
    expect(await lines()).toEqual([]);
    expect(
      screen.getByText("No hay paquetes sin entregar de ese apartamento."),
    ).toBeInTheDocument();
  });

  it("finds a number with letters however it is typed, and never a unit it does not know", async () => {
    const { user } = open({
      packages: [parcel({ unit_id: id("b7") }), parcel({ id: id("f2"), unit_id: id("dead") })],
    });
    server.use(
      http.get(UNITS, () => HttpResponse.json([{ id: id("b7"), tower: "", number: "Local B" }])),
    );
    await user.type(await screen.findByLabelText("Buscar por apartamento"), "local b");
    expect(await lines()).toEqual([expect.stringContaining("Unidad Local B")]);
  });

  it.each([
    ["the units", UNITS, [HOME]],
    ["the packages", PACKAGES, [BOX, ENVELOPE]],
  ])("waits for %s, so no package shows without its unit", async (_what, url, answer) => {
    open();
    const { promise: held, resolve: release } = Promise.withResolvers<undefined>();
    server.use(
      http.get(url, async () => {
        await held;
        return HttpResponse.json(answer);
      }),
    );
    await screen.findByText("Portería principal");
    // Long enough for the other answer to arrive.
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(screen.getByText("Cargando los paquetes…")).toBeInTheDocument();
    release(undefined);
    expect(await lines()).toHaveLength(2);
    expect(screen.queryByText("Cargando los paquetes…")).not.toBeInTheDocument();
  });

  it("says when there are none, and when the list may be cut short", async () => {
    open({ packages: [] });
    expect(await screen.findByText("No hay paquetes sin entregar.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Buscar por apartamento")).not.toBeInTheDocument();
  });

  it("asks for all the backend gives, and says there may be more", async () => {
    const hundred = Array.from({ length: 100 }, (_, n) => parcel({ id: id(`9${String(n)}`) }));
    let asked = "";
    open();
    server.use(
      http.get(PACKAGES, ({ request }) => {
        asked = new URL(request.url).search;
        return HttpResponse.json(hundred);
      }),
    );
    expect(await screen.findByText("Los 100 más antiguos")).toBeInTheDocument();
    expect(screen.getByText(/Puede haber más/)).toBeInTheDocument();
    expect(asked).toBe("?limit=100");
  });

  it("does not invent the name of a unit it does not know", async () => {
    open({ packages: [parcel({ unit_id: id("dead") })] });
    expect(await screen.findByText("Unidad sin identificar")).toBeInTheDocument();
  });

  it("lets whoever only reads look, never register", async () => {
    open({ standing: { ...MANAGER, read_only: true } });
    expect(await lines()).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /Entregar/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Recibir paquete" })).not.toBeInTheDocument();
  });

  it("asks which gate first", async () => {
    const { user } = open({ gates: [MAIN, CARS] });
    await user.click(await button("Portería vehicular"));
    expect(localStorage.getItem(REMEMBERED)).toBe(CARS.id);
    expect(await lines()).toHaveLength(2);
  });

  it.each([
    [PACKAGES, 403, "No tienes permiso para operar la portería"],
    [UNITS, 404, "No encontramos este conjunto."],
  ])("explains why %s could not be read (%i)", async (url, status, message) => {
    open();
    refuse("get", url, status);
    expect(await alert()).toHaveTextContent(message);
    expect(screen.queryByText("Cargando los paquetes…")).not.toBeInTheDocument();
  });

  it("says what is loading, and retries", async () => {
    const { user } = open();
    server.use(http.get(PACKAGES, () => HttpResponse.error(), { once: true }));
    expect(await screen.findByText("Cargando los paquetes…")).toBeInTheDocument();
    await user.click(await button("Reintentar"));
    expect(await lines()).toHaveLength(2);
  });
});

async function give(user: User) {
  await user.click(await button(/^Entregar Caja mediana, Torre\s2 · Apto\s504$/));
  const panel = await screen.findByRole("dialog", { name: "¿A quién se lo entregas?" });
  return { panel, confirm: within(panel).getByRole("button", { name: "Entregar" }) };
}

describe("handing a package over", () => {
  it("asks who takes it, any adult of the unit, and takes it off the list", async () => {
    const { user, sent } = open();
    const { panel, confirm } = await give(user);
    expect(panel).toHaveTextContent("Torre 2 · Apto 504 · Caja mediana");
    expect(confirm).toBeDisabled();
    const people = await within(panel).findByRole("group", { name: "¿Quién lo recibe?" });
    expect(people).not.toHaveTextContent("No puede autorizar");
    await user.click(within(people).getByRole("radio", { name: "Camila Ruiz" }));
    expect(within(people).getByRole("radio", { name: "Camila Ruiz" })).toBeChecked();
    await user.click(confirm);
    const news = await screen.findByText("Entregado a Camila Ruiz, Torre 2 · Apto 504.");
    expect(news.closest("output")).toHaveFocus();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await lines()).toEqual([expect.stringContaining("Sobre")]);
    expect(sent).toEqual([{ to: `deliver ${BOX.id}`, body: { person_id: id("a2") } }]);
    // The next one starts clean.
    await user.click(await button(/Entregar Sobre/));
    expect(screen.queryByText(/Entregado a/)).not.toBeInTheDocument();
  });

  it("takes it off at once, and then shows what the backend has", async () => {
    const { user } = open();
    const { panel, confirm } = await give(user);
    await user.click(await within(panel).findByRole("radio", { name: "Laura Gómez" }));
    const { promise: held, resolve: release } = Promise.withResolvers<undefined>();
    server.use(
      http.get(PACKAGES, async () => {
        await held;
        return HttpResponse.json([ENVELOPE, parcel({ id: id("f3"), description: "Bolsa" })]);
      }),
    );
    await user.click(confirm);
    await screen.findByText(/Entregado a Laura Gómez/);
    expect(await lines()).toEqual([expect.stringContaining("Sobre")]);
    release(undefined);
    expect(await screen.findByText(/Bolsa/)).toBeInTheDocument();
  });

  it("can be left without delivering", async () => {
    const { user, sent } = open();
    const { panel } = await give(user);
    const [close] = within(panel).getAllByRole("button", { name: "Cerrar" });
    await user.click(close ?? panel);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await lines()).toHaveLength(2);
    expect(sent).toEqual([]);
  });

  it("takes off a package that was already delivered", async () => {
    const { user } = open();
    const { panel, confirm } = await give(user);
    await user.click(await within(panel).findByRole("radio", { name: "Laura Gómez" }));
    refuse("post", DELIVER, 409);
    server.use(http.get(PACKAGES, () => HttpResponse.json([ENVELOPE])));
    await user.click(confirm);
    expect(await screen.findByText("Ese paquete ya figura como entregado.")).toBeInTheDocument();
    expect(await lines()).toEqual([expect.stringContaining("Sobre")]);
  });

  it("reads the people again when the one chosen has left", async () => {
    const { user } = open();
    const { panel, confirm } = await give(user);
    await user.click(await within(panel).findByRole("radio", { name: "Camila Ruiz" }));
    refuse("post", DELIVER, 422);
    server.use(http.get(RESIDENTS, () => HttpResponse.json([LAURA])));
    await user.click(confirm);
    expect(await alert()).toHaveTextContent("esa persona ya no figura en la unidad");
    await waitFor(() => {
      expect(within(panel).queryByRole("radio", { name: "Camila Ruiz" })).not.toBeInTheDocument();
    });
    expect(confirm).toBeDisabled();
    await user.click(within(panel).getByRole("radio", { name: "Laura Gómez" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    [undefined, "No se confirmó la entrega."],
    [500, "No se confirmó la entrega."],
    [404, "No encontramos ese paquete."],
    [403, "No tienes permiso para operar la portería"],
    [401, "Tu sesión terminó."],
  ])("explains a %s and keeps the panel open", async (status, message) => {
    const { user } = open();
    const { panel, confirm } = await give(user);
    await user.click(await within(panel).findByRole("radio", { name: "Laura Gómez" }));
    refuse("post", DELIVER, status);
    await user.click(confirm);
    expect(await alert()).toHaveTextContent(message);
    expect(confirm).toBeEnabled();
  });
});

describe("receiving a package", () => {
  it("saves it at this gate and says the unit will be told", async () => {
    const { user, sent } = open({ packages: [] });
    await user.click(await button("Recibir paquete"));
    expect(await heading("Recibir paquete")).toHaveFocus();
    expect(screen.getByText(/Queda en Portería principal/)).toBeInTheDocument();
    await pickUnit(user);
    const what = screen.getByLabelText("¿Qué llegó?");
    await user.click(await button("Caja"));
    expect(what).toHaveValue("Caja");
    await user.type(what, " grande ");
    await user.click(await button("Guardar y avisar"));
    const news = await screen.findByText("Guardado. Avisaremos por correo a Torre 2 · Apto 504.");
    expect(news.closest("output")).toHaveFocus();
    expect(await lines()).toEqual([expect.stringMatching(/Caja grande · hoy a las/)]);
    expect(sent).toEqual([
      {
        to: "receive",
        body: { gate_id: MAIN.id, unit_id: HOME.id, description: "Caja grande" },
      },
    ]);
    await user.click(await button("Recibir paquete"));
    await user.click(await button("Cancelar"));
    await heading("Paquetes");
    expect(screen.queryByText(/Guardado/)).not.toBeInTheDocument();
  });

  it("asks for what is missing before sending", async () => {
    const { user, sent } = open();
    await user.click(await button("Recibir paquete"));
    await user.click(await button("Guardar y avisar"));
    expect(await alert()).toHaveTextContent("Elige la unidad.");
    await pickUnit(user);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    const what = screen.getByLabelText("¿Qué llegó?");
    expect(what).toHaveAttribute("aria-invalid", "false");
    expect(what).toHaveAccessibleDescription(/No escribas datos personales/);
    await user.type(what, "  ");
    await user.click(await button("Guardar y avisar"));
    expect(await alert()).toHaveTextContent("Escribe qué llegó.");
    expect(what).toHaveAttribute("aria-invalid", "true");
    await user.type(what, "Sobre");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await user.click(await button("Cambiar"));
    await user.click(await button("Guardar y avisar"));
    expect(await alert()).toHaveTextContent("Elige la unidad.");
    expect(what).toHaveAttribute("maxlength", "100");
    expect(sent).toEqual([]);
  });

  it.each([
    [undefined, "No se confirmó el registro. Antes de guardarlo otra vez"],
    [404, "No encontramos la unidad o la portería."],
    [422, "Escribe qué llegó con 1 a 100 caracteres"],
    [403, "No tienes permiso para operar la portería"],
  ])("explains a %s, keeps what was written and reads the list again", async (status, message) => {
    const { user } = open({ packages: [] });
    await user.click(await button("Recibir paquete"));
    await pickUnit(user);
    await user.type(screen.getByLabelText("¿Qué llegó?"), "Sobre");
    refuse("post", PACKAGES, status);
    await user.click(await button("Guardar y avisar"));
    expect(await alert()).toHaveTextContent(message);
    expect(screen.getByLabelText("¿Qué llegó?")).toHaveValue("Sobre");
    await user.type(screen.getByLabelText("¿Qué llegó?"), "s");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    server.use(http.get(PACKAGES, () => HttpResponse.json([ENVELOPE]))); // the answer was lost
    await user.click(await button("Cancelar"));
    expect(await lines()).toHaveLength(1);
  });
});
