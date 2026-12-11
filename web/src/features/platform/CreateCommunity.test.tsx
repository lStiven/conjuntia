import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { ME } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { setAccessToken } from "../../auth/session";

const ID = "7a1d2b3c-0000-4000-8000-000000000001";
const COMMUNITY = {
  id: ID,
  name: "Conjunto Altos de Ejemplo",
  nit: "900123456-8",
  city: "Bogotá",
  address: "Carrera 15 # 98-42",
  created_at: "2026-12-11T15:00:00Z",
};

function signedIn() {
  setAccessToken("token-1");
  server.use(
    http.get("*/api/identity/me", () =>
      HttpResponse.json({ ...ME, is_platform_administrator: true }),
    ),
    http.get(`*/api/communities/${ID}`, () => HttpResponse.json(COMMUNITY)),
  );
}

function refuse(status: number) {
  return () => HttpResponse.json({ detail: "English text" }, { status });
}

async function fillCommunity(user: ReturnType<typeof userEvent.setup>) {
  await user.type(
    await screen.findByRole("textbox", { name: "Nombre del conjunto" }),
    COMMUNITY.name,
  );
  await user.type(screen.getByRole("textbox", { name: "NIT" }), " 900.123.456-8 ");
  await user.type(screen.getByRole("textbox", { name: "Ciudad" }), COMMUNITY.city);
  await user.type(screen.getByRole("textbox", { name: "Dirección" }), COMMUNITY.address);
  await user.click(screen.getByRole("button", { name: "Crear conjunto y continuar" }));
}

async function fillPerson(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByRole("textbox", { name: "Nombre completo" }), "Laura Pérez");
  await user.click(screen.getByRole("radio", { name: "Cédula de extranjería" }));
  await user.type(screen.getByRole("textbox", { name: "Número de documento" }), "52814390");
  await user.type(
    screen.getByRole("textbox", { name: "Correo electrónico" }),
    "laura.perez@correo.com",
  );
}

describe("create a community (screen 1.0, step 1)", () => {
  it("registers the community and goes on to its first administrator", async () => {
    signedIn();
    let sent: unknown = null;
    server.use(
      http.post("*/api/communities", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(COMMUNITY, { status: 201 });
      }),
    );
    renderAt("/plataforma/crear");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Crear un conjunto" }),
    ).toBeInTheDocument();
    const steps = screen.getByRole("list", { name: "Pasos" });
    expect(within(steps).getByText(/1\. Datos del conjunto/)).toHaveAttribute(
      "aria-current",
      "step",
    );
    const menu = screen.getByRole("navigation", { name: "Secciones de la plataforma" });
    expect(within(menu).getByRole("link", { name: "Crear conjunto" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    const user = userEvent.setup();
    await fillCommunity(user);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Primer administrador" }),
    ).toBeInTheDocument();
    // The NIT goes as typed (trimmed); its format is the backend's rule.
    expect(sent).toEqual({
      name: COMMUNITY.name,
      nit: "900.123.456-8",
      city: COMMUNITY.city,
      address: COMMUNITY.address,
    });
    const summary = await screen.findByRole("region", { name: "Resumen del conjunto" });
    expect(within(summary).getByText(COMMUNITY.nit)).toBeInTheDocument();
    expect(within(screen.getByRole("list", { name: "Pasos" })).getByText(/1\./)).toHaveTextContent(
      "(hecho)",
    );
    // Step 2 lives under "Crear conjunto", so the menu keeps it as the current section.
    expect(within(menu).getByRole("link", { name: "Crear conjunto" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it.each([
    [409, "Ese NIT ya está registrado"],
    [422, "el NIT va con su dígito de verificación"],
    [403, "Solo la administración de la plataforma"],
    [500, "Algo falló al guardar"],
  ])("says in Spanish why a %i was refused", async (status, message) => {
    signedIn();
    server.use(http.post("*/api/communities", refuse(status)));
    renderAt("/plataforma/crear");
    await fillCommunity(userEvent.setup());
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.queryByText("English text")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Crear conjunto y continuar" })).toBeEnabled();
  });

  it("offers to sign in again when the session ended", async () => {
    signedIn();
    server.use(
      http.post("*/api/communities", refuse(401)),
      http.post("*/api/identity/refresh", refuse(401)),
    );
    renderAt("/plataforma/crear");
    await fillCommunity(userEvent.setup());
    expect(await screen.findByRole("alert")).toHaveTextContent("Tu sesión terminó");
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });

  it("says when the server cannot be reached", async () => {
    signedIn();
    server.use(http.post("*/api/communities", () => HttpResponse.error()));
    renderAt("/plataforma/crear");
    await fillCommunity(userEvent.setup());
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos conectar");
  });

  it("cancels back to the platform start", async () => {
    signedIn();
    renderAt("/plataforma/crear");
    await userEvent.setup().click(await screen.findByRole("link", { name: "Cancelar" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Plataforma" }),
    ).toBeInTheDocument();
  });
});

describe("first administrator (screen 1.0, step 2)", () => {
  it("assigns at once a person whose address already has an account", async () => {
    signedIn();
    let assigned: unknown = null;
    server.use(
      http.post("*/api/identity/invitations", refuse(409)),
      http.post(`*/api/communities/${ID}/administrators`, async ({ request }) => {
        assigned = await request.json();
        return HttpResponse.json({ person_id: "p-1", assignment_id: "a-1" }, { status: 201 });
      }),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    expect(
      await screen.findByText(`Listo: Laura Pérez administra ${COMMUNITY.name}.`),
    ).toBeInTheDocument();
    expect(assigned).toEqual({
      full_name: "Laura Pérez",
      document_type: "CE",
      document_number: "52814390",
      email: "laura.perez@correo.com",
    });
    expect(screen.getByRole("heading", { name: "Administrador asignado" })).toHaveFocus();
    expect(screen.getByRole("link", { name: "Entrar al conjunto" })).toHaveAttribute(
      "href",
      `/c/${ID}`,
    );
    expect(screen.getByRole("link", { name: "Crear otro conjunto" })).toHaveAttribute(
      "href",
      "/plataforma/crear",
    );
  });

  it("invites a person without an account, then assigns without inviting again", async () => {
    signedIn();
    const invitations: unknown[] = [];
    server.use(
      http.post("*/api/identity/invitations", async ({ request }) => {
        invitations.push(await request.json());
        return HttpResponse.json(
          { id: "i-1", email: "laura.perez@correo.com", expires_at: "2026-12-14T20:00:00Z" },
          { status: 201 },
        );
      }),
      http.post(`*/api/communities/${ID}/administrators`, () =>
        HttpResponse.json({ person_id: "p-1", assignment_id: "a-1" }, { status: 201 }),
      ),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    expect(
      await screen.findByText(/Enviamos la invitación a laura.perez@correo.com/),
    ).toHaveTextContent("14 de diciembre de 2026");
    expect(invitations).toEqual([{ email: "laura.perez@correo.com", full_name: "Laura Pérez" }]);
    // Resending is its own action, because it replaces the previous link.
    await user.click(screen.getByRole("button", { name: "Reenviar invitación" }));
    await waitFor(() => expect(invitations).toHaveLength(2));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Asignar administrador" })).toBeEnabled(),
    );
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    expect(await screen.findByText(/^Listo: Laura Pérez administra/)).toBeInTheDocument();
    expect(invitations).toHaveLength(2);
  });

  it("invites a changed address instead of assigning it", async () => {
    signedIn();
    const invited: string[] = [];
    let assigned = 0;
    server.use(
      http.post("*/api/identity/invitations", async ({ request }) => {
        const body: unknown = await request.json();
        const email: unknown =
          typeof body === "object" && body !== null && "email" in body ? body.email : null;
        if (typeof email !== "string") {
          throw new Error("the invitation has no email");
        }
        invited.push(email);
        return HttpResponse.json(
          { id: "i-1", email, expires_at: "2026-12-14T20:00:00Z" },
          { status: 201 },
        );
      }),
      http.post(`*/api/communities/${ID}/administrators`, () => {
        assigned += 1;
        return HttpResponse.json({ person_id: "p-1", assignment_id: "a-1" }, { status: 201 });
      }),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    await screen.findByText(/Enviamos la invitación a laura.perez@correo.com/);
    const email = screen.getByRole("textbox", { name: "Correo electrónico" });
    await user.clear(email);
    await user.type(email, "laura.camargo@correo.com");
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    expect(
      await screen.findByText(/Enviamos la invitación a laura.camargo@correo.com/),
    ).toBeInTheDocument();
    expect(invited).toEqual(["laura.perez@correo.com", "laura.camargo@correo.com"]);
    expect(assigned).toBe(0);
  });

  it("never assigns from the resend button, even when the address has an account now", async () => {
    signedIn();
    let calls = 0;
    let assigned = 0;
    server.use(
      http.post("*/api/identity/invitations", () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json(
              { id: "i-1", email: "laura.perez@correo.com", expires_at: "2026-12-14T20:00:00Z" },
              { status: 201 },
            )
          : HttpResponse.json({ detail: "English text" }, { status: 409 });
      }),
      http.post(`*/api/communities/${ID}/administrators`, () => {
        assigned += 1;
        return HttpResponse.json({ person_id: "p-1", assignment_id: "a-1" }, { status: 201 });
      }),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    await user.click(await screen.findByRole("button", { name: "Reenviar invitación" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ya tiene una cuenta activa");
    expect(assigned).toBe(0);
  });

  it("sends one invitation for a double click", async () => {
    signedIn();
    let calls = 0;
    server.use(
      http.post("*/api/identity/invitations", async () => {
        calls += 1;
        await new Promise((resolve) => setTimeout(resolve, 30));
        return HttpResponse.json(
          { id: "i-1", email: "laura.perez@correo.com", expires_at: "2026-12-14T20:00:00Z" },
          { status: 201 },
        );
      }),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    const form = screen.getByRole("button", { name: "Asignar administrador" }).closest("form");
    if (form === null) {
      throw new Error("the form is missing");
    }
    form.requestSubmit();
    form.requestSubmit();
    await screen.findByText(/Enviamos la invitación/);
    expect(calls).toBe(1);
  });

  it.each([
    [401, "Tu sesión terminó"],
    [403, "Solo la administración de la plataforma"],
  ])("explains the assignment refused with a %i after the invitation", async (status, message) => {
    signedIn();
    server.use(
      http.post("*/api/identity/invitations", refuse(409)),
      http.post(`*/api/communities/${ID}/administrators`, refuse(status)),
      http.post("*/api/identity/refresh", refuse(401)),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("says when the assignment cannot reach the server", async () => {
    signedIn();
    server.use(
      http.post("*/api/identity/invitations", refuse(409)),
      http.post(`*/api/communities/${ID}/administrators`, () => HttpResponse.error()),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos conectar");
  });

  it("names every cause when the assignment is refused with a 409", async () => {
    signedIn();
    server.use(
      http.post("*/api/identity/invitations", refuse(409)),
      http.post(`*/api/communities/${ID}/administrators`, refuse(409)),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("aún no haya activado su cuenta");
    expect(alert).toHaveTextContent("documento ya esté registrado");
    expect(screen.getByRole("textbox", { name: "Nombre completo" })).toHaveValue("Laura Pérez");
  });

  it.each([
    ["the assignment", 404, "No encontramos este conjunto"],
    ["the assignment", 422, "Revisa los datos de la persona"],
    ["the assignment", 500, "Algo falló al guardar"],
    ["the invitation", 422, "Revisa los datos de la persona"],
    ["the invitation", 403, "Solo la administración de la plataforma"],
    ["the invitation", 500, "Algo falló al guardar"],
  ])("explains %s refused with a %i", async (which, status, message) => {
    signedIn();
    server.use(
      http.post(
        "*/api/identity/invitations",
        which === "the invitation" ? refuse(status) : refuse(409),
      ),
      http.post(`*/api/communities/${ID}/administrators`, refuse(status)),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
  });

  it("offers to sign in again when the invitation finds the session over", async () => {
    signedIn();
    server.use(
      http.post("*/api/identity/invitations", refuse(401)),
      http.post("*/api/identity/refresh", refuse(401)),
    );
    renderAt(`/plataforma/crear/${ID}`);
    const user = userEvent.setup();
    await fillPerson(user);
    await user.click(screen.getByRole("button", { name: "Asignar administrador" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Tu sesión terminó");
    expect(screen.getByRole("link", { name: "Ingresar" })).toBeInTheDocument();
  });

  it("draws a skeleton while the community loads", async () => {
    signedIn();
    server.use(
      http.get(`*/api/communities/${ID}`, async () => {
        await new Promise((resolve) => setTimeout(resolve, 50));
        return HttpResponse.json(COMMUNITY);
      }),
    );
    renderAt(`/plataforma/crear/${ID}`);
    expect(await screen.findByText("Cargando el conjunto…")).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "Resumen del conjunto" })).toBeInTheDocument();
  });

  it.each([
    [404, "No encontramos este conjunto.", "Volver al inicio"],
    [403, "Solo la administración de la plataforma", "Volver al inicio"],
    [401, "Tu sesión terminó", "Ingresar"],
  ])("answers a community that answers %i", async (status, message, way) => {
    signedIn();
    server.use(
      http.get(`*/api/communities/${ID}`, refuse(status)),
      http.post("*/api/identity/refresh", refuse(401)),
    );
    renderAt(`/plataforma/crear/${ID}`);
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByRole("link", { name: way })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Nombre completo" })).not.toBeInTheDocument();
  });

  it("offers to retry when the community fails to load", async () => {
    signedIn();
    let calls = 0;
    server.use(
      http.get(`*/api/communities/${ID}`, () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 400 })
          : HttpResponse.json(COMMUNITY);
      }),
    );
    renderAt(`/plataforma/crear/${ID}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar el conjunto");
    await userEvent.setup().click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("region", { name: "Resumen del conjunto" })).toBeInTheDocument();
  });
});
