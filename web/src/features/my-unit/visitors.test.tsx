import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { COMMUNITY_ID } from "../../../tests/fixtures";
import { renderAt } from "../../../tests/render";
import { server } from "../../../tests/server";
import {
  TOKEN,
  UNIT_API,
  dayFromNow,
  qrCode,
  refuse,
  serveUnit,
  tempPass,
} from "../../../tests/unit";
import { setAccessToken } from "../../auth/session";
import { drawQr } from "./qr";

const PAGE = `/c/${COMMUNITY_ID}/visitantes`;

beforeEach(() => {
  setAccessToken("token-1");
});

afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "canShare");
  Reflect.deleteProperty(navigator, "share");
  Reflect.deleteProperty(URL, "createObjectURL");
  Reflect.deleteProperty(URL, "revokeObjectURL");
});

/** jsdom draws no canvas: this one records what it was asked to draw. */
function stubCanvas(blob: Blob | null = new Blob(["png"], { type: "image/png" })) {
  const context = {
    fillStyle: "",
    font: "",
    textAlign: "",
    fillRect: vi.fn<() => void>(),
    scale: vi.fn<() => void>(),
    fill: vi.fn<() => void>(),
    fillText: vi.fn<(text: string, x: number, y: number) => void>(),
  };
  // oxlint-disable-next-line typescript/no-unsafe-type-assertion -- only what the drawing uses of a canvas context.
  const drawing = context as never;
  const getContext = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(drawing);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) => {
    done(blob);
  });
  vi.stubGlobal("Path2D", Object);
  return Object.assign(context, { canvases: getContext.mock.contexts });
}

async function openCode() {
  serveUnit({ qrs: [qrCode()] });
  renderAt(PAGE);
  const user = userEvent.setup();
  await user.click(await screen.findByRole("button", { name: /^María Torres/ }));
  return user;
}

describe("the drawing of a code", () => {
  it("leaves the blank margin a scanner needs and draws every dark module inside it", () => {
    const { size, path } = drawQr(TOKEN);
    expect(size).toBeGreaterThanOrEqual(21 + 8);
    const cells = [...path.matchAll(/M(\d+) (\d+)h1v1h-1z/g)].flatMap((match) => [
      Number(match[1]),
      Number(match[2]),
    ]);
    expect(Math.min(...cells)).toBe(4);
    expect(Math.max(...cells)).toBe(size - 5);
    expect(drawQr(`${TOKEN}x`).path).not.toBe(path);
  });
});

describe("Visitantes", () => {
  it("creates a one-day code for the day chosen and shows it at once", async () => {
    const qrs: ReturnType<typeof qrCode>[] = [];
    let sent: unknown;
    serveUnit({ qrs });
    server.use(
      http.post(`${UNIT_API}/visitor-qrs`, async ({ request }) => {
        sent = await request.json();
        qrs.push(qrCode({ valid_on: dayFromNow(2) }));
        return HttpResponse.json(qrs[0], { status: 201 });
      }),
    );
    renderAt(PAGE);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Crear código" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Escribe el nombre del visitante.");
    expect(sent).toBeUndefined();

    await user.type(screen.getByLabelText(/^Nombre del visitante/), "  María Torres ");
    const days = within(screen.getByRole("group", { name: "¿Qué día viene?" })).getAllByRole(
      "radio",
    );
    expect(days).toHaveLength(8); // today and up to 7 days ahead
    await user.click(days[2] ?? document.body);
    await user.click(screen.getByRole("button", { name: "Crear código" }));

    const ticket = within(await screen.findByRole("region", { name: "María Torres" }));
    expect(ticket.getByRole("img", { name: "Código QR de María Torres" })).toBeInTheDocument();
    expect(ticket.getByText("482\u00a0913", { normalizer: (text) => text })).toBeInTheDocument();
    expect(screen.queryByText(TOKEN)).not.toBeInTheDocument();
    expect(ticket.getByText(/^Una sola entrada/)).toBeInTheDocument();
    expect(sent).toEqual({ visitor_name: "María Torres", valid_on: dayFromNow(2) });
    expect(await screen.findByText("1 vigente")).toBeInTheDocument();
    await user.click(ticket.getByRole("button", { name: "Crear otro" }));
    expect(screen.getByLabelText(/^Nombre del visitante/)).toHaveValue("");
  });

  it("creates a pass that lasts what the community's rule says", async () => {
    let sent: unknown;
    serveUnit();
    server.use(
      http.post(`${UNIT_API}/passes`, async ({ request }) => {
        sent = await request.json();
        return HttpResponse.json(tempPass(), { status: 201 });
      }),
    );
    renderAt(PAGE);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "Pase temporal" }));
    expect(screen.getByText(/durante 2 días seguidos/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^Nombre del visitante/), "Juan Ramírez");
    await user.click(screen.getByRole("button", { name: "Crear pase" }));
    expect(await screen.findByRole("region", { name: "Juan Ramírez" })).toBeInTheDocument();
    expect(sent).toEqual({ visitor_name: "Juan Ramírez", first_day: dayFromNow(0) });
  });

  it.each([
    [409, /Llegaste al máximo/],
    [429, /Creaste muchos códigos/],
    [422, /Revisa el nombre y el día/],
    [403, /no permite hacer o ver esto/],
  ])("keeps the name typed and says why on a %i", async (status, message) => {
    serveUnit();
    refuse("post", "visitor-qrs", status);
    renderAt(PAGE);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText(/^Nombre del visitante/), "Ana");
    await user.click(screen.getByRole("button", { name: "Crear código" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByLabelText(/^Nombre del visitante/)).toHaveValue("Ana");
    expect(screen.queryByText("backend words")).not.toBeInTheDocument();
  });

  it("voids a code after asking, and it leaves the active ones", async () => {
    const qrs = [qrCode()];
    serveUnit({ qrs });
    let voided = "";
    server.use(
      http.post(`${UNIT_API}/visitor-qrs/:qr/void`, ({ params }) => {
        voided = String(params["qr"]);
        qrs[0] = qrCode({ status: "void" });
        return HttpResponse.json(qrs[0]);
      }),
    );
    renderAt(PAGE);
    const user = userEvent.setup();
    const row = await screen.findByRole("button", { name: /^María Torres/ });
    expect(row).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    await user.click(row);
    expect(screen.getByRole("img", { name: "Código QR de María Torres" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Anular" }));
    await user.click(screen.getByRole("button", { name: "No" }));
    await user.click(screen.getByRole("button", { name: "Anular" }));
    expect(screen.getByRole("group", { name: /¿Anular el código de María/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Sí, anular" }));
    expect(await screen.findByText("Anulaste la autorización de María Torres.")).toBeVisible();
    expect(await screen.findByText("0 vigentes")).toBeInTheDocument();
    expect(voided).toBe("q-1");
  });

  it("stops showing the ticket of a code just voided", async () => {
    const passes: ReturnType<typeof tempPass>[] = [];
    serveUnit({ passes });
    server.use(
      http.post(`${UNIT_API}/passes`, () => {
        passes.push(tempPass());
        return HttpResponse.json(passes[0], { status: 201 });
      }),
      http.post(`${UNIT_API}/passes/:pass/void`, () => {
        passes[0] = tempPass({ status: "void" });
        return HttpResponse.json(passes[0]);
      }),
    );
    renderAt(PAGE);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("radio", { name: "Pase temporal" }));
    await user.type(screen.getByLabelText(/^Nombre del visitante/), "Juan Ramírez");
    await user.click(screen.getByRole("button", { name: "Crear pase" }));
    await user.click(await screen.findByRole("button", { name: /^Juan Ramírez/ }));
    await user.click(screen.getByRole("button", { name: "Anular" }));
    await user.click(screen.getByRole("button", { name: "Sí, anular" }));
    await waitFor(() => {
      expect(screen.queryByRole("region", { name: "Juan Ramírez" })).not.toBeInTheDocument();
    });
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("says a void was refused", async () => {
    const user = await openCode();
    refuse("post", "visitor-qrs/:qr/void", 404);
    await user.click(screen.getByRole("button", { name: "Anular" }));
    await user.click(screen.getByRole("button", { name: "Sí, anular" }));
    expect(await screen.findByText(/Ya no encontramos esto en tu unidad/)).toBeInTheDocument();
  });

  it("shares the picture where the device can, and closing the sheet is not a failure", async () => {
    stubCanvas();
    const share = vi.fn<(data: ShareData) => Promise<void>>().mockResolvedValue();
    Object.assign(navigator, { canShare: () => true, share });
    const user = await openCode();
    await user.click(screen.getByRole("button", { name: "Compartir" }));
    await waitFor(() => {
      expect(share).toHaveBeenCalledOnce();
    });
    expect(share.mock.calls[0]?.[0].files?.[0]?.type).toBe("image/png");
    share.mockRejectedValueOnce(new DOMException("closed", "AbortError"));
    await user.click(screen.getByRole("button", { name: "Compartir" }));
    expect(screen.queryByText(/No pudimos preparar la imagen/)).not.toBeInTheDocument();
    share.mockRejectedValueOnce(new Error("broken"));
    await user.click(screen.getByRole("button", { name: "Compartir" }));
    expect(await screen.findByText(/No pudimos preparar la imagen/)).toBeInTheDocument();
  });

  it("saves the picture, black on white, where it cannot be shared", async () => {
    const context = stubCanvas();
    const create = vi.fn<() => string>(() => "blob:x");
    const revoke = vi.fn<(url: string) => void>();
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    const user = await openCode();
    expect(screen.queryByRole("button", { name: "Compartir" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Guardar imagen" }));
    await waitFor(() => {
      expect(click).toHaveBeenCalledOnce();
    });
    expect(create).toHaveBeenCalledOnce();
    expect(revoke).toHaveBeenCalledWith("blob:x");
    expect(context.fillStyle).toBe("#000");
    // The digits go under the QR, in the room the picture leaves for them.
    const { size } = drawQr(TOKEN);
    const [digits, x, y] = context.fillText.mock.calls[0] ?? [];
    expect([digits, x]).toEqual(["482\u00a0913", size / 2]);
    expect(y).toBeGreaterThan(size);
    expect(y).toBeLessThan(size + 8);
    expect([context.font, context.textAlign]).toEqual(["700 6px sans-serif", "center"]);
    const [canvas] = context.canvases;
    expect(canvas).toHaveProperty("width", size * 16);
    expect(canvas).toHaveProperty("height", (size + 8) * 16);
  });

  it("points to the written code when the browser cannot make the picture", async () => {
    stubCanvas(null);
    const user = await openCode();
    await user.click(screen.getByRole("button", { name: "Guardar imagen" }));
    expect(await screen.findByText(/No pudimos preparar la imagen/)).toBeInTheDocument();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    await user.click(screen.getByRole("button", { name: "Guardar imagen" }));
    expect(await screen.findByText(/No pudimos preparar la imagen/)).toBeInTheDocument();
    expect(screen.getByText("482 913")).toBeInTheDocument();
  });
});
