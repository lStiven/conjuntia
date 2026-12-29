import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent, { type UserEvent } from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";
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

/** A rule's "Editar", once the rules are there (a role query by name is slow on this page). */
const editButton = async (label: string) => {
  // The skeleton shows the real titles, hidden from assistive technology: wait for the region.
  await screen.findByRole("region", { name: "Asambleas" }, { timeout: 3000 });
  openGroups();
  return screen.getByRole("button", { name: `Editar ${label}` });
};

/** Every group but the first starts folded: opens them all, as a person reads one by one. */
function openGroups() {
  for (const fold of screen.queryAllByRole("button", { name: /^Mostrar / })) {
    fireEvent.click(fold);
  }
}
/** The grid column a group sits in. */
const column = (name: string) => screen.getByRole("region", { name }).closest(".rules-col");
const pendingCard = () => screen.getByRole("region", { name: "Cambios sin guardar" });

/** Saves one rule; the read that follows the save fails with `status`. */
async function saveThenFailTheRead(status: number) {
  let reads = 0;
  open({
    rules: () => {
      reads += 1;
      return reads === 1
        ? HttpResponse.json(RULES)
        : HttpResponse.json({ detail: "x" }, { status });
    },
  });
  server.use(
    http.patch("*/api/communities/:id/rules", () =>
      HttpResponse.json({
        rules: { ...RULES, min_notice_days: 16 },
        changed: ["min_notice_days"],
      }),
    ),
  );
  const user = userEvent.setup();
  await setRule(user, "Días mínimos de aviso", "16");
  await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
  return user;
}

/** Opens a rule, types a value and keeps it with "Listo". */
async function setRule(user: UserEvent, label: string, value: string) {
  await user.click(await editButton(label));
  const input = screen.getByRole("textbox", { name: label });
  await user.clear(input);
  if (value !== "") {
    await user.type(input, value);
  }
  await user.click(screen.getByRole("button", { name: "Listo" }));
}

/** Opens a rule with options and keeps one of them. */
async function pickRule(user: UserEvent, label: string, option: string) {
  await user.click(await editButton(label));
  await user.click(
    within(screen.getByRole("group", { name: label })).getByRole("radio", { name: option }),
  );
  await user.click(screen.getByRole("button", { name: "Listo" }));
}

describe("rules screen", () => {
  it("is a connected section that reads every group's saved values first", async () => {
    open();
    expect(
      await screen.findByRole("heading", { level: 1, name: "Reglas del conjunto" }),
    ).toHaveFocus();
    const menu = screen.getByRole("navigation", { name: "Secciones del conjunto" });
    expect(within(menu).getByRole("link", { name: "Reglas" })).toHaveAttribute("href", PAGE);
    const assemblies = await screen.findByRole("region", { name: "Asambleas" });
    for (const group of ["Sorteos", "Residentes", "Portería", "Coeficientes"]) {
      expect(screen.getByRole("region", { name: group })).toBeInTheDocument();
    }
    expect(assemblies).toHaveTextContent(/Días mínimos de aviso.*15 días/);
    expect(assemblies).toHaveTextContent(/Una unidad con pendientes puede votar.*No/);
    expect(screen.getByRole("region", { name: "Sorteos" })).toHaveTextContent(/Anual/);
    expect(screen.getByRole("region", { name: "Coeficientes" })).toHaveTextContent("0,050 %");
    // Read first: no control is open, nothing is pending.
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar cambios" })).not.toBeInTheDocument();
    expect(pendingCard()).toHaveTextContent("Sin cambios. Pulsa Editar en una regla");
  });

  it("opens one rule at a time, steps a whole number between its ends and gives focus back", async () => {
    open();
    const user = userEvent.setup();
    await user.click(await editButton("Días mínimos de aviso"));
    const input = screen.getByRole("textbox", { name: "Días mínimos de aviso" });
    expect(input).toHaveFocus();
    expect(input).toHaveValue("15");
    expect(input).toHaveAccessibleDescription("Entre 15 y 60. Antes de cada asamblea.");
    expect(screen.getByText("15 días", { selector: "b" })).toBeInTheDocument();
    // The other rows wait until this one closes.
    expect(screen.getByRole("button", { name: "Editar Poderes por persona" })).toBeDisabled();
    // At the lower end "Restar uno" is off; "Sumar uno" steps.
    // At the lower end "Restar uno" is off but keeps focus; "Sumar uno" steps and says the value.
    const less = screen.getByRole("button", { name: "Restar uno" });
    expect(less).toHaveAttribute("aria-disabled", "true");
    await user.click(less);
    expect(screen.getByRole("textbox", { name: "Días mínimos de aviso" })).toHaveValue("15");
    await user.click(screen.getByRole("button", { name: "Sumar uno" }));
    expect(screen.getByRole("status")).toHaveTextContent("16 días");
    await user.click(screen.getByRole("button", { name: "Sumar uno" }));
    expect(screen.getByRole("textbox", { name: "Días mínimos de aviso" })).toHaveValue("17");
    await user.click(screen.getByRole("button", { name: "Restar uno" }));
    expect(screen.getByRole("textbox", { name: "Días mínimos de aviso" })).toHaveValue("16");
    await user.click(screen.getByRole("button", { name: "Listo" }));
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar Días mínimos de aviso" })).toHaveFocus();
    expect(screen.getByRole("region", { name: "Asambleas" })).toHaveTextContent("1 cambio");
  });

  it("steps from the lower end when the field holds no number, and stops at the upper one", async () => {
    open();
    const user = userEvent.setup();
    await user.click(await editButton("Duración del pase temporal"));
    const input = screen.getByRole("textbox", { name: "Duración del pase temporal" });
    await user.clear(input);
    await user.click(screen.getByRole("button", { name: "Sumar uno" }));
    expect(screen.getByRole("textbox", { name: "Duración del pase temporal" })).toHaveValue("1");
    await user.click(screen.getByRole("button", { name: "Sumar uno" }));
    expect(screen.getByRole("textbox", { name: "Duración del pase temporal" })).toHaveValue("2");
    expect(screen.getByRole("button", { name: "Sumar uno" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
  });

  it("puts a row back with Cancelar or Escape, and keeps it with Enter", async () => {
    let sent = 0;
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () => {
        sent += 1;
        return HttpResponse.json({ rules: RULES, changed: [] });
      }),
    );
    const user = userEvent.setup();
    await user.click(await editButton("Poderes por persona"));
    await user.type(screen.getByRole("textbox", { name: "Poderes por persona" }), "{Backspace}4");
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.getByRole("region", { name: "Asambleas" })).toHaveTextContent("2 poderes");
    expect(screen.getByRole("button", { name: "Editar Poderes por persona" })).toHaveFocus();

    // Escape closes the row from its buttons too.
    await user.click(screen.getByRole("button", { name: "Editar Poderes por persona" }));
    screen.getByRole("button", { name: "Listo" }).focus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Editar Poderes por persona" }));
    await user.type(
      screen.getByRole("textbox", { name: "Poderes por persona" }),
      "{Backspace}4{Escape}",
    );
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByText("1 cambio")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Editar Poderes por persona" }));
    await user.type(
      screen.getByRole("textbox", { name: "Poderes por persona" }),
      "{Backspace}4{Enter}",
    );
    expect(pendingCard()).toHaveTextContent(/Poderes por persona.*2 poderes.*4 poderes/);
    // Enter keeps the row; it never submits the form.
    expect(sent).toBe(0);
  });

  it("closes an options row with Escape and keeps a choice with Enter", async () => {
    open();
    const user = userEvent.setup();
    await user.click(await editButton("Frecuencia del sorteo"));
    expect(screen.getByRole("radio", { name: "Anual" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("radio", { name: "Anual" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Editar Frecuencia del sorteo" }));
    await user.click(screen.getByRole("radio", { name: "Semestral" }));
    await user.keyboard("{Enter}");
    expect(pendingCard()).toHaveTextContent(/Frecuencia del sorteo.*Anual.*Semestral/);
  });

  it("shows each change before and after, in its row and beside the rules, and undoes it", async () => {
    open();
    const user = userEvent.setup();
    await setRule(user, "Días mínimos de aviso", "20");
    await pickRule(user, "Un arrendatario puede participar", "Sí");

    const assemblies = screen.getByRole("region", { name: "Asambleas" });
    expect(assemblies).toHaveTextContent(/Antes: 15 días.*ahora:.*20 días/);
    expect(pendingCard()).toHaveTextContent(
      /Días mínimos de aviso.*Antes: 15 días.*ahora: 20 días/,
    );
    expect(pendingCard()).toHaveTextContent(/Un arrendatario puede participar.*No.*Sí/);
    expect(within(pendingCard()).getByText("2")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /2 cambios sin guardar/ })).toHaveAttribute(
      "href",
      "#rules-pending",
    );

    // Undone from its row.
    await user.click(
      within(assemblies).getByRole("button", { name: "Deshacer Días mínimos de aviso" }),
    );
    expect(assemblies).not.toHaveTextContent("20 días");
    // Undone from beside the rules.
    await user.click(
      within(pendingCard()).getByRole("button", {
        name: "Deshacer Un arrendatario puede participar",
      }),
    );
    expect(pendingCard()).toHaveTextContent("Sin cambios.");
  });

  it("forgets a change put back to the saved value, the tolerance compared as a decimal", async () => {
    open();
    const user = userEvent.setup();
    await setRule(user, "Tolerancia sobre el 100 %", "0,05");
    expect(pendingCard()).toHaveTextContent("Sin cambios.");
    await setRule(user, "Días mínimos de aviso", "20");
    await setRule(user, "Días mínimos de aviso", "015");
    expect(pendingCard()).toHaveTextContent("Sin cambios.");
  });

  it("keeps a row open, marked, while its value is not a number or out of range", async () => {
    open();
    const user = userEvent.setup();
    await user.click(await editButton("Pases temporales activos por unidad"));
    const passes = screen.getByRole("textbox", { name: "Pases temporales activos por unidad" });
    await user.clear(passes);
    await user.type(passes, "2,5");
    await user.click(screen.getByRole("button", { name: "Listo" }));
    expect(passes).toHaveAttribute("aria-invalid", "true");
    expect(passes).toHaveAccessibleDescription(
      "Entre 1 y 10. Pases que pueden estar vigentes a la vez. Escribe un número entero, sin puntos ni comas.",
    );
    await user.clear(passes);
    await user.type(passes, "40");
    expect(passes).not.toHaveAttribute("aria-invalid");
    await user.click(screen.getByRole("button", { name: "Listo" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Debe estar entre 1 y 10.");
    await user.click(screen.getByRole("button", { name: "Cancelar" }));

    await user.click(screen.getByRole("button", { name: "Editar Tolerancia sobre el 100 %" }));
    const tolerance = screen.getByRole("textbox", { name: "Tolerancia sobre el 100 %" });
    await user.clear(tolerance);
    await user.type(tolerance, "mucho");
    await user.click(screen.getByRole("button", { name: "Listo" }));
    expect(
      screen.getByText("Escribe un número, con coma decimal; por ejemplo 0,050."),
    ).toBeVisible();
    await user.clear(tolerance);
    await user.click(screen.getByRole("button", { name: "Listo" }));
    expect(tolerance).toHaveAttribute("aria-invalid", "true");
    expect(pendingCard()).toHaveTextContent("Sin cambios.");
  });

  it("sends only the rules that changed, then shows them saved and the history lit", async () => {
    let sent: unknown;
    let historyCalls = 0;
    const saved = {
      ...RULES,
      max_proxies_per_person: 3,
      lottery_frequency: "quarterly",
      coefficient_tolerance: "0.100",
    };
    // The server keeps what was saved: the read that follows the save must give it back.
    let stored: typeof RULES | typeof saved = RULES;
    const earlier = change("min_notice_days", "20", "15", true);
    const fresh = change("max_proxies_per_person", "2", "3");
    open({
      rules: () => HttpResponse.json(stored),
      changes: () => {
        historyCalls += 1;
        return HttpResponse.json(historyCalls === 1 ? [earlier] : [fresh, earlier]);
      },
    });
    server.use(
      http.patch("*/api/communities/:id/rules", async ({ request }) => {
        sent = await request.json();
        stored = saved;
        return HttpResponse.json({
          rules: saved,
          changed: ["max_proxies_per_person", "lottery_frequency", "coefficient_tolerance"],
        });
      }),
    );
    const user = userEvent.setup();
    await setRule(user, "Poderes por persona", "3");
    await pickRule(user, "Frecuencia del sorteo", "Trimestral");
    await setRule(user, "Tolerancia sobre el 100 %", "0,1");
    expect(pendingCard()).toHaveTextContent(/0,050 %.*0,1 %/);

    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(
      await screen.findByText("Cambios guardados: cambiaron 3 reglas. Ya están en el historial."),
    ).toBeInTheDocument();
    expect(sent).toEqual({
      max_proxies_per_person: 3,
      lottery_frequency: "quarterly",
      coefficient_tolerance: "0.1",
    });
    expect(screen.getByRole("region", { name: "Coeficientes" })).toHaveTextContent(
      /0,100 %.*Guardado|Guardado.*0,100 %/,
    );
    expect(screen.getAllByText("Guardado", { selector: ".pill" })).toHaveLength(3);
    const feed = await screen.findByRole("list", { name: "Cambios de reglas" });
    await waitFor(() => expect(within(feed).getAllByRole("listitem")).toHaveLength(2));
    const [first, second] = within(feed).getAllByRole("listitem");
    expect(first).toHaveClass("is-new");
    expect(second).not.toHaveClass("is-new");

    // The next edit clears what the save said.
    await setRule(user, "Días mínimos de aviso", "16");
    expect(screen.queryByText(/Cambios guardados/)).not.toBeInTheDocument();
    expect(screen.queryByText("Guardado", { selector: ".pill" })).not.toBeInTheDocument();
  });

  it("says when the backend found nothing different to save", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ rules: RULES, changed: [] }),
      ),
    );
    const user = userEvent.setup();
    await pickRule(user, "Frecuencia del sorteo", "Semestral");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByText("No había nada distinto que guardar.")).toBeInTheDocument();
  });

  it("discards the pending changes", async () => {
    open();
    const user = userEvent.setup();
    await setRule(user, "Días mínimos de aviso", "20");
    await user.click(screen.getByRole("button", { name: "Descartar" }));
    expect(screen.getByRole("region", { name: "Asambleas" })).not.toHaveTextContent("20 días");
    expect(pendingCard()).toHaveTextContent("Sin cambios.");
    expect(screen.queryByRole("link", { name: /sin guardar/ })).not.toBeInTheDocument();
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
    await setRule(user, "Poderes por persona", "4");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No se guardó nada: el sistema no aceptó algún valor.",
    );
    const mark = "El sistema no aceptó este valor. Debe estar entre 0 y 5.";
    expect(screen.getByText(mark)).toBeVisible();
    expect(screen.queryByText(/must be between/)).not.toBeInTheDocument();
    // Opening the refused rule shows its mark on the control; keeping a new value clears it.
    await user.click(screen.getByRole("button", { name: "Editar Poderes por persona" }));
    const proxies = screen.getByRole("textbox", { name: "Poderes por persona" });
    expect(proxies).toHaveAttribute("aria-invalid", "true");
    await user.clear(proxies);
    await user.type(proxies, "5{Enter}");
    expect(screen.queryByText(mark)).not.toBeInTheDocument();
    // The save still did not happen, so the alert stays.
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });

  it("drops a refusal mark with the change it named, and clears every mark on a good save", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "max_proxies_per_person is out of range" }, { status: 422 }),
      ),
    );
    const user = userEvent.setup();
    await setRule(user, "Poderes por persona", "4");
    await setRule(user, "Días mínimos de aviso", "20");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    const mark = "El sistema no aceptó este valor. Debe estar entre 0 y 5.";
    expect(await screen.findByText(mark)).toBeVisible();
    await user.click(
      within(pendingCard()).getByRole("button", { name: "Deshacer Poderes por persona" }),
    );
    expect(screen.queryByText(mark)).not.toBeInTheDocument();

    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({
          rules: { ...RULES, min_notice_days: 20 },
          changed: ["min_notice_days"],
        }),
      ),
    );
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    const done = await screen.findByText(
      "Cambios guardados: cambió 1 regla. Ya está en el historial.",
    );
    expect(done.closest("output")).toHaveFocus();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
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
    await setRule(user, "Días mínimos de aviso", "40");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    const assemblies = screen.getByRole("region", { name: "Asambleas" });
    await waitFor(() => expect(assemblies).toHaveTextContent("El sistema no aceptó este valor"));

    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json(
          { detail: "coefficient_tolerance has more than 3 decimals" },
          { status: 422 },
        ),
      ),
    );
    await setRule(user, "Tolerancia sobre el 100 %", "0,1234");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    const coefficients = screen.getByRole("region", { name: "Coeficientes" });
    await waitFor(() => expect(coefficients).toHaveTextContent("El sistema no aceptó este valor"));
    // The other refused rule, untouched since, keeps its mark only until it is sent again.
    expect(assemblies).not.toHaveTextContent("El sistema no aceptó este valor");
  });

  it("starts with Asambleas open and the rest folded, and never folds a group with a change", async () => {
    open();
    const user = userEvent.setup();
    // The skeleton shows the real titles, hidden from assistive technology: wait for the region.
    await screen.findByRole("region", { name: "Asambleas" }, { timeout: 3000 });
    expect(screen.getByRole("button", { name: "Ocultar Asambleas" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const fold = screen.getByRole("button", { name: "Mostrar Residentes" });
    expect(fold).toHaveAttribute("aria-expanded", "false");
    expect(
      screen.queryByRole("button", { name: "Editar Arrendatarios por unidad" }),
    ).not.toBeInTheDocument();

    await user.click(fold);
    expect(screen.getByRole("button", { name: "Editar Arrendatarios por unidad" })).toBeVisible();
    await setRule(user, "Arrendatarios por unidad", "3");
    expect(screen.getByRole("button", { name: "Ocultar Residentes" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );

    await user.click(screen.getByRole("button", { name: "Ocultar Asambleas" }));
    expect(
      screen.queryByRole("button", { name: "Editar Días mínimos de aviso" }),
    ).not.toBeInTheDocument();
  });

  it("keeps Asambleas and Sorteos in one column and the other three groups in the other", async () => {
    open();
    // The skeleton shows the real titles, hidden from assistive technology: wait for the region.
    await screen.findByRole("region", { name: "Asambleas" }, { timeout: 3000 });
    expect(column("Asambleas")).not.toBeNull();
    expect(column("Sorteos")).toBe(column("Asambleas"));
    expect(column("Residentes")).not.toBe(column("Asambleas"));
    expect(column("Portería")).toBe(column("Residentes"));
    expect(column("Coeficientes")).toBe(column("Residentes"));
  });

  it("lists three pending changes and says how many more, until asked for all", async () => {
    open();
    const user = userEvent.setup();
    await setRule(user, "Días mínimos de aviso", "20");
    await setRule(user, "Poderes por persona", "4");
    await setRule(user, "Días para ponerse al día", "5");
    expect(within(pendingCard()).getAllByRole("listitem")).toHaveLength(3);
    expect(within(pendingCard()).queryByRole("button", { name: /más$/ })).not.toBeInTheDocument();

    await setRule(user, "Arrendatarios por unidad", "3");
    expect(within(pendingCard()).getAllByRole("listitem")).toHaveLength(3);
    expect(within(pendingCard()).getByText("4", { selector: ".rules-count" })).toBeVisible();
    const more = within(pendingCard()).getByRole("button", { name: "y 1 más" });
    expect(more).toHaveAttribute("aria-expanded", "false");
    await user.click(more);
    expect(within(pendingCard()).getAllByRole("listitem")).toHaveLength(4);
    await user.click(within(pendingCard()).getByRole("button", { name: "Mostrar menos" }));
    expect(within(pendingCard()).getAllByRole("listitem")).toHaveLength(3);
  });

  it("brings back the changes kept before leaving the screen, and forgets them once saved or discarded", async () => {
    const first = open();
    const user = userEvent.setup();
    await setRule(user, "Días mínimos de aviso", "20");
    await setRule(user, "Poderes por persona", "4");
    first.unmount();

    open();
    expect(
      await screen.findByText("Recuperamos 2 cambios sin guardar de tu última visita."),
    ).toBeVisible();
    expect(pendingCard()).toHaveTextContent(/Días mínimos de aviso.*15 días.*20 días/);
    expect(pendingCard()).toHaveTextContent(/Poderes por persona.*2 poderes.*4 poderes/);

    await user.click(screen.getByRole("button", { name: "Descartar" }));
    expect(screen.queryByText(/Recuperamos .* de tu última visita/)).not.toBeInTheDocument();
    cleanup();
    open();
    // The skeleton shows the real titles, hidden from assistive technology: wait for the region.
    await screen.findByRole("region", { name: "Asambleas" }, { timeout: 3000 });
    expect(pendingCard()).toHaveTextContent("Sin cambios.");
  });

  it("drops a remembered value that is no longer different, or cannot be sent", async () => {
    window.sessionStorage.setItem(
      `mi-conjunto:rules-drafts:${COMMUNITY_ID}`,
      JSON.stringify({
        min_notice_days: String(RULES.min_notice_days),
        max_proxies_per_person: "muchos",
        lottery_frequency: "weekly",
        max_tenants_per_unit: 3,
        coefficient_tolerance: "0,1",
      }),
    );
    open();
    expect(
      await screen.findByText("Recuperamos 1 cambio sin guardar de tu última visita."),
    ).toBeVisible();
    expect(pendingCard()).toHaveTextContent(/Tolerancia sobre el 100 %.*0,050 %.*0,1 %/);
  });

  it("works the same when the browser refuses to store anything", async () => {
    const blocked = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    open();
    const user = userEvent.setup();
    await setRule(user, "Días mínimos de aviso", "20");
    expect(pendingCard()).toHaveTextContent(/Días mínimos de aviso.*15 días.*20 días/);
    blocked.mockRestore();

    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });
    cleanup();
    open();
    // The skeleton shows the real titles, hidden from assistive technology: wait for the region.
    await screen.findByRole("region", { name: "Asambleas" }, { timeout: 3000 });
    expect(pendingCard()).toHaveTextContent("Sin cambios.");
    vi.restoreAllMocks();
  });

  it("says the range of a refused tolerance as well", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json(
          { detail: "coefficient_tolerance has more than 3 decimals" },
          { status: 422 },
        ),
      ),
    );
    const user = userEvent.setup();
    await setRule(user, "Tolerancia sobre el 100 %", "0,1234");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(
      await screen.findByText(
        "El sistema no aceptó este valor. Debe estar entre 0 y 1, con hasta tres decimales.",
      ),
    ).toBeVisible();
  });

  it("locks the rules while a save is on its way", async () => {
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
    await setRule(user, "Días mínimos de aviso", "20");
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    expect(await screen.findByRole("button", { name: "Guardando…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Editar Poderes por persona" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Descartar" })).toBeDisabled();
    answer?.();
    expect(
      await screen.findByText("Cambios guardados: cambió 1 regla. Ya está en el historial."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar Poderes por persona" })).toBeEnabled();
  });

  it("names both causes of a 409 when the tolerance was part of the change", async () => {
    open();
    server.use(
      http.patch("*/api/communities/:id/rules", () =>
        HttpResponse.json({ detail: "conflict" }, { status: 409 }),
      ),
    );
    const user = userEvent.setup();
    await setRule(user, "Tolerancia sobre el 100 %", "0");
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
    await pickRule(user, "Una unidad con pendientes puede votar", "Sí");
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
    await pickRule(user, "Frecuencia del sorteo", "Semestral");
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
    await user.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Tu sesión terminó"));
    expect(screen.getByRole("link", { name: "Ingresar" })).toHaveAttribute("href", "/ingresar");
  });

  it("answers a lost connection and a server failure while saving", async () => {
    open();
    server.use(http.patch("*/api/communities/:id/rules", () => HttpResponse.error()));
    const user = userEvent.setup();
    await pickRule(user, "Frecuencia del sorteo", "Semestral");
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
    const feed = await screen.findByRole("list", { name: "Cambios de reglas" });
    const [tolerance, lottery] = within(feed).getAllByRole("listitem");
    expect(tolerance).toHaveTextContent(
      /Tolerancia sobre el 100 %.*Antes: 0,050 %.*ahora: 0,100 %.*2 de dic de 2026.*Administración del conjunto/,
    );
    expect(lottery).toHaveTextContent(/Un arrendatario puede participar.*No.*Sí.*Plataforma/);
    expect(tolerance).not.toHaveClass("is-new");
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
    expect(await editButton("Días mínimos de aviso")).toBeEnabled();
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
    expect(await editButton("Días mínimos de aviso")).toBeEnabled();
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

  it("keeps the rules and offers to retry when a later read fails for a passing reason", async () => {
    const user = await saveThenFailTheRead(500);
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar las reglas.");
    expect(screen.getByRole("button", { name: "Editar Días mínimos de aviso" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeVisible();
  });

  it("drops the rules from the screen when a later read says the access is gone", async () => {
    await saveThenFailTheRead(403);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No tienes permiso para ver las reglas de este conjunto.",
    );
    expect(screen.queryByRole("button", { name: /^Editar / })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("answers a malformed address as not found", async () => {
    open({ rules: () => HttpResponse.json({ detail: [] }, { status: 422 }) });
    expect(await screen.findByRole("alert")).toHaveTextContent("No encontramos este conjunto.");
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });
});
