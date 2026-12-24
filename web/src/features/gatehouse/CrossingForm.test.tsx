import { screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  CAMILA,
  ENTRIES,
  EXITS,
  HOME,
  LAURA,
  MAIN,
  RESIDENTS,
  alert,
  button,
  heading,
  open,
  pickUnit,
  refuse,
  workingCamera,
} from "../../../tests/door";
import { server } from "../../../tests/server";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(workingCamera);

describe("without a code", () => {
  it("lets a visitor in by intercom, authorised by whoever may", async () => {
    const { user, sent } = open();
    await user.click(await button("Sin código, por citófono"));
    await heading("Entrada por citófono");
    const send = await button("Registrar entrada");
    expect(screen.queryByLabelText("Documento")).not.toBeInTheDocument(); // the unit comes first
    await user.click(send);
    expect(await alert()).toHaveTextContent("Elige la unidad.");
    await pickUnit(user);
    expect(screen.getByText("Torre 2 · Apto 504")).toBeInTheDocument();
    await user.click(send);
    expect(await alert()).toHaveTextContent("Elige quién autorizó.");
    // Who may not authorise is shown, and cannot be chosen.
    expect(
      await screen.findByRole("radio", { name: /Camila Ruiz No puede autorizar/ }),
    ).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: /Laura Gómez/ }));
    await user.click(send);
    expect(await alert()).toHaveTextContent("Escribe el nombre del visitante.");
    expect(screen.getByLabelText("Nombre del visitante")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Documento")).toHaveAttribute("aria-invalid", "false");
    await user.type(screen.getByLabelText("Nombre del visitante"), " Jorge Peña ");
    await user.click(send);
    expect(await alert()).toHaveTextContent("El documento lleva de 4 a 20");
    expect(screen.getByLabelText("Nombre del visitante")).toHaveAttribute("aria-invalid", "false");
    expect(screen.getByLabelText("Documento")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("Documento")).toHaveAccessibleDescription(
      "Con él se registra después su salida. La persona puede pedir que se borre.",
    );
    await user.type(screen.getByLabelText("Documento"), " 80123456 ");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(sent).toEqual([]);
    await user.click(send);
    await heading("Entra a Torre 2 Apto 504");
    expect(sent).toEqual([
      {
        to: "entry",
        body: {
          gate_id: MAIN.id,
          unit_id: HOME.id,
          visitor_name: "Jorge Peña",
          document: "80123456",
          authorised_by: LAURA.person_id,
        },
      },
    ]);
  });

  it("lets that visitor out with the document, and keeps what was typed when nobody entered", async () => {
    const { user, sent } = open();
    await user.click(await screen.findByRole("radio", { name: "Salida" }));
    await user.click(await button("Sin código, con documento"));
    await pickUnit(user);
    expect(screen.queryByLabelText("Nombre del visitante")).not.toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: /Laura/ })).not.toBeInTheDocument();
    refuse("post", EXITS, 409, { reason: "not_inside" });
    const field = screen.getByLabelText("Documento");
    expect(field).toHaveAccessibleDescription("El mismo que mostró al entrar.");
    await user.type(field, "80123456{Enter}");
    expect(await alert()).toHaveTextContent("No hay una entrada por citófono con ese documento");
    expect(field).toHaveValue("80123456");
    server.use(
      http.post(EXITS, async ({ request }) => {
        sent.push({ to: "exit", body: await request.json() });
        return HttpResponse.json({ tower: "2", number: "504" });
      }),
    );
    await user.click(await button("Registrar salida"));
    await heading(/Sale de/);
    expect(screen.getByText("Visitante con documento")).toBeInTheDocument();
    expect(sent).toEqual([
      { to: "exit", body: { gate_id: MAIN.id, unit_id: HOME.id, document: "80123456" } },
    ]);
  });

  it.each([
    ["Entrada", "Entra un residente", "Registrar entrada", "entry"],
    ["Salida", "Sale un residente", "Registrar salida", "exit"],
  ] as const)("registers a resident: %s", async (way, title, action, to) => {
    const { user, sent } = open();
    await user.click(await screen.findByRole("radio", { name: way }));
    await user.click(await button("Residente"));
    await heading(title);
    await pickUnit(user);
    await user.click(await button(action));
    expect(await alert()).toHaveTextContent("Elige a la persona.");
    expect(screen.queryByLabelText("Documento")).not.toBeInTheDocument();
    // Anyone who lives there may cross, whether or not they may authorise.
    await user.click(await screen.findByRole("radio", { name: "Camila Ruiz" }));
    await user.click(await button(action));
    await heading(/Torre 2 Apto 504/);
    expect(sent).toEqual([
      { to, body: { gate_id: MAIN.id, unit_id: HOME.id, person_id: CAMILA.person_id } },
    ]);
  });

  it.each([
    [401, "Tu sesión terminó"],
    [403, "No tienes permiso"],
    [404, "No encontramos la unidad o la portería."],
    [422, "No se registró. Esa persona ya no figura en la unidad."],
    [500, "Algo falló"],
    [undefined, "Sin conexión"],
  ])("tells a %s beside the form, and keeps it", async (status, message) => {
    const { user } = open();
    await user.click(await button("Residente"));
    await pickUnit(user);
    await user.click(await screen.findByRole("radio", { name: "Laura Gómez" }));
    refuse("post", ENTRIES, status);
    await user.click(await button("Registrar entrada"));
    expect(await alert()).toHaveTextContent(message);
    expect(screen.queryByText("English")).not.toBeInTheDocument();
    expect(await screen.findByRole("radio", { name: "Laura Gómez" })).toBeChecked();
    expect(screen.queryAllByRole("link", { name: "Ingresar" })).toHaveLength(
      status === 401 ? 1 : 0,
    );
  });

  it("reads the residents again after a refusal, and forgets it when something changes", async () => {
    const { user } = open();
    await user.click(await button("Residente"));
    await pickUnit(user);
    await user.click(await screen.findByRole("radio", { name: "Laura Gómez" }));
    refuse("post", ENTRIES, 422);
    server.use(http.get(RESIDENTS, () => HttpResponse.json([CAMILA]))); // Laura moved out
    await user.click(await button("Registrar entrada"));
    await waitFor(() => expect(screen.queryByRole("radio", { name: /Laura/ })).toBeNull());
    expect(await alert()).toBeInTheDocument();
    await user.click(screen.getByRole("radio", { name: "Camila Ruiz" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("sends once and locks the form while it waits", async () => {
    const { user } = open();
    const { promise: held, resolve: release } = Promise.withResolvers<undefined>();
    let times = 0;
    server.use(
      http.post(ENTRIES, async () => {
        times += 1;
        await held;
        return HttpResponse.json({ tower: "2", number: "504", visitor_name: null });
      }),
    );
    await user.click(await button("Residente"));
    await pickUnit(user);
    await user.click(await screen.findByRole("radio", { name: "Laura Gómez" }));
    await user.dblClick(await button("Registrar entrada"));
    expect(await button("Registrando…")).toBeDisabled();
    expect(screen.getByRole("radio", { name: "Laura Gómez" })).toBeDisabled();
    release(undefined);
    await heading(/Entra a/);
    expect(screen.getByText("Laura Gómez")).toBeInTheDocument();
    expect(times).toBe(1);
  });

  it("starts over the person when the unit changes, and can be cancelled", async () => {
    const { user } = open();
    await user.click(await button("Residente"));
    await pickUnit(user);
    await user.click(await screen.findByRole("radio", { name: "Laura Gómez" }));
    const change = await button("Cambiar");
    expect(change).toBeInTheDocument();
    await user.click(change);
    await pickUnit(user);
    expect(await button("Cambiar")).toHaveFocus();
    expect(await screen.findByRole("radio", { name: "Laura Gómez" })).not.toBeChecked();
    await user.click(await button("Cancelar"));
    await heading("Puerta");
  });
});
