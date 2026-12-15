import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { getAccessToken, setAccessToken } from "../../auth/session";

const TOKEN = { access_token: "token-1", token_type: "bearer", expires_in: 900 };
const ME = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "marta.rojas@correo.com",
  full_name: "Marta Rojas Díaz",
  is_platform_administrator: false,
};

async function fillAndSubmit(email = "marta.rojas@correo.com", password = "clave-larga-correcta") {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Correo electrónico"), email);
  await user.type(screen.getByLabelText("Contraseña"), password);
  await user.click(screen.getByRole("button", { name: "Ingresar" }));
}

const community = (id: string, name: string) => ({
  community_id: id,
  name,
  person_id: "00000000-0000-4000-8000-0000000000a1",
});

describe("sign-in page", () => {
  it("asks for the email and the password, and points the invited to their email", async () => {
    renderAt("/ingresar");
    expect(
      await screen.findByRole("heading", { name: "Ingresar a Mi Conjunto" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Correo electrónico")).toHaveAttribute("type", "email");
    expect(screen.getByLabelText("Contraseña")).toHaveAttribute("type", "password");
    expect(
      screen.getByText(/crea tu contraseña con el enlace que llegó a tu correo/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows and hides the password on request, and says where to turn when it is forgotten", async () => {
    const user = userEvent.setup();
    renderAt("/ingresar");
    const password = await screen.findByLabelText("Contraseña");
    const toggle = screen.getByRole("button", { name: "Mostrar" });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    await user.type(password, "clave-larga-correcta");
    await user.click(toggle);
    expect(screen.getByLabelText("Contraseña")).toHaveAttribute("type", "text");
    expect(screen.getByLabelText("Contraseña")).toHaveValue("clave-larga-correcta");
    expect(screen.getByRole("button", { name: "Ocultar" })).toHaveAttribute("aria-pressed", "true");
    await user.click(screen.getByRole("button", { name: "Ocultar" }));
    expect(screen.getByLabelText("Contraseña")).toHaveAttribute("type", "password");
    expect(screen.getByLabelText("Contraseña")).toHaveAccessibleDescription(
      /Si olvidaste tu contraseña, contacta al administrador\./,
    );
  });

  it("signs in: sends the credentials, keeps the token in memory and opens the account", async () => {
    let body: unknown = null;
    server.use(
      http.post("*/api/identity/token", async ({ request }) => {
        body = await request.json();
        return HttpResponse.json(TOKEN);
      }),
      http.get("*/api/identity/me", ({ request }) => {
        expect(request.headers.get("Authorization")).toBe("Bearer token-1");
        return HttpResponse.json(ME);
      }),
    );
    renderAt("/ingresar");
    await fillAndSubmit("  marta.rojas@correo.com ");
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
    expect(body).toEqual({ email: "marta.rojas@correo.com", password: "clave-larga-correcta" });
    expect(getAccessToken()).toBe("token-1");
  });

  it("shows the button as busy while the answer is pending", async () => {
    let answer: (() => void) | undefined;
    server.use(
      http.post("*/api/identity/token", async () => {
        await new Promise<void>((resolve) => {
          answer = resolve;
        });
        return HttpResponse.json({ detail: "Wrong email or password" }, { status: 401 });
      }),
    );
    renderAt("/ingresar");
    await fillAndSubmit();
    const busy = await screen.findByRole("button", { name: "Ingresando…" });
    expect(busy).toBeDisabled();
    expect(busy).toHaveAttribute("aria-busy", "true");
    answer?.();
    expect(await screen.findByRole("button", { name: "Ingresar" })).toBeEnabled();
  });

  it("tells a wrong login to check the data, and keeps what was typed", async () => {
    server.use(
      http.post("*/api/identity/token", () =>
        HttpResponse.json({ detail: "Wrong email or password" }, { status: 401 }),
      ),
    );
    renderAt("/ingresar");
    await fillAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "El correo o la contraseña no son correctos. Revísalos e inténtalo de nuevo.",
    );
    expect(screen.getByLabelText("Correo electrónico")).toHaveValue("marta.rojas@correo.com");
    expect(getAccessToken()).toBeNull();
    expect(screen.getByRole("button", { name: "Ingresar" })).toBeEnabled();
  });

  it("blocks the button for the wait the backend asks for, then lets the person try again", async () => {
    server.use(
      http.post("*/api/identity/token", () =>
        HttpResponse.json(
          { detail: "Too many failed attempts" },
          { status: 429, headers: { "Retry-After": "1" } },
        ),
      ),
    );
    renderAt("/ingresar");
    await fillAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Hubo demasiados intentos fallidos. Podrás volver a intentarlo en 1 minuto.",
    );
    expect(screen.getByRole("button", { name: "Ingresar" })).toBeDisabled();
    // The block lasts one second: wait well past it so a slow runner cannot make this flaky.
    await waitFor(
      () => {
        expect(screen.getByRole("button", { name: "Ingresar" })).toBeEnabled();
      },
      { timeout: 5000 },
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not block the button when the backend gives no wait", async () => {
    server.use(
      http.post("*/api/identity/token", () =>
        HttpResponse.json({ detail: "Too many failed attempts" }, { status: 429 }),
      ),
    );
    renderAt("/ingresar");
    await fillAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent("Espera unos minutos");
    expect(screen.getByRole("button", { name: "Ingresar" })).toBeEnabled();
  });

  it("asks to check the data on a validation error (422)", async () => {
    server.use(
      http.post("*/api/identity/token", () => HttpResponse.json({ detail: [] }, { status: 422 })),
    );
    renderAt("/ingresar");
    await fillAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent("Revisa los datos");
  });

  it("says the server could not be reached", async () => {
    server.use(http.post("*/api/identity/token", () => HttpResponse.error()));
    renderAt("/ingresar");
    await fillAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos conectarnos con el servidor. Revisa tu conexión e inténtalo de nuevo.",
    );
  });

  it("does not blame the person for a server error", async () => {
    server.use(
      http.post("*/api/identity/token", () =>
        HttpResponse.json({ detail: "boom" }, { status: 500 }),
      ),
    );
    renderAt("/ingresar");
    await fillAndSubmit();
    expect(await screen.findByRole("alert")).toHaveTextContent("Algo salió mal de nuestro lado");
  });

  it("sends someone who is already signed in to the account", async () => {
    setAccessToken("token-1");
    server.use(http.get("*/api/identity/me", () => HttpResponse.json(ME)));
    renderAt("/ingresar");
    expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
  });

  describe("lands each role where it belongs", () => {
    const A = "00000000-0000-4000-8000-0000000000c1";
    const B = "00000000-0000-4000-8000-0000000000c2";

    function signInAs(account: typeof ME, communities: ReturnType<typeof community>[]) {
      server.use(
        http.post("*/api/identity/token", () => HttpResponse.json(TOKEN)),
        http.get("*/api/identity/me", () => HttpResponse.json(account)),
        http.get("*/api/me/communities", () => HttpResponse.json({ communities })),
        http.get("*/api/communities/:id", () =>
          HttpResponse.json({
            id: A,
            name: "Torres del Parque",
            nit: "900123456-8",
            city: "Bogotá",
            address: "Calle 1 # 2-3",
            created_at: "2026-01-01T00:00:00Z",
          }),
        ),
        http.get("*/api/communities/:id/me", () =>
          HttpResponse.json({
            person_id: communities[0]?.person_id ?? "p",
            is_platform_administrator: account.is_platform_administrator,
            permissions: [],
            relations: [],
            temporary_pass_days: 1,
          }),
        ),
      );
    }

    it("opens the platform panel for a platform administrator, with no community at all", async () => {
      signInAs({ ...ME, is_platform_administrator: true }, []);
      renderAt("/ingresar");
      await fillAndSubmit();
      expect(
        await screen.findByRole("heading", { level: 1, name: "Plataforma" }),
      ).toBeInTheDocument();
    });

    it("opens the only community of a person who belongs to just one", async () => {
      signInAs(ME, [community(A, "Torres del Parque")]);
      renderAt("/ingresar");
      await fillAndSubmit();
      expect(
        await screen.findByRole("heading", { level: 1, name: "Torres del Parque" }),
      ).toBeInTheDocument();
    });

    it("shows the picker to a person with several communities", async () => {
      signInAs(ME, [community(A, "Torres del Parque"), community(B, "Mirador")]);
      renderAt("/ingresar");
      await fillAndSubmit();
      expect(await screen.findByRole("heading", { name: "Hola, Marta" })).toBeInTheDocument();
    });

    it("shows the picker when the role cannot be read", async () => {
      server.use(
        http.post("*/api/identity/token", () => HttpResponse.json(TOKEN)),
        http.get("*/api/identity/me", () => HttpResponse.json(ME)),
        http.get("*/api/me/communities", () => HttpResponse.error()),
      );
      renderAt("/ingresar");
      await fillAndSubmit();
      expect(await screen.findByRole("heading", { name: "Tus conjuntos" })).toBeInTheDocument();
    });
  });
});
