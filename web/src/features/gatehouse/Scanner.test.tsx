import { act, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  STREAM,
  alert,
  button,
  heading,
  open,
  scan,
  stop,
  torch,
  workingCamera,
} from "../../../tests/door";
import { CameraError, openCamera } from "./camera";
import { loadReader } from "./qrReader";

vi.mock(import("./camera"), { spy: true });
vi.mock(import("./qrReader"), { spy: true });

beforeEach(workingCamera);

describe("the camera", () => {
  it("keeps looking until there is a code, and is let go when leaving", async () => {
    const reader = vi.fn<() => string | null>().mockReturnValue(null);
    vi.mocked(loadReader).mockResolvedValue(reader);
    const { user } = open();
    await scan(user);
    expect(await screen.findByText("Pon el código dentro del marco.")).toBeInTheDocument();
    await waitFor(() => expect(reader.mock.calls.length).toBeGreaterThan(2));
    expect(stop).not.toHaveBeenCalled();
    await user.click(await button("Volver a la puerta"));
    await heading("Puerta");
    expect(stop).toHaveBeenCalledOnce();
  });

  it("is let go when it opens after the person left", async () => {
    const { promise: held, resolve: release } = Promise.withResolvers<undefined>();
    vi.mocked(openCamera).mockImplementation(async () => {
      await held;
      return { stream: STREAM, torch: null, stop };
    });
    const { user } = open();
    await scan(user);
    expect(await screen.findByText("Abriendo la cámara…")).toBeInTheDocument();
    await user.click(await button("Volver a la puerta"));
    await act(async () => {
      release(undefined);
      await held;
    });
    expect(stop).toHaveBeenCalledOnce();
  });

  it("turns the light on and off where there is one, and survives a refusal", async () => {
    vi.mocked(openCamera).mockResolvedValue({ stream: STREAM, torch, stop });
    vi.mocked(loadReader).mockResolvedValue(() => null);
    const { user } = open();
    await scan(user);
    const light = await button("Linterna");
    await user.click(light);
    expect(torch).toHaveBeenLastCalledWith(true);
    await waitFor(() => expect(light).toHaveAttribute("aria-pressed", "true"));
    torch.mockRejectedValue(new Error("no"));
    await user.click(light);
    expect(torch).toHaveBeenLastCalledWith(false);
    expect(light).toHaveAttribute("aria-pressed", "true");
  });

  it("offers to type the code when it cannot be read", async () => {
    vi.mocked(loadReader).mockResolvedValue(() => null);
    const { user } = open();
    await scan(user);
    expect(screen.queryByRole("button", { name: "Linterna" })).not.toBeInTheDocument();
    await user.click(await button("Escribir el código"));
    await heading("Escribir el código");
    expect(stop).toHaveBeenCalledOnce();
  });

  it.each([
    ["denied", "No hay permiso para usar la cámara."],
    ["missing", "No encontramos una cámara en este dispositivo."],
    ["busy", "No pudimos abrir la cámara."],
    ["unsupported", "Este navegador no deja usar la cámara."],
  ] as const)("explains what is wrong (%s) and tries again", async (problem, message) => {
    vi.mocked(openCamera).mockRejectedValueOnce(new CameraError(problem));
    const { user } = open();
    await scan(user);
    expect(await alert()).toHaveTextContent(message);
    expect(await button("Escribir el código")).toBeInTheDocument();
    await user.click(await button("Intentar de nuevo"));
    await heading("Código leído");
  });

  it("lets the camera go when the reader does not load, and an exit can be typed too", async () => {
    vi.mocked(loadReader).mockRejectedValue(new Error("offline"));
    const { user } = open();
    await scan(user, "Salida");
    expect(await alert()).toHaveTextContent("No pudimos cargar el lector.");
    expect(stop).toHaveBeenCalledOnce();
    expect(screen.getByText(/escribe los 6 números/)).toBeInTheDocument();
    await user.click(await button("Escribir el código"));
    expect(await button("Registrar salida")).toBeInTheDocument();
  });
});
