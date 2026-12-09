import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { renderAt } from "../../../tests/render";

describe("public page", () => {
  it("says in plain words what the product is, and offers to sign in", async () => {
    renderAt("/");
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Tu conjunto, fuera del cuaderno y del grupo de WhatsApp",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText(/resuelven en el celular lo que hoy resuelven/)).toBeInTheDocument();
    const hero = screen.getByRole("link", { name: "Quiero una demo" });
    expect(hero).toHaveAttribute("href", "#demo");
    const signIn = screen.getAllByRole("link", { name: "Ingresar" });
    expect(signIn).toHaveLength(2); // the header and the hero
    for (const link of signIn) {
      expect(link).toHaveAttribute("href", "/ingresar");
    }
  });

  it("navigates to its sections from the header", async () => {
    renderAt("/");
    const nav = await screen.findByRole("navigation", { name: "Secciones" });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.getAttribute("href")),
    ).toEqual(["#resuelve", "#dia", "#empezar", "#estado"]);
  });

  it("sums up what it is for in five verbs", async () => {
    renderAt("/");
    const list = within(await screen.findByRole("region", { name: "En pocas palabras" }));
    for (const verb of ["Dejar entrar", "Avisar", "Reservar", "Decidir", "Pedir"]) {
      expect(list.getByText(verb)).toBeInTheDocument();
    }
  });

  it("describes the three ways to use it", async () => {
    renderAt("/");
    const roles = within(
      await screen.findByRole("region", { name: "Una aplicación, tres maneras de usarla" }),
    );
    for (const role of ["Residentes", "Administración", "Portería"]) {
      expect(roles.getByRole("heading", { level: 3, name: role })).toBeInTheDocument();
    }
  });

  it("never presents a planned feature as working: each scene names the milestone that brings it", async () => {
    renderAt("/");
    const day = within(await screen.findByRole("region", { name: "Un día en el conjunto" }));
    expect(day.getAllByText("Funciona en el servidor, la pantalla llega después")).toHaveLength(2);
    expect(day.getByText("Se construye en el hito 11: asambleas")).toBeInTheDocument();
    expect(day.getByText("Se construye en el hito 13: reservas")).toBeInTheDocument();
    expect(day.getAllByText(/^Se construye en el hito/)).toHaveLength(2);
    expect(day.getAllByRole("figure")).toHaveLength(4);
  });

  it("labels each illustration with what it shows", async () => {
    renderAt("/");
    expect(
      await screen.findByRole("figure", { name: /Pase de visitante con código QR/ }),
    ).toBeInTheDocument();
    expect(screen.getByRole("figure", { name: /Lista de paquetes/ })).toBeInTheDocument();
    expect(screen.getByRole("figure", { name: /Calendario del salón social/ })).toBeInTheDocument();
    expect(screen.getByRole("figure", { name: /Votación de ejemplo/ })).toBeInTheDocument();
    expect(
      screen.getByRole("figure", { name: /Ilustración de cuatro avisos/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Así se verá cuando esté terminado/)).toBeInTheDocument();
  });

  it("explains what already works today, step by step", async () => {
    renderAt("/");
    const steps = within(await screen.findByRole("region", { name: "Cómo se empieza hoy" }));
    expect(steps.getByText("Funciona en el servidor, sin pantalla todavía")).toBeInTheDocument();
    expect(steps.queryByText(/ya funciona/)).not.toBeInTheDocument();
    expect(steps.getByText("Se registra el conjunto")).toBeInTheDocument();
    expect(steps.getByText("Se invita a las personas")).toBeInTheDocument();
    expect(steps.getByText("Cada quien crea su contraseña")).toBeInTheDocument();
  });

  it("states what works and what does not, with the date it was measured", async () => {
    renderAt("/");
    const status = within(await screen.findByRole("region", { name: "Qué funciona y qué viene" }));
    expect(status.getByText(/Medido el 9 de diciembre de 2026/)).toBeInTheDocument();
    expect(status.getAllByText("Disponible")).toHaveLength(7);
    expect(status.getByText("Hito 11, el siguiente")).toBeInTheDocument();
    expect(status.getByText("Asambleas y votaciones")).toBeInTheDocument();
  });

  it("sends nothing when the demo form is submitted, and never shows a success", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    renderAt("/");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Tu nombre"), "Marta");
    await user.type(screen.getByLabelText("Correo electrónico"), "marta@correo.com");
    await user.type(screen.getByLabelText("Nombre del conjunto"), "Los Cedros");
    await user.type(screen.getByLabelText("Número de unidades"), "312");
    await user.click(screen.getByRole("button", { name: "Solicitar demo" }));
    expect(fetchSpy).not.toHaveBeenCalled();
    expect(screen.getByRole("status")).toHaveTextContent("Todavía no se envía nada");
    expect(screen.queryByText(/gracias|enviada|recibimos/i)).not.toBeInTheDocument();
  });
});
