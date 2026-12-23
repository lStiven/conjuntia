import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse, type JsonBodyType } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { COMMUNITY_ID, PERSON_ID, STANDING } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import {
  CHILD,
  ME_OWNER,
  OTHER_UNIT_ID,
  PARTNER,
  TENANT,
  UNIT_API,
  dayFromNow,
  daysFromNow,
  endOfDay,
  movement,
  parcel,
  personIn,
  qrCode,
  refuse,
  serveUnit,
  standingAs,
  tempPass,
} from "../../../tests/unit";
import { setAccessToken } from "../../auth/session";

const HOME = `/c/${COMMUNITY_ID}`;
const region = (name: string) => screen.findByRole("region", { name });

beforeEach(() => {
  setAccessToken("token-1");
});

/** Records what is posted to `path` and answers it. */
function capture(path: string, answer: JsonBodyType = {}, status = 200) {
  const sent: { body: unknown; url: string }[] = [];
  server.use(
    http.post(`${UNIT_API}/${path}`, async ({ request }) => {
      const text = await request.text();
      sent.push({
        body: text === "" ? null : (JSON.parse(text) as unknown),
        url: new URL(request.url).pathname,
      });
      return HttpResponse.json(answer, { status });
    }),
  );
  return sent;
}

describe("Mi unidad", () => {
  it("shows an owner their unit at a glance, from real data", async () => {
    serveUnit({
      people: [ME_OWNER, PARTNER, CHILD],
      items: [
        { kind: "administration_fee", incurred_on: "2026-11-01" },
        { kind: "fine", incurred_on: "2026-10-14" },
      ],
      packages: [parcel(), parcel({ id: "k-2", delivered_at: daysFromNow(-3) })],
      qrs: [qrCode(), qrCode({ id: "q-2", visitor_name: "Ya entró", entered_at: daysFromNow(0) })],
    });
    renderAt(`${HOME}/mi-unidad`);
    expect(await screen.findByRole("heading", { level: 1, name: "Mi unidad" })).toHaveFocus();
    expect(screen.getByText("Propietario o propietaria, Torre 2, apto 504")).toBeInTheDocument();

    const standing = within(await region("Estado de cuenta"));
    expect(await standing.findByText("2 pendientes abiertos")).toBeInTheDocument();
    expect(standing.getByText("Con pendientes")).toBeInTheDocument();
    expect(standing.getByText("Causado el 1 de noviembre de 2026")).toBeInTheDocument();

    const waiting = within(await region("En portería"));
    expect(await waiting.findByText("1 paquete te espera")).toBeInTheDocument();
    expect(waiting.getByText(/El más reciente llegó hoy a las/)).toBeInTheDocument();

    const guests = within(await region("Visitantes vigentes"));
    expect(await guests.findByText("María Torres")).toBeInTheDocument();
    expect(guests.queryByText("Ya entró")).not.toBeInTheDocument();
    expect(guests.getByRole("link", { name: "Autorizar un visitante" })).toHaveAttribute(
      "href",
      `${HOME}/visitantes`,
    );

    const people = within(await region("Quiénes viven aquí"));
    expect(await people.findByText("3 personas")).toBeInTheDocument();
    expect(people.getByText("(tú)")).toBeInTheDocument();
    expect(people.getByText("Hogar, lo registraste tú")).toBeInTheDocument();
    expect(people.getAllByText("Propietario desde el 12 de marzo de 2021")).toHaveLength(2);
    expect(people.getByRole("link", { name: "Administrar personas" })).toHaveAttribute(
      "href",
      `${HOME}/mi-unidad/personas`,
    );
  });

  it("tells a tenant they are up to date, when their lease ends and what waits for them", async () => {
    const me = { ...TENANT, person_id: PERSON_ID, valid_until: "2100-07-01T05:00:00Z" };
    serveUnit({
      standing: standingAs("tenant"),
      people: [me],
      packages: [parcel({ delivered_at: daysFromNow(-1) })],
    });
    renderAt(`${HOME}/mi-unidad`);
    expect(await screen.findByText("No tienes pendientes abiertos")).toBeInTheDocument();
    expect(screen.getByText("Al día")).toBeInTheDocument();
    expect(await screen.findByText("Nada por recoger")).toBeInTheDocument();
    expect(screen.getByText(/El último paquete se entregó ayer a las/)).toBeInTheDocument();
    expect(await screen.findByText("No tienes códigos ni pases vigentes.")).toBeInTheDocument();
    expect(
      await screen.findByText("Tu contrato de arriendo va hasta el 30 de junio de 2100."),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Administrar tu hogar" })).toBeInTheDocument();
  });

  it("never asks for what a household member may not see, and says who does", async () => {
    // Neither the account status nor the visitor codes have a handler's answer to give here.
    serveUnit({
      standing: standingAs("household"),
      people: [
        { ...ME_OWNER, person_id: "r-boss" },
        { ...CHILD, person_id: PERSON_ID, sponsor_person_id: "r-boss" },
      ],
    });
    const asked: string[] = [];
    server.events.on("request:start", ({ request }) => asked.push(new URL(request.url).pathname));
    renderAt(`${HOME}/mi-unidad`);
    expect(await screen.findByText(/los manejan los propietarios/)).toBeInTheDocument();
    expect(await screen.findByText("Hogar, te registró Laura Gómez")).toBeInTheDocument();
    expect(screen.getByText(/habla con quien te registró \(Laura Gómez\)/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Estado de cuenta" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Administrar/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver paquetes" })).toBeInTheDocument();
    expect(asked.filter((path) => /standing|visitor-qrs|passes/.test(path))).toEqual([]);
    server.events.removeAllListeners();
  });

  it("keeps the unit chosen when going to another screen, and never mixes two units", async () => {
    serveUnit({
      standing: standingAs("owner", [
        { unit_id: OTHER_UNIT_ID, tower: "4", number: "1102", kind: "tenant" },
      ]),
    });
    server.use(
      http.get(`${UNIT_API}/packages`, ({ params }) =>
        HttpResponse.json([
          parcel({ description: params["unit"] === OTHER_UNIT_ID ? "De la 1102" : "De la 504" }),
        ]),
      ),
    );
    renderAt(`${HOME}/mi-unidad`);
    const user = userEvent.setup();
    const choice = await screen.findByRole("radio", { name: "Torre 4, apto 1102" });
    expect(choice).not.toBeChecked();
    await user.click(choice);
    expect(screen.getByText("Arrendatario o arrendataria, Torre 4, apto 1102")).toBeInTheDocument();
    await user.click(await screen.findByRole("link", { name: "Ver paquetes y movimientos" }));
    expect(await screen.findByText("De la 1102")).toBeInTheDocument();
    expect(screen.queryByText("De la 504")).not.toBeInTheDocument();
  });

  it("works without the browser's storage", async () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    serveUnit({
      standing: standingAs("owner", [
        { unit_id: OTHER_UNIT_ID, tower: "", number: "9", kind: "owner" },
      ]),
    });
    renderAt(`${HOME}/mi-unidad`);
    await userEvent.setup().click(await screen.findByRole("radio", { name: "Unidad 9" }));
    expect(screen.getByRole("radio", { name: "Unidad 9" })).toBeChecked();
  });

  it("says a card could not be read, never a zero, and reads it again", async () => {
    serveUnit();
    refuse("get", "packages", 500);
    renderAt(`${HOME}/mi-unidad`);
    const waiting = within(await region("En portería"));
    expect(await waiting.findByRole("alert")).toHaveTextContent("No pudimos completar la acción");
    expect(screen.queryByText("Nada por recoger")).not.toBeInTheDocument();
    server.use(http.get(`${UNIT_API}/packages`, () => HttpResponse.json([parcel()])));
    await userEvent.setup().click(waiting.getByRole("button", { name: "Reintentar" }));
    expect(await waiting.findByText("1 paquete te espera")).toBeInTheDocument();
  });

  it("tells whoever has no unit so", async () => {
    serveUnit({ standing: { ...STANDING, permissions: ["gatehouse.operate"] } });
    renderAt(`${HOME}/mi-unidad`);
    expect(await screen.findByText(/No tienes una unidad vigente/)).toBeInTheDocument();
  });
});

describe("Paquetes", () => {
  it("lists what waits and what was handed over, and to whom", async () => {
    serveUnit({
      people: [ME_OWNER],
      packages: [
        parcel(),
        parcel({
          id: "k-2",
          description: "Sobre",
          delivered_at: daysFromNow(-1),
          delivered_to: PERSON_ID,
        }),
        parcel({
          id: "k-3",
          description: "Bolsa",
          delivered_at: daysFromNow(-9),
          delivered_to: "gone",
        }),
      ],
    });
    renderAt(`${HOME}/paquetes`);
    const waiting = within(await region("En portería"));
    expect(waiting.getByText("1 por recoger")).toBeInTheDocument();
    expect(waiting.getByText("Caja mediana")).toBeInTheDocument();
    const delivered = within(await region("Entregados"));
    expect(await delivered.findByText(/^A Laura Gómez, ayer a las/)).toBeInTheDocument();
    expect(delivered.getByText(/^A alguien que ya no está en la unidad/)).toBeInTheDocument();
  });

  it("does not say the receiver left when the people could not be read", async () => {
    serveUnit({ packages: [parcel({ delivered_at: daysFromNow(-1), delivered_to: PERSON_ID })] });
    refuse("get", "relations", 500);
    renderAt(`${HOME}/paquetes`);
    expect(await screen.findByText(/^A una persona de la unidad, ayer/)).toBeInTheDocument();
    expect(screen.getByText("No hay paquetes por recoger.")).toBeInTheDocument();
  });

  it("shows an owner the log by day, without a name", async () => {
    serveUnit({
      movements: [
        movement(),
        movement({ event_id: "e-2", kind: "exit", via: "household", occurred_at: daysFromNow(-1) }),
      ],
    });
    renderAt(`${HOME}/paquetes`);
    await userEvent.setup().click(await screen.findByRole("radio", { name: "Movimientos" }));
    expect(within(await region("Hoy")).getByText("Entró un visitante")).toBeInTheDocument();
    expect(
      within(await region("Ayer")).getByText("Salió una persona de la unidad"),
    ).toBeInTheDocument();
    expect(screen.getByText(/no muestra nombres ni documentos/)).toBeInTheDocument();
  });

  it("says there is nothing yet, and that a long list is cut", async () => {
    const packages: ReturnType<typeof parcel>[] = [];
    serveUnit({
      packages,
      movements: Array.from({ length: 50 }, (_, n) => movement({ event_id: String(n) })),
    });
    renderAt(`${HOME}/paquetes`);
    expect(await screen.findByText("No hay paquetes todavía")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("radio", { name: "Movimientos" }));
    expect(await screen.findByText("Mostramos los 50 más recientes.")).toBeInTheDocument();
  });

  it("gives a household member the packages only", async () => {
    serveUnit({ standing: standingAs("household"), packages: [parcel()] });
    renderAt(`${HOME}/paquetes`);
    expect(await screen.findByText("Caja mediana")).toBeInTheDocument();
    expect(screen.getByText(/A ti no te llega correo/)).toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: "Movimientos" })).not.toBeInTheDocument();
  });
});

describe("Personas", () => {
  const PAGE = `${HOME}/mi-unidad/personas`;

  async function open(kind: "owner" | "tenant" | "household", people: (typeof CHILD)[]) {
    serveUnit({ standing: standingAs(kind), people });
    renderAt(PAGE);
    await region("Quiénes viven aquí");
    return userEvent.setup();
  }

  it("registers a household member under oneself, and says the invitation is on its way", async () => {
    const people = [ME_OWNER];
    const user = await open("owner", people);
    const sent = capture("household", { person_id: "x", relation: {} }, 201);
    await user.click(screen.getByRole("button", { name: "Agregar a alguien del hogar" }));
    const card = within(screen.getByRole("dialog", { name: "Agregar al hogar" }));
    await user.click(card.getByRole("button", { name: "Agregar al hogar" }));
    expect(card.getByText("Escribe el nombre completo.")).toBeInTheDocument();
    expect(card.getByText("Escribe el número de documento.")).toBeInTheDocument();
    expect(card.getByText("Escribe un correo válido.")).toBeInTheDocument();
    expect(sent).toHaveLength(0);

    await user.type(card.getByLabelText("Nombre completo"), "Sara Díaz");
    await user.selectOptions(card.getByLabelText("Tipo de documento"), "CE");
    await user.type(card.getByLabelText(/^Número de documento/), "123");
    await user.type(card.getByLabelText(/^Correo/), "sara@correo.com");
    people.push({ ...CHILD, id: "r-new", person_id: "r-new", full_name: "Sara Díaz" });
    await user.click(card.getByRole("button", { name: "Agregar al hogar" }));
    expect(
      await screen.findByText(/Agregaste a Sara Díaz al hogar\. La administración/),
    ).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Retirar a Sara Díaz" })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(sent[0]?.body).toEqual({
      sponsor_person_id: PERSON_ID,
      person: {
        full_name: "Sara Díaz",
        is_minor: false,
        document_type: "CE",
        document_number: "123",
        email: "sara@correo.com",
      },
    });
  });

  it("asks nothing but the name of a minor", async () => {
    const user = await open("tenant", [{ ...TENANT, person_id: PERSON_ID }]);
    const sent = capture("household", { person_id: "x", relation: {} }, 201);
    await user.click(screen.getByRole("button", { name: "Agregar a alguien del hogar" }));
    const card = within(screen.getByRole("dialog"));
    expect(card.getByText(/Su acceso termina cuando termine tu contrato/)).toBeInTheDocument();
    await user.click(card.getByRole("radio", { name: "Menor de edad" }));
    expect(card.queryByLabelText(/^Correo/)).not.toBeInTheDocument();
    await user.type(card.getByLabelText("Nombre completo"), "Luis");
    await user.click(card.getByRole("button", { name: "Agregar al hogar" }));
    expect(await screen.findByText("Agregaste a Luis al hogar.")).toBeInTheDocument();
    expect(sent[0]?.body).toMatchObject({ person: { full_name: "Luis", is_minor: true } });
  });

  it("registers a tenant with their dates", async () => {
    const user = await open("owner", [ME_OWNER]);
    const sent = capture("tenants", { person_id: "x", relation: {} }, 201);
    await user.click(screen.getByRole("button", { name: "Registrar un arrendatario" }));
    const card = within(screen.getByRole("dialog", { name: "Registrar arrendatario" }));
    await user.type(card.getByLabelText("Nombre completo"), "Camilo Ortiz");
    await user.type(card.getByLabelText(/^Número de documento/), "456");
    await user.type(card.getByLabelText(/^Correo/), "camilo@correo.com");
    await user.click(card.getByRole("button", { name: "Registrar arrendatario" }));
    expect(card.getByText("Elige un fin que no sea anterior al inicio.")).toBeInTheDocument();
    await user.type(card.getByLabelText(/^Termina/), dayFromNow(365));
    await user.click(card.getByRole("button", { name: "Registrar arrendatario" }));
    expect(await screen.findByText(/Registraste a Camilo Ortiz como arrendatario/)).toBeVisible();
    expect(sent[0]?.body).toMatchObject({ start: dayFromNow(0), end: dayFromNow(365) });
  });

  it("keeps the form and what was typed when the backend refuses it", async () => {
    const user = await open("owner", [ME_OWNER]);
    refuse("post", "household", 409);
    await user.click(screen.getByRole("button", { name: "Agregar a alguien del hogar" }));
    const card = within(screen.getByRole("dialog"));
    await user.click(card.getByRole("radio", { name: "Menor de edad" }));
    await user.type(card.getByLabelText("Nombre completo"), "Luis");
    await user.click(card.getByRole("button", { name: "Agregar al hogar" }));
    expect(await card.findByRole("alert")).toHaveTextContent("No pudimos registrar");
    expect(screen.queryByText("backend words")).not.toBeInTheDocument();
    expect(card.getByLabelText("Nombre completo")).toHaveValue("Luis");
    await user.click(card.getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("removes only whom one registered, after asking", async () => {
    const other = { ...CHILD, id: "r-other", full_name: "De Andrés", sponsor_person_id: "x" };
    const people = [ME_OWNER, CHILD, other];
    const user = await open("owner", people);
    const sent = capture("relations/:relation/close", []);
    expect(screen.queryByRole("button", { name: "Retirar a De Andrés" })).not.toBeInTheDocument();
    const remove = screen.getByRole("button", { name: "Retirar a Martín Gómez" });
    await user.click(remove);
    const ask = within(screen.getByRole("group", { name: /¿Retirar a Martín Gómez/ }));
    await user.click(ask.getByRole("button", { name: "No" }));
    expect(sent).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "Retirar a Martín Gómez" }));
    people.splice(1, 1);
    await user.click(screen.getByRole("button", { name: "Sí, retirar" }));
    expect(await screen.findByText("Retiraste a Martín Gómez de la unidad.")).toBeInTheDocument();
    expect(sent[0]?.url).toContain("/relations/r-child/close");
    await vi.waitFor(() => {
      expect(screen.queryByText("Martín Gómez")).not.toBeInTheDocument();
    });
  });

  it("says a removal was refused", async () => {
    const user = await open("owner", [ME_OWNER, CHILD]);
    refuse("post", "relations/:relation/close", 409);
    await user.click(screen.getByRole("button", { name: "Retirar a Martín Gómez" }));
    await user.click(screen.getByRole("button", { name: "Sí, retirar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Ese vínculo ya había cambiado");
  });

  it("warns the owner that a lease ends soon, and extends it", async () => {
    const user = await open("owner", [ME_OWNER, { ...TENANT, valid_until: endOfDay(30) }]);
    const sent = capture("relations/:relation/lease-end", []);
    const lease = within(await region("Arriendo"));
    expect(lease.getByText("Termina pronto")).toBeInTheDocument();
    expect(lease.getByText(/Faltan 30 días para que termine/)).toBeInTheDocument();
    // While it is leased, the household is the tenant's to register.
    expect(screen.queryByRole("button", { name: /^Agregar/ })).not.toBeInTheDocument();
    expect(screen.getByText(/el hogar lo registra el arrendatario/)).toBeInTheDocument();
    await user.click(lease.getByRole("button", { name: "Extender" }));
    const card = within(screen.getByRole("dialog", { name: "Extender contrato" }));
    await user.type(card.getByLabelText(/^Nueva fecha de fin/), dayFromNow(30));
    await user.click(card.getByRole("button", { name: "Extender contrato" }));
    expect(card.getByText(/^Elige un día después del/)).toBeInTheDocument();
    await user.clear(card.getByLabelText(/^Nueva fecha de fin/));
    await user.type(card.getByLabelText(/^Nueva fecha de fin/), dayFromNow(400));
    await user.click(card.getByRole("button", { name: "Extender contrato" }));
    expect(await screen.findByText(/^Extendiste el contrato hasta el/)).toBeInTheDocument();
    expect(sent[0]).toMatchObject({ body: { end: dayFromNow(400) } });
  });

  it("marks a lease as not renewing after asking, and then nobody extends it", async () => {
    const people = [ME_OWNER, TENANT];
    const user = await open("owner", people);
    const sent = capture("relations/:relation/not-renewing", {});
    await user.click(await screen.findByRole("button", { name: "No renovar" }));
    await user.click(screen.getByRole("button", { name: "No" }));
    await user.click(screen.getByRole("button", { name: "No renovar" }));
    people[1] = { ...TENANT, not_renewing: true };
    await user.click(screen.getByRole("button", { name: "Sí, no renovar" }));
    expect(await screen.findByText("Marcaste que el contrato no se renueva.")).toBeInTheDocument();
    expect(await screen.findByText("No se renueva")).toBeInTheDocument();
    expect(sent).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Extender" })).not.toBeInTheDocument();
    // Now a successor may be registered.
    expect(screen.getByRole("button", { name: "Registrar un arrendatario" })).toBeInTheDocument();
  });

  it("says the mark was refused", async () => {
    const user = await open("owner", [ME_OWNER, TENANT]);
    refuse("post", "relations/:relation/not-renewing", 409);
    await user.click(await screen.findByRole("button", { name: "No renovar" }));
    await user.click(screen.getByRole("button", { name: "Sí, no renovar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cambiar el contrato");
  });

  it("moves the dates of a lease that has not started", async () => {
    const coming = { ...TENANT, valid_from: `${dayFromNow(10)}T05:00:00Z` };
    const user = await open("owner", [ME_OWNER, coming]);
    const sent = capture("relations/:relation/lease-dates", []);
    expect(screen.getByText("Por empezar")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cambiar fechas" }));
    const card = within(screen.getByRole("dialog", { name: "Cambiar fechas" }));
    const start = card.getByLabelText(/^Empieza/);
    expect(start).toHaveValue(dayFromNow(10));
    await user.clear(start);
    await user.type(start, dayFromNow(91));
    await user.click(card.getByRole("button", { name: "Guardar fechas" }));
    expect(card.getByText(/^Elige un día desde hoy hasta 90/)).toBeInTheDocument();
    await user.clear(start);
    await user.type(start, dayFromNow(20));
    await user.click(card.getByRole("button", { name: "Guardar fechas" }));
    expect(await screen.findByText("Cambiaste las fechas del arriendo.")).toBeInTheDocument();
    expect(sent[0]?.body).toEqual({ start: dayFromNow(20), end: dayFromNow(200) });
  });

  it("shows a tenant their own lease and who confirms it, with nothing to change in it", async () => {
    const roommate = personIn({ ...TENANT, id: "r-mate", full_name: "Otra Persona" });
    await open("tenant", [ME_OWNER, { ...TENANT, person_id: PERSON_ID }, roommate]);
    expect(screen.getAllByRole("region", { name: "Arriendo" })).toHaveLength(1);
    expect(screen.getByText(/La renovación la confirma el propietario/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Extender" })).not.toBeInTheDocument();
  });

  it("shows a household member the list and changes nothing", async () => {
    const minor = { ...CHILD, is_minor: true };
    await open("household", [ME_OWNER, minor]);
    expect(screen.getByText("Hogar, menor de edad, lo registraste tú")).toBeInTheDocument();
    expect(screen.getByText(/^Los cambios los hacen/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Agregar|^Registrar/ })).not.toBeInTheDocument();
  });

  it("says the household is full instead of offering a place", async () => {
    await open("owner", [
      ME_OWNER,
      { ...CHILD, id: "1" },
      { ...CHILD, id: "2" },
      { ...CHILD, id: "3" },
      { ...CHILD, id: "4" },
    ]);
    expect(screen.getByText(/ya tiene las 4 personas/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Agregar/ })).not.toBeInTheDocument();
  });

  it("offers to sign in when the session ended", async () => {
    serveUnit();
    refuse("get", "relations", 401);
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    renderAt(PAGE);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Tu sesión terminó");
    expect(within(alert).getByRole("link", { name: "Ingresar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });
});

describe("Visitantes, lists", () => {
  it("tells apart what still works from what does not", async () => {
    serveUnit({
      qrs: [
        qrCode(),
        qrCode({ id: "q-2", visitor_name: "Pedro Salas", valid_on: dayFromNow(-3) }),
        qrCode({ id: "q-3", visitor_name: "Ana Pardo", status: "void" }),
        qrCode({ id: "q-4", visitor_name: "Luz Mora", entered_at: daysFromNow(0) }),
      ],
      passes: [tempPass()],
    });
    renderAt(`${HOME}/visitantes`);
    const active = within(await region("Vigentes"));
    expect(active.getByText("2 vigentes")).toBeInTheDocument();
    const past = within(await region("Anteriores"));
    const states = past.getAllByRole("listitem").map((row) => row.textContent);
    expect(states).toEqual([
      expect.stringMatching(/^Pedro Salas.*Vencido$/),
      expect.stringMatching(/^Ana Pardo.*Anulado$/),
      expect.stringMatching(/^Luz Mora.*Usado$/),
    ]);
  });

  it("is only for the unit's owners and tenants", async () => {
    serveUnit({ standing: standingAs("household") });
    renderAt(`${HOME}/visitantes`);
    expect(await screen.findByText(/los manejan los propietarios/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Crear código" })).not.toBeInTheDocument();
  });
});
