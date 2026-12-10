import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";

const ACCOUNT = {
  id: "00000000-0000-4000-8000-000000000001",
  email: "a@b.co",
  full_name: "Marta Rojas",
};
const PASSWORD = "una-frase-bien-larga";

async function fill(password = PASSWORD, confirm = PASSWORD) {
  const user = userEvent.setup();
  await user.type(await screen.findByLabelText("Contraseña"), password);
  await user.type(screen.getByLabelText("Repite la contraseña"), confirm);
  await user.click(screen.getByRole("button", { name: "Crear contraseña" }));
}

function answer(status: number, body: Record<string, string>) {
  server.use(
    http.post("*/api/identity/invitations/activate", () => HttpResponse.json(body, { status })),
  );
}

describe("activate an invitation", () => {
  it("sends the token from the link with the new password, then offers to sign in", async () => {
    let sent: unknown = null;
    server.use(
      http.post("*/api/identity/invitations/activate", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(ACCOUNT, { status: 201 });
      }),
    );
    renderAt("/activate#token=abc.def");
    await fill();
    expect(
      await screen.findByText("Listo, Marta. Tu contraseña quedó creada."),
    ).toBeInTheDocument();
    expect(sent).toEqual({ token: "abc.def", password: PASSWORD });
    for (const link of screen.getAllByRole("link", { name: "Ingresar" })) {
      expect(link).toHaveAttribute("href", "/ingresar");
    }
  });

  it("takes the token out of the address bar, replacing the history entry", async () => {
    const { router } = renderAt("/activate#token=abc.def");
    expect(await screen.findByLabelText("Contraseña")).toBeInTheDocument();
    await vi.waitFor(() => {
      expect(router.state.location.hash).toBe("");
    });
    expect(router.history.location.href).not.toContain("abc.def");
    router.history.back();
    expect(router.history.location.href).not.toContain("abc.def");
  });

  it("asks twice and refuses a mismatch without calling the backend", async () => {
    let calls = 0;
    server.use(
      http.post("*/api/identity/invitations/activate", () => {
        calls += 1;
        return HttpResponse.json(ACCOUNT, { status: 201 });
      }),
    );
    renderAt("/activate#token=abc.def");
    await fill(PASSWORD, "otra-frase-distinta");
    expect(await screen.findByText("Las contraseñas no coinciden.")).toBeInTheDocument();
    expect(calls).toBe(0);
  });

  it("says a link without a token is incomplete and offers no form", async () => {
    renderAt("/activate");
    expect(await screen.findByText(/Este enlace está incompleto/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Contraseña")).not.toBeInTheDocument();
  });

  it("explains a dead invitation (404) in one text and stops offering the form", async () => {
    answer(404, { detail: "Invitation not found" });
    renderAt("/activate#token=abc.def");
    await fill();
    expect(await screen.findByText(/venció, ya se usó o fue reemplazado/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Contraseña")).not.toBeInTheDocument();
    expect(screen.queryByText("Invitation not found")).not.toBeInTheDocument();
  });

  it("sends a person who already has an account to sign in (409)", async () => {
    answer(409, { detail: "Account exists" });
    renderAt("/activate#token=abc.def");
    await fill();
    expect(await screen.findByText(/Ya tienes una cuenta con este correo/)).toBeInTheDocument();
    for (const link of screen.getAllByRole("link", { name: "Ingresar" })) {
      expect(link).toHaveAttribute("href", "/ingresar");
    }
  });

  it("states the password rule on 422 and keeps the form to try again", async () => {
    answer(422, { detail: "A password has at least 12 characters" });
    renderAt("/activate#token=abc.def");
    await fill();
    expect(
      await screen.findByText("La contraseña debe tener entre 12 y 128 caracteres."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Contraseña")).toBeInTheDocument();
  });

  it("treats a validation list on 422 as a mangled link, not as a weak password", async () => {
    server.use(
      http.post("*/api/identity/invitations/activate", () =>
        HttpResponse.json(
          { detail: [{ loc: ["body", "token"], msg: "too long", type: "x" }] },
          { status: 422 },
        ),
      ),
    );
    renderAt("/activate#token=abc.def");
    await fill();
    expect(await screen.findByText(/venció, ya se usó o fue reemplazado/)).toBeInTheDocument();
    expect(screen.queryByText(/entre 12 y 128/)).not.toBeInTheDocument();
  });

  it("says the server could not be reached when there is no answer", async () => {
    server.use(http.post("*/api/identity/invitations/activate", () => HttpResponse.error()));
    renderAt("/activate#token=abc.def");
    await fill();
    expect(await screen.findByText(/No pudimos conectarnos con el servidor/)).toBeInTheDocument();
  });

  it("says something went wrong on an unexpected error", async () => {
    answer(500, { detail: "boom" });
    renderAt("/activate#token=abc.def");
    await fill();
    expect(await screen.findByText(/Algo salió mal de nuestro lado/)).toBeInTheDocument();
  });
});
