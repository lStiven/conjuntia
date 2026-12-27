import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  ERASE,
  GUARD,
  MANAGER,
  alert,
  button,
  id,
  movement,
  open as openAt,
  refuse,
  workingCamera,
  type User,
} from "../../../tests/door";
import { STANDING } from "../../../tests/fixtures";
import { server } from "../../../tests/server";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(workingCamera);

const FIRST = id("c1");
const SECOND = id("c2");
const VISITS = [
  movement({ event_id: id("e1"), kind: "exit", visitor_ref: FIRST }),
  movement({ event_id: id("e2"), visitor_ref: FIRST }),
  movement({ event_id: id("e3"), visitor_ref: SECOND }),
];
const open = (options: Parameters<typeof openAt>[0] = {}) =>
  openAt({ standing: MANAGER, movements: VISITS, at: "porteria/porterias", ...options });
const card = () => screen.findByRole("region", { name: "Borrar los datos de un visitante" });

async function find(user: User) {
  await user.type(await screen.findByLabelText("Documento del visitante"), "80123456");
  await user.click(await button("Buscar"));
}
const erased = (sent: { to: string }[]) =>
  sent.filter(({ to }) => to.startsWith("erase")).map(({ to }) => to);

describe("erasing a visitor's data", () => {
  it("shows the visits, warns, and erases every visitor of the document once", async () => {
    const { user, sent } = open();
    await find(user);
    const region = await card();
    expect(await within(region).findAllByRole("listitem")).toHaveLength(3);
    expect(region).toHaveTextContent("No se puede deshacer.");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(erased(sent)).toEqual([]);
    await user.click(await button("Borrar sus datos"));
    const done = await screen.findByText(/^Datos borrados\./);
    expect(done.closest("output")).toHaveFocus();
    expect(erased(sent)).toEqual([`erase ${FIRST}`, `erase ${SECOND}`]);
    expect(screen.queryByRole("button", { name: "Borrar sus datos" })).not.toBeInTheDocument();
    expect(screen.queryByText(/más recientes/)).not.toBeInTheDocument();
  });

  it("can be cancelled: nothing is erased and the document is forgotten", async () => {
    const { user, sent } = open();
    await find(user);
    await user.click(await button("Cancelar"));
    expect(screen.getByLabelText("Documento del visitante")).toHaveValue("");
    expect(screen.queryByRole("button", { name: "Borrar sus datos" })).not.toBeInTheDocument();
    expect(erased(sent)).toEqual([]);
  });

  it("admits that older visits may keep their data", async () => {
    const { user } = open({
      movements: Array.from({ length: 100 }, (_, n) =>
        movement({ event_id: id(`9${String(n)}`), visitor_ref: FIRST }),
      ),
    });
    await find(user);
    await user.click(await button("Borrar sus datos"));
    expect(await screen.findByText(/100 movimientos más recientes/)).toBeInTheDocument();
  });

  it("offers nothing to erase when no movement names a visitor", async () => {
    const { user } = open({ movements: [movement()] });
    await find(user);
    expect(await screen.findByText(/no tienen datos de un visitante/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Borrar sus datos" })).not.toBeInTheDocument();
  });

  it("never says it is done when one of them failed, and a retry starts over", async () => {
    const { user, sent } = open();
    await find(user);
    server.use(
      http.post(
        ERASE.replace(":visitor", SECOND),
        () => HttpResponse.json({ detail: "x" }, { status: 500 }),
        { once: true },
      ),
    );
    await user.click(await button("Borrar sus datos"));
    expect(await alert()).toHaveTextContent("No se confirmó el borrado.");
    expect(screen.queryByText(/^Datos borrados/)).not.toBeInTheDocument();
    await user.click(await button("Borrar sus datos"));
    await screen.findByText(/^Datos borrados/);
    expect(erased(sent)).toEqual([`erase ${FIRST}`, `erase ${FIRST}`, `erase ${SECOND}`]);
  });

  it.each([
    [undefined, "No se confirmó el borrado."],
    [401, "Tu sesión terminó."],
    [403, "No tienes permiso para borrar los datos de un visitante."],
    [404, "No encontramos a ese visitante."],
  ])("explains a %s", async (status, message) => {
    const { user } = open();
    await find(user);
    refuse("post", ERASE, status);
    await user.click(await button("Borrar sus datos"));
    expect(await alert()).toHaveTextContent(message);
  });

  it.each([
    ["the gate staff", GUARD],
    ["whoever only reads", { ...MANAGER, read_only: true }],
    ["whoever cannot search the log", { ...STANDING, permissions: ["units.manage" as const] }],
  ])("is not offered to %s", async (_who, standing) => {
    open({ standing });
    expect(await screen.findByText("1 portería")).toBeInTheDocument();
    expect(
      screen.queryByRole("region", { name: "Borrar los datos de un visitante" }),
    ).not.toBeInTheDocument();
  });
});
