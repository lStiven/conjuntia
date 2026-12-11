import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { COMMUNITY_ID, RULES, STANDING, communityHandlers } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { setAccessToken } from "../../auth/session";

const PAGE = `/c/${COMMUNITY_ID}/reglas`;
const CONFIGURER = { ...STANDING, permissions: ["community.configure" as const] };

let nextChange = 0;
function change(rule: string, previous: string, next: string, byPlatform = false) {
  nextChange += 1;
  return {
    id: `00000000-0000-4000-8000-${nextChange.toString().padStart(12, "0")}`,
    rule,
    previous_value: previous,
    new_value: next,
    changed_by: "00000000-0000-4000-8000-000000000001",
    by_platform: byPlatform,
    changed_at: "2026-12-02T15:00:00Z",
  };
}

function open({
  rules = () => HttpResponse.json(RULES),
  changes = () => HttpResponse.json([]),
}: {
  rules?: () => Response | Promise<Response>;
  changes?: () => Response | Promise<Response>;
} = {}) {
  setAccessToken("token-1");
  server.use(
    ...communityHandlers(CONFIGURER),
    http.get("*/api/communities/:id/rules", rules),
    http.get("*/api/communities/:id/rules/changes", changes),
  );
  return renderAt(PAGE);
}

const field = (name: string) => screen.findByRole("textbox", { name });

describe("rules screen", () => {
  it("is a connected section that shows every group with the saved values", async () => {
    open();
    expect(
      await screen.findByRole("heading", { level: 1, name: "Reglas del conjunto" }),
    ).toHaveFocus();
    const menu = screen.getByRole("navigation", { name: "Secciones del conjunto" });
    expect(within(menu).getByRole("link", { name: "Reglas" })).toHaveAttribute("href", PAGE);
    expect(await screen.findByRole("region", { name: "Asambleas" })).toBeInTheDocument();
    for (const group of ["Sorteos", "Residentes", "Portería", "Coeficientes"]) {
      expect(screen.getByRole("region", { name: group })).toBeInTheDocument();
    }
    expect(await field("Días mínimos de aviso")).toHaveValue("15");
    expect(
      screen.getByRole("textbox", { name: "Días mínimos de aviso" }),
    ).toHaveAccessibleDescription("Entre 15 y 60. Antes de cada asamblea.");
    expect(screen.getByRole("textbox", { name: "Tolerancia sobre el 100 %" })).toHaveValue("0,050");
    const vote = screen.getByRole("group", { name: "Una unidad con pendientes puede votar" });
    expect(within(vote).getByRole("radio", { name: "No" })).toBeChecked();
    const frequency = screen.getByRole("group", { name: "Frecuencia del sorteo" });
    expect(within(frequency).getByRole("radio", { name: "Anual" })).toBeChecked();
    // Nothing changed yet: no save bar.
    expect(screen.queryByRole("button", { name: "Guardar cambios" })).not.toBeInTheDocument();
  });

  it("sends only the rules that changed, then shows them saved and refreshes the history", async () => {
    let sent: unknown;
    let historyCalls = 0;
    open({
      changes: () => {
        historyCalls += 1;
        return HttpResponse.json(
          historyCalls === 1 ? [] : [change("max_proxies_per_person", "2", "3")],
        );
      },
    });
    server.use(
      http.patch("*/api/communities/:id/rules", async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json({
          rules: {
            ...RULES,
            max_proxies_per_person: 3,
            lottery_frequency: "quarterly",
            coefficient_tolerance: "0.100",
          },
          changed: ["max_proxies_per_person", "lottery_frequency", "coefficient_tolerance"],
        });
      }),
    );
    const user = userEvent.setup();
    const proxies = await field("Poderes por persona");
    await user.clear(proxies);
    await user.type(proxies, "3");
    await user.click(screen.getByRole("radio", { name: "Trimestral" }));
    const tolerance = screen.getByRole("textbox", { name: "Tolerancia sobre el 100 %" });
    await user.clear(tolerance);
    await user.type(tolerance, "0,1");

    expect(screen.getByText("3 cambios sin guardar")).toBeInTheDocument();
    expect(screen.getByText("Poderes por persona: de 2 a 3")).toBeInTheDocument();
    expect(screen.getByText("Frecuencia del sorteo: de Anual a Trimestral")).toBeInTheDocument();
    expect(screen.getByText("Tolerancia sobre el 100 %: de 0,050 % a 0,1 %")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("Guardado: cambiaron 3 reglas.")).toBeInTheDocument();
    expect(sent).toEqual({
      max_proxies_per_person: 3,
      lottery_frequency: "quarterly",
      coefficient_tolerance: "0.1",
    });
    expect(screen.getByRole("textbox", { name: "Tolerancia sobre el 100 %" })).toHaveValue("0,100");
    const history = screen.getByRole("region", { name: "Historial de cambios" });
    expect(await within(history).findByText("Poderes por persona")).toBeInTheDocument();
  });

  it("says when the backend found nothing different to save", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ rules: RULES, changed: [] }),
      ),
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "Semestral" }));
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("No había nada distinto que guardar.")).toBeInTheDocument();
  });

  it("discards the pending changes", async () => {
    open();
    const user = userEvent.setup();
    const notice = await field("Días mínimos de aviso");
    await user.clear(notice);
    await user.type(notice, "20");
    await user.click(screen.getByRole("button", { name: "Descartar" }));
    expect(notice).toHaveValue("15");
    expect(screen.queryByText(/sin guardar/)).not.toBeInTheDocument();
  });

  it("marks a value that is not a number and sends nothing", async () => {
    let calls = 0;
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () => {
        calls += 1;
        return HttpResponse.json({ rules: RULES, changed: [] });
      }),
    );
    const user = userEvent.setup();
    const passes = await field("Pases temporales activos por unidad");
    await user.clear(passes);
    await user.type(passes, "2,5");
    expect(passes).toHaveAttribute("aria-invalid", "true");
    expect(passes).toHaveAccessibleDescription(
      "Entre 1 y 10. Escribe un número entero, sin puntos ni comas.",
    );
    const tolerance = screen.getByRole("textbox", { name: "Tolerancia sobre el 100 %" });
    await user.clear(tolerance);
    await user.type(tolerance, "mucho");
    expect(
      screen.getByText("Escribe un número, con coma decimal; por ejemplo 0,050."),
    ).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Revisa los valores marcados antes de guardar.",
    );
    expect(calls).toBe(0);
  });

  it("marks the rule the backend refused, without its English text", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json(
          { detail: "max_proxies_per_person must be between 0 and 5" },
          { status: 422 },
        ),
      ),
    );
    const user = userEvent.setup();
    const proxies = await field("Poderes por persona");
    await user.clear(proxies);
    await user.type(proxies, "9");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No se guardó nada: el sistema no aceptó algún valor.",
    );
    expect(proxies).toHaveAttribute("aria-invalid", "true");
    expect(
      screen.getByText("El sistema no aceptó este valor: revisa el rango de la regla."),
    ).toBeVisible();
    expect(screen.queryByText(/must be between/)).not.toBeInTheDocument();
    // Editing the refused rule clears its mark; the save still did not happen, so the alert stays.
    await user.type(proxies, "{Backspace}4");
    expect(proxies).not.toHaveAttribute("aria-invalid");
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });

  it("marks the rule FastAPI names, and the tolerance a domain refusal names", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json(
          { detail: [{ loc: ["body", "min_notice_days"], msg: "x", type: "int_type" }] },
          { status: 422 },
        ),
      ),
    );
    const user = userEvent.setup();
    const notice = await field("Días mínimos de aviso");
    await user.clear(notice);
    await user.type(notice, "90");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await waitFor(() => expect(notice).toHaveAttribute("aria-invalid", "true"));

    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json(
          { detail: "coefficient_tolerance has more than 3 decimals" },
          { status: 422 },
        ),
      ),
    );
    const tolerance = screen.getByRole("textbox", { name: "Tolerancia sobre el 100 %" });
    await user.clear(tolerance);
    await user.type(tolerance, "0,1234");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await waitFor(() => expect(tolerance).toHaveAttribute("aria-invalid", "true"));
    // The other refused rule, untouched since, keeps its mark only until it is sent again.
    expect(notice).not.toHaveAttribute("aria-invalid");
  });

  it("locks the form while a save is on its way", async () => {
    let answer: (() => void) | undefined;
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", async () => {
        await new Promise<void>((resolve) => {
          answer = resolve;
        });
        return HttpResponse.json({
          rules: { ...RULES, min_notice_days: 20 },
          changed: ["min_notice_days"],
        });
      }),
    );
    const user = userEvent.setup();
    const notice = await field("Días mínimos de aviso");
    await user.clear(notice);
    await user.type(notice, "20");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("button", { name: "Guardando…" })).toBeDisabled();
    expect(screen.getByRole("textbox", { name: "Poderes por persona" })).toBeDisabled();
    answer?.();
    expect(await screen.findByText("Guardado: cambió 1 regla.")).toBeInTheDocument();
    expect(notice).toBeEnabled();
  });

  it("lists an emptied field as empty, never with a dangling value", async () => {
    open();
    const user = userEvent.setup();
    await user.clear(await field("Días mínimos de aviso"));
    expect(screen.getByText("Días mínimos de aviso: de 15 a (vacío)")).toBeInTheDocument();
  });

  it("names both causes of a 409 when the tolerance was part of the change", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "conflict" }, { status: 409 }),
      ),
    );
    const user = userEvent.setup();
    const tolerance = await field("Tolerancia sobre el 100 %");
    await user.clear(tolerance);
    await user.type(tolerance, "0");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Si bajaste la tolerancia, el total de las unidades ya la supera",
    );
  });

  it("says someone else is saving when a 409 answers another rule", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "busy" }, { status: 409 }),
      ),
    );
    const user = userEvent.setup();
    const vote = await screen.findByRole("group", {
      name: "Una unidad con pendientes puede votar",
    });
    await user.click(within(vote).getByRole("radio", { name: "Sí" }));
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "otra persona está cambiando las reglas o las unidades",
    );
  });

  it("answers a refused save and an ended session", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "no" }, { status: 403 }),
      ),
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "Semestral" }));
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No tienes permiso para cambiar las reglas de este conjunto.",
    );

    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    await user.click(screen.getByRole("radio", { name: "Trimestral" }));
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Tu sesión terminó");
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });

  it("answers a lost connection and a server failure while saving", async () => {
    open();
    server.use(http.patch("*/api/communities/:id/rules", () => HttpResponse.error()));
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "Semestral" }));
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos conectar con el servidor",
    );

    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "x" }, { status: 404 }),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("No encontramos este conjunto."),
    );

    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "x" }, { status: 500 }),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await waitFor(() =>
      expect(screen.getByRole("alert")).toHaveTextContent("No pudimos guardar las reglas."),
    );
  });

  it("shows the history newest first, with readable values and who changed it", async () => {
    open({
      changes: () =>
        HttpResponse.json([
          change("coefficient_tolerance", "0.050", "0.100"),
          change("tenant_may_enter_lottery", "false", "true", true),
        ]),
    });
    const table = await screen.findByRole("table", { name: "Cambios de reglas" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3);
    const tolerance = within(table).getByRole("row", { name: /Tolerancia/ });
    expect(within(tolerance).getByText("0,050 %")).toBeInTheDocument();
    expect(within(tolerance).getByText("0,100 %")).toBeInTheDocument();
    expect(within(tolerance).getByText("Administración del conjunto")).toBeInTheDocument();
    expect(within(tolerance).getByText("2 de dic de 2026")).toBeInTheDocument();
    const lottery = within(table).getByRole("row", { name: /arrendatario/ });
    expect(within(lottery).getByText("Sí")).toBeInTheDocument();
    expect(within(lottery).getByText("Plataforma")).toBeInTheDocument();
  });

  it("says when there is no history, and offers to retry a failed one", async () => {
    let calls = 0;
    open({
      changes: () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "x" }, { status: 500 })
          : HttpResponse.json([]);
      },
    });
    const history = await screen.findByRole("region", { name: "Historial de cambios" });
    expect(await within(history).findByText("No pudimos cargar el historial.")).toBeVisible();
    const user = userEvent.setup();
    await user.click(within(history).getByRole("button", { name: "Reintentar" }));
    expect(
      await within(history).findByText(
        "Aún no hay cambios: el conjunto usa los valores por defecto.",
      ),
    ).toBeVisible();
  });

  it("says it is loading while the rules are on their way", async () => {
    open({
      rules: async () => {
        await new Promise((resolve) => setTimeout(resolve, 50));
        return HttpResponse.json(RULES);
      },
    });
    expect(await screen.findByText("Cargando las reglas…")).toBeInTheDocument();
    expect(await field("Días mínimos de aviso")).toHaveValue("15");
  });

  it("answers a refused or failed load", async () => {
    open({ rules: () => HttpResponse.json({ detail: "no" }, { status: 403 }) });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No tienes permiso para ver las reglas de este conjunto.",
    );
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("offers to retry a failed load, and to sign in after an ended session", async () => {
    let calls = 0;
    const first = open({
      rules: () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({ detail: "boom" }, { status: 500 })
          : HttpResponse.json(RULES);
      },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar las reglas.");
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await field("Días mínimos de aviso")).toHaveValue("15");
    first.unmount();

    open({ rules: () => HttpResponse.json({ detail: "x" }, { status: 401 }) });
    server.use(
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("Tu sesión terminó");
  });

  it("answers a community it cannot find", async () => {
    open({ rules: () => HttpResponse.json({ detail: "x" }, { status: 404 }) });
    expect(await screen.findByRole("alert")).toHaveTextContent("No encontramos este conjunto.");
  });

  it("answers a malformed address as not found", async () => {
    open({ rules: () => HttpResponse.json({ detail: [] }, { status: 422 }) });
    expect(await screen.findByRole("alert")).toHaveTextContent("No encontramos este conjunto.");
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });
});
