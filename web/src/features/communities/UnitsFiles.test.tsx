import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  COMMUNITY_ID,
  OTHER_COMMUNITY_ID,
  STANDING,
  communityHandlers,
  unitBody,
} from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import { setAccessToken } from "../../auth/session";
import { saveFile } from "../../components/file-drop/saveFile";

vi.mock("../../components/file-drop/saveFile", () => ({
  saveFile: vi.fn<(file: File) => void>(),
}));

afterEach(() => {
  vi.clearAllMocks();
});

const MANAGER = { ...STANDING, permissions: ["units.manage" as const] };
const TOWERS = [
  unitBody("A", "101", "20.000000"),
  unitBody("A", "504", "30.000000"),
  unitBody("B", "101", "50.000000"),
];
const CARD = "Varias unidades con un archivo";
const NEW = "tower,number,coefficient\n1,101,0.400000\n";
const CHANGED = "tower,number,coefficient\nA,101,19.000000\nB,101,50\n";

function open(units: unknown[] = []) {
  setAccessToken("token-1");
  server.use(
    ...communityHandlers(MANAGER),
    http.get("*/api/communities/:id/units", () => HttpResponse.json(units)),
  );
  return renderAt(`/c/${COMMUNITY_ID}/unidades`);
}

const answerLoad = (body: Record<string, unknown>, status = 201) =>
  http.post("*/api/communities/:id/units", () => HttpResponse.json(body, { status }));
const answerUpdate = (body: Record<string, unknown>, status = 200) =>
  http.patch("*/api/communities/:id/units", () => HttpResponse.json(body, { status }));

const card = async () => within(await screen.findByRole("region", { name: CARD }));

async function pick(text: string, name = "unidades.csv") {
  const user = userEvent.setup();
  const file = new File([text], name, { type: "application/vnd.ms-excel" });
  await user.upload((await card()).getByLabelText("Archivo CSV"), file);
  return user;
}

/** Picks the file and sends it with the button that says what it does. */
async function send(text: string, action: RegExp) {
  const user = await pick(text);
  await user.click(await (await card()).findByRole("button", { name: action }));
  return user;
}

async function chooseUpdate() {
  await userEvent.click((await card()).getByRole("radio", { name: "Cambiar coeficientes" }));
}

async function sendUpdate(text = CHANGED) {
  await chooseUpdate();
  return send(text, /^Cambiar \d+ coeficiente/);
}

describe("creating units with a file", () => {
  it("shows what the file would do, sends it as it is, and reads the list again", async () => {
    open();
    let received: { type: string | null; text: string } | null = null;
    let created = false;
    server.use(
      http.get("*/api/communities/:id/units", () =>
        HttpResponse.json(created ? [unitBody("1", "101", "0.400000")] : []),
      ),
      http.post("*/api/communities/:id/units", async ({ request }) => {
        received = { type: request.headers.get("content-type"), text: await request.text() };
        created = true;
        return HttpResponse.json(
          { units_created: 1, skipped: [], total_coefficient: "0.400000" },
          { status: 201 },
        );
      }),
    );
    const user = await pick(NEW);
    const found = await screen.findByRole("heading", { name: "1 unidad nueva" });
    expect(found).toHaveFocus();
    expect(screen.getByText("Torre 1, apto 101").closest("li")).toHaveTextContent("0,400000 %");
    expect(screen.getByText("El total queda en 0,400000 %.")).toBeInTheDocument();
    expect(received).toBeNull();

    await user.click(screen.getByRole("button", { name: "Crear 1 unidad" }));
    expect(await screen.findByRole("heading", { name: "1 unidad creada" })).toHaveFocus();
    expect(screen.getByText("El total del conjunto es 0,400000 %.")).toBeInTheDocument();
    expect(received).toEqual({ type: "text/csv", text: NEW });
    expect(await screen.findByRole("link", { name: "Torre 1 101" })).toBeInTheDocument();
  });

  it("sends the semicolons and decimal commas of a Spanish Excel as the backend reads them", async () => {
    open();
    let text = "";
    server.use(
      http.post("*/api/communities/:id/units", async ({ request }) => {
        text = await request.text();
        return HttpResponse.json(
          { units_created: 2, skipped: [], total_coefficient: "1.500000" },
          { status: 201 },
        );
      }),
    );
    await send("\uFEFFtower;number;coefficient\r\nB;1;0,5\r\nB;2;1\r\n", /^Crear 2 unidades$/);
    expect(await screen.findByRole("heading", { name: "2 unidades creadas" })).toBeInTheDocument();
    expect(text).toBe("tower,number,coefficient\nB,1,0.5\nB,2,1\n");
  });

  it("tells the errors by row before sending, and takes the corrected file", async () => {
    open(TOWERS);
    const user = await pick('tower,number,coefficient\nC,1,"0,4"\nC,,1\nC,3,1\n');
    const title = await screen.findByRole("heading", {
      name: "2 filas tienen errores. No se creó nada.",
    });
    expect(title).toHaveFocus();
    expect(screen.getByText("Fila 2:").closest("li")).toHaveTextContent(
      "Fila 2: el coeficiente «0,4» lleva coma. Escríbelo con punto: 0.4.",
    );
    expect(screen.getByText("Fila 3:").closest("li")).toHaveTextContent("falta el número.");
    expect(screen.queryByRole("button", { name: /^Crear/ })).not.toBeInTheDocument();

    const input = (await card()).getByLabelText("Archivo CSV");
    const picker = vi.spyOn(input, "click");
    await user.click(screen.getByRole("button", { name: "Elegir el archivo corregido" }));
    expect(picker).toHaveBeenCalledOnce();
    await pick("tower,number,coefficient\nC,1,0.4\n");
    expect(await screen.findByRole("button", { name: "Crear 1 unidad" })).toBeInTheDocument();
    expect(screen.queryByText(/tienen errores/)).not.toBeInTheDocument();
  });

  it("offers nothing to send when every unit exists", async () => {
    open(TOWERS);
    await pick("tower,number,coefficient\nA,101,1\n");
    expect(
      await screen.findByRole("heading", { name: "Todas las unidades del archivo ya existen" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Crear/ })).not.toBeInTheDocument();
  });

  it("says when somebody created them first", async () => {
    open();
    server.use(
      answerLoad(
        {
          units_created: 0,
          skipped: [{ line: 2, tower: "1", number: "101", reason: "Already exists" }],
          total_coefficient: "0.400000",
        },
        200,
      ),
    );
    await send(NEW, /^Crear/);
    expect(
      await screen.findByRole("heading", { name: "No se creó ninguna unidad" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/1 unidad ya existía y se dejó igual\./)).toBeInTheDocument();
    expect(screen.queryByText(/Already exists/)).not.toBeInTheDocument();
  });

  it("starts over with another file, with the focus on the card", async () => {
    open();
    server.use(answerLoad({ units_created: 1, skipped: [], total_coefficient: "0.400000" }));
    const user = await send(NEW, /^Crear/);
    await user.click(await screen.findByRole("button", { name: "Usar otro archivo" }));
    expect(screen.getByRole("heading", { name: CARD })).toHaveFocus();
    expect(screen.queryByText("1 unidad creada")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Arrastra el archivo/ })).toBeVisible();
  });

  it("keeps the focus while sending, ignores a second press and takes no other file", async () => {
    open(TOWERS);
    let posts = 0;
    const gate = Promise.withResolvers<void>();
    server.use(
      http.post("*/api/communities/:id/units", async () => {
        posts += 1;
        await gate.promise;
        return HttpResponse.json(
          { units_created: 1, skipped: [], total_coefficient: "1.000000" },
          { status: 201 },
        );
      }),
    );
    const user = await send(NEW, /^Crear/);
    const sending = await screen.findByRole("button", { name: "Enviando…" });
    expect(sending).toHaveFocus();
    expect(sending).toHaveAttribute("aria-disabled", "true");
    await user.click(sending);
    const input = screen.getByLabelText("Archivo CSV");
    expect(input).toBeDisabled();
    const picker = vi.spyOn(input, "click");
    await user.click(screen.getByRole("button", { name: "Cambiar el archivo unidades.csv" }));
    expect(picker).not.toHaveBeenCalled();
    expect(screen.getByRole("radio", { name: "Cambiar coeficientes" })).toBeDisabled();
    gate.resolve();
    expect(await screen.findByText("1 unidad creada")).toBeInTheDocument();
    expect(posts).toBe(1);
  });

  it("lists the rows the backend refused, its text marked as technical", async () => {
    open();
    const errors = [
      { line: 2, message: "Invalid coefficient" },
      { line: 7, message: "Repeats a row" },
    ];
    server.use(answerLoad({ detail: { message: "x", errors, truncated: true } }, 422));
    await send(NEW, /^Crear/);
    expect(
      await screen.findByRole("heading", {
        name: "El archivo tiene filas con errores. No se creó nada.",
      }),
    ).toHaveFocus();
    expect(screen.getByText("Fila 2:")).toBeInTheDocument();
    expect(screen.getByText("Invalid coefficient")).toHaveAttribute("lang", "en");
    expect(screen.getByText("Fila 7:")).toBeInTheDocument();
    expect(screen.getByText(/Hay más errores/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Elegir el archivo corregido" })).toBeInTheDocument();
  });

  it.each([
    [408, "tardó demasiado"],
    [413, "demasiado grande"],
    [415, "no es un CSV"],
    [422, "no se pudo leer"],
    [403, "No tienes permiso para cargar"],
    [404, "No encontramos este conjunto"],
    [500, "No pudimos cargar el archivo"],
  ])("answers a %i in Spanish, with the button to try again", async (status, text) => {
    open();
    server.use(answerLoad({ detail: "English detail" }, status));
    await send(NEW, /^Crear/);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(text);
    expect(alert).not.toHaveTextContent("English detail");
    expect(screen.getByRole("button", { name: "Crear 1 unidad" })).toBeInTheDocument();
  });

  it("answers a 409 in Spanish and reads the list again", async () => {
    open();
    let listed = 0;
    server.use(
      http.get("*/api/communities/:id/units", () => {
        listed += 1;
        return HttpResponse.json([]);
      }),
      answerLoad({ detail: "The community is busy" }, 409),
    );
    await send(NEW, /^Crear/);
    expect(await screen.findByRole("alert")).toHaveTextContent("Otra carga o actualización");
    await waitFor(() => {
      expect(listed).toBeGreaterThan(1);
    });
  });

  it("says the server could not be reached", async () => {
    open();
    server.use(http.post("*/api/communities/:id/units", () => HttpResponse.error()));
    await send(NEW, /^Crear/);
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos conectar");
  });

  it("offers to sign in again, and not to retry, when the session ended", async () => {
    open();
    server.use(
      answerLoad({ detail: "x" }, 401),
      http.post("*/api/identity/refresh", () =>
        HttpResponse.json({ detail: "x" }, { status: 401 }),
      ),
    );
    await send(NEW, /^Crear/);
    expect(await screen.findByRole("alert")).toHaveTextContent("Tu sesión terminó");
    expect((await card()).getByRole("link", { name: "Ingresar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Crear/ })).not.toBeInTheDocument();
  });

  it("does not carry a result into another community", async () => {
    const view = open();
    server.use(answerLoad({ units_created: 1, skipped: [], total_coefficient: "1.000000" }));
    await send(NEW, /^Crear/);
    expect(await screen.findByText("1 unidad creada")).toBeInTheDocument();
    await view.router.navigate({
      to: "/c/$communityId/unidades",
      params: { communityId: OTHER_COMMUNITY_ID },
    });
    await waitFor(() => {
      expect(screen.queryByText("1 unidad creada")).not.toBeInTheDocument();
    });
  });
});

describe("a new tower in a community that adds up to 100 %", () => {
  const tooMuch = answerLoad(
    { detail: { message: "Too much", total_coefficient: "100.400000" } },
    409,
  );

  it("says to lower the current coefficients first, before and after sending", async () => {
    open(TOWERS);
    server.use(tooMuch);
    const user = await pick(NEW);
    expect(await screen.findByText(/^El total queda por encima de 100 %/)).toHaveTextContent(
      "baja primero los coeficientes de las unidades actuales",
    );
    await user.click(screen.getByRole("button", { name: "Crear 1 unidad" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("el total sería 100,400000 %");
    expect(alert).toHaveTextContent("baja primero los coeficientes de las unidades actuales");
  });

  it("does not say it when there are no units yet: the file itself is wrong", async () => {
    open();
    server.use(tooMuch);
    await send(NEW, /^Crear/);
    expect(await screen.findByRole("alert")).not.toHaveTextContent("baja primero");
  });
});

describe("changing coefficients with a file", () => {
  it("shows the old and new values, sends the file and reads the list again", async () => {
    open(TOWERS);
    let text = "";
    let listed = 0;
    server.use(
      http.get("*/api/communities/:id/units", () => {
        listed += 1;
        return HttpResponse.json(TOWERS);
      }),
      http.patch("*/api/communities/:id/units", async ({ request }) => {
        text = await request.text();
        return HttpResponse.json({
          units_updated: 1,
          unchanged: [{ line: 3, tower: "B", number: "101" }],
          total_coefficient: "99.000000",
        });
      }),
    );
    await chooseUpdate();
    const user = await pick(CHANGED);
    expect(
      await screen.findByRole("heading", { name: "1 coeficiente cambia" }),
    ).toBeInTheDocument();
    expect(screen.getByText("20,000000 % → 19,000000 %")).toBeInTheDocument();
    expect(screen.getByText("El total pasa de 100,000000 % a 99,000000 %.")).toBeInTheDocument();
    expect(screen.getByText(/por debajo de 100 %/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cambiar 1 coeficiente" }));
    expect(
      await screen.findByRole("heading", { name: "1 coeficiente cambiado" }),
    ).toBeInTheDocument();
    expect(screen.getByText("El total del conjunto es 99,000000 %.")).toBeInTheDocument();
    expect(text).toBe(CHANGED);
    await waitFor(() => {
      expect(listed).toBe(2);
    });
  });

  it("names the units that do not exist, and sends nothing", async () => {
    open(TOWERS);
    await chooseUpdate();
    await pick("tower,number,coefficient\nD,101,1\n");
    expect(
      await screen.findByRole("heading", { name: "Una fila tiene un error. No se cambió nada." }),
    ).toBeInTheDocument();
    expect(screen.getByText("Fila 2:").closest("li")).toHaveTextContent(
      "la torre D no existe. Para agregarla, usa «Crear unidades».",
    );
  });

  it("explains a total above the limit, and reads the list again", async () => {
    open(TOWERS);
    let listed = 0;
    server.use(
      http.get("*/api/communities/:id/units", () => {
        listed += 1;
        return HttpResponse.json(TOWERS);
      }),
      answerUpdate({ detail: { message: "x", total_coefficient: "100.600000" } }, 409),
    );
    await sendUpdate("tower,number,coefficient\nA,101,20.6\n");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("No se cambió ningún coeficiente");
    expect(alert).toHaveTextContent("el total sería 100,600000 %");
    await waitFor(() => {
      expect(listed).toBe(2);
    });
  });

  it("says when somebody made the same change first", async () => {
    open(TOWERS);
    server.use(answerUpdate({ units_updated: 0, unchanged: [], total_coefficient: "99.000000" }));
    await sendUpdate();
    expect(
      await screen.findByRole("heading", { name: "Ningún coeficiente cambió" }),
    ).toBeInTheDocument();
  });

  it("says who may not change them", async () => {
    open(TOWERS);
    server.use(answerUpdate({ detail: "x" }, 403));
    await sendUpdate();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No tienes permiso para cambiar los coeficientes",
    );
  });

  it("is offered only when there are units to change", async () => {
    open();
    expect((await card()).queryByRole("radio")).not.toBeInTheDocument();
  });

  it("lets the file go when another thing is chosen", async () => {
    open(TOWERS);
    await pick(NEW);
    await screen.findByRole("button", { name: "Crear 1 unidad" });
    await chooseUpdate();
    expect(screen.queryByText("unidades.csv")).not.toBeInTheDocument();
    expect(screen.getByText(/^La plantilla trae las 3 unidades/)).toBeInTheDocument();
  });
});

/** The last file offered to be saved. */
const saved = async () => {
  const [file] = vi.mocked(saveFile).mock.lastCall ?? [];
  return { name: file?.name, text: await file?.text() };
};

describe("the template", () => {
  it("has only the columns to create units", async () => {
    open();
    await userEvent.click((await card()).getByRole("button", { name: "Descargar plantilla" }));
    const { name, text } = await saved();
    expect(name).toBe("plantilla-unidades.csv");
    expect(text).toContain("tower;number;coefficient\r\n");
    expect(text?.trim().split("\r\n")).toHaveLength(1);
  });

  it("has every unit to change its coefficient, and comes back with nothing to change", async () => {
    open(TOWERS);
    await chooseUpdate();
    await userEvent.click(screen.getByRole("button", { name: "Descargar las 3 unidades" }));
    const { text = "" } = await saved();
    expect(text).toContain("A;101;20,000000\r\nA;504;30,000000\r\nB;101;50,000000\r\n");
    await pick(text);
    expect(
      await screen.findByRole("heading", { name: "Ningún coeficiente cambia" }),
    ).toBeInTheDocument();
  });
});
