import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CSV_FILE, FileDrop, type FileDropProps } from "./FileDrop";
import { CHUNK_BYTES } from "./readFile";

const csv = (name = "unidades.csv", body = "tower,number\n") =>
  new File([body], name, { type: "text/csv" });

function setup(props: Partial<FileDropProps> = {}) {
  const onFiles = vi.fn<(files: readonly File[]) => void>();
  const onPick = vi.fn<() => void>();
  const view = render(
    <FileDrop label="Archivo CSV" kind={CSV_FILE} onFiles={onFiles} onPick={onPick} {...props} />,
  );
  return { onFiles, onPick, ...view };
}

const zone = () =>
  screen.getByRole("button", { name: /Arrastra el archivo|Suéltalo|no es un|Suelta un solo/ });
const dragging = (types: { kind: string; type: string }[]) => ({
  dataTransfer: { items: types, files: [], types: ["Files"] },
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("FileDrop", () => {
  it("rests as a button that says what it takes, and opens the picker from the keyboard", async () => {
    setup();
    expect(zone()).toHaveAccessibleDescription("Solo archivos .csv");
    const click = vi.spyOn(screen.getByLabelText("Archivo CSV"), "click");
    zone().focus();
    await userEvent.setup().keyboard("{Enter}");
    expect(click).toHaveBeenCalledOnce();
  });

  it("reads a picked file, shows it ready and hands it to the screen", async () => {
    const { onFiles, onPick } = setup();
    const file = csv();
    await userEvent.setup().upload(screen.getByLabelText("Archivo CSV"), file);
    expect(onPick).toHaveBeenCalledOnce();
    expect(await screen.findByText(/Listo para enviar/)).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "Lectura de unidades.csv" })).toHaveValue(100);
    expect(screen.getByText("100 %")).toBeInTheDocument();
    expect(onFiles).toHaveBeenLastCalledWith([file]);
    // One file at a time: the zone gives way to the file.
    expect(screen.queryByRole("button", { name: /Arrastra el archivo/ })).not.toBeInTheDocument();
  });

  it("can be cancelled midway through a read", async () => {
    // The reader never answers, so the read is certainly still going when "Cancelar" is pressed.
    vi.spyOn(FileReader.prototype, "readAsArrayBuffer").mockImplementation(() => undefined);
    const { onFiles } = setup();
    const big = new File([new Uint8Array(CHUNK_BYTES * 3 + 10)], "grande.csv", {
      type: "text/csv",
    });
    const user = userEvent.setup();
    await user.upload(screen.getByLabelText("Archivo CSV"), big);
    const bar = screen.getByRole("progressbar");
    expect(screen.getByText(/Leyendo en el navegador/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancelar la lectura de grande.csv" }));
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
    expect(bar).not.toBeInTheDocument();
    expect(onFiles).not.toHaveBeenCalledWith(expect.arrayContaining([big]));
    expect(screen.getByRole("button", { name: /Arrastra el archivo/ })).toBeInTheDocument();
  });

  it("completes a multi-part read", async () => {
    const { onFiles } = setup();
    const big = new File([new Uint8Array(CHUNK_BYTES * 2 + 5)], "grande.csv", { type: "text/csv" });
    await userEvent.setup().upload(screen.getByLabelText("Archivo CSV"), big);
    await waitFor(() => {
      expect(onFiles).toHaveBeenLastCalledWith([big]);
    });
  });

  it("refuses a file of another type with the reason, and cannot retry it", async () => {
    const { onFiles } = setup();
    const odd = new File(["x"], "foto.png", { type: "image/png" });
    // The hidden input would filter it by `accept`; a drop does not.
    fireEvent.drop(zone(), { dataTransfer: { files: [odd], items: [], types: ["Files"] } });
    expect(await screen.findByText(/No es un archivo \.csv\./)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Reintentar/ })).not.toBeInTheDocument();
    expect(onFiles).not.toHaveBeenCalled();
    await userEvent.setup().click(screen.getByRole("button", { name: "Quitar foto.png" }));
    expect(zone()).toBeInTheDocument();
  });

  it("refuses a file over the limit and says both sizes", () => {
    setup({ maxBytes: 1024 });
    fireEvent.drop(zone(), {
      dataTransfer: { files: [csv("pesado.csv", "x".repeat(3000))], items: [], types: ["Files"] },
    });
    expect(screen.getByText(/Pesa 3 KB; el máximo es 1 KB\./)).toBeInTheDocument();
  });

  it("says before the drop whether the file is valid", () => {
    setup();
    fireEvent.dragOver(zone(), dragging([{ kind: "file", type: "text/csv" }]));
    expect(screen.getByText("Suéltalo aquí")).toBeInTheDocument();
    expect(zone()).toHaveClass("ok");
    fireEvent.dragLeave(zone(), { dataTransfer: { types: ["Files"] } });
    expect(screen.getByText("Arrastra el archivo aquí o elígelo")).toBeInTheDocument();

    fireEvent.dragOver(zone(), dragging([{ kind: "file", type: "image/png" }]));
    expect(screen.getByText("Este archivo no es un .csv")).toBeInTheDocument();
    expect(zone()).toHaveClass("no");

    fireEvent.dragOver(
      zone(),
      dragging([
        { kind: "file", type: "text/csv" },
        { kind: "file", type: "text/csv" },
      ]),
    );
    expect(screen.getByText("Suelta un solo archivo")).toBeInTheDocument();
  });

  it("lets a type the browser does not report through, and drops a valid file", async () => {
    const { onFiles } = setup();
    fireEvent.dragOver(zone(), dragging([{ kind: "file", type: "" }]));
    expect(zone()).toHaveClass("ok");
    const file = csv("sin-tipo.csv");
    fireEvent.drop(zone(), { dataTransfer: { files: [file], items: [], types: ["Files"] } });
    await waitFor(() => {
      expect(onFiles).toHaveBeenLastCalledWith([file]);
    });
  });

  it("does not take two files at once in single mode", () => {
    const { onPick } = setup();
    fireEvent.dragOver(
      zone(),
      dragging([
        { kind: "file", type: "text/csv" },
        { kind: "file", type: "text/csv" },
      ]),
    );
    fireEvent.drop(zone(), {
      dataTransfer: { files: [csv("a.csv"), csv("b.csv")], items: [], types: ["Files"] },
    });
    expect(onPick).not.toHaveBeenCalled();
  });

  it("highlights the zone while a file is over the page, and stops when it leaves", () => {
    setup();
    act(() => {
      fireEvent.dragEnter(document, { dataTransfer: { types: ["Files"] } });
    });
    expect(zone()).toHaveClass("armed");
    act(() => {
      fireEvent.dragLeave(document, { dataTransfer: { types: ["Files"] } });
    });
    expect(zone()).not.toHaveClass("armed");
    act(() => {
      fireEvent.dragEnter(document, { dataTransfer: { types: ["Files"] } });
      fireEvent.drop(document, { dataTransfer: { types: ["Files"] } });
    });
    expect(zone()).not.toHaveClass("armed");
    act(() => {
      fireEvent.dragEnter(document, { dataTransfer: { types: ["Text"] } });
    });
    expect(zone()).not.toHaveClass("armed");
  });

  it("says why a read failed and tries it again without choosing the file again", async () => {
    // The first read fails; the spy then calls through to the real reader.
    vi.spyOn(FileReader.prototype, "readAsArrayBuffer").mockImplementationOnce(function (
      this: FileReader,
    ) {
      queueMicrotask(() => {
        this.dispatchEvent(new Event("error"));
      });
    });
    const { onFiles } = setup();
    const file = csv();
    const user = userEvent.setup();
    await user.upload(screen.getByLabelText("Archivo CSV"), file);
    expect(await screen.findByText(/No pudimos leerlo/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Reintentar la lectura de unidades.csv" }));
    expect(await screen.findByText(/Listo para enviar/)).toBeInTheDocument();
    expect(onFiles).toHaveBeenLastCalledWith([file]);
  });

  it("keeps one row per file in multiple mode, each with its own state", async () => {
    const { onFiles } = setup({ multiple: true });
    const user = userEvent.setup();
    const input = screen.getByLabelText("Archivo CSV");
    await user.upload(input, [csv("a.csv"), csv("b.csv")]);
    await waitFor(() => {
      expect(screen.getAllByText(/Listo para enviar/)).toHaveLength(2);
    });
    expect(onFiles).toHaveBeenLastCalledWith([expect.any(File), expect.any(File)]);
    expect(screen.getAllByRole("progressbar")).toHaveLength(2);
    // The zone stays for more.
    expect(zone()).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Quitar a.csv" }));
    expect(screen.getAllByRole("progressbar")).toHaveLength(1);
  });

  it("empties itself when the key changes, and is inert while disabled", async () => {
    const { rerender, onFiles } = setup();
    await userEvent.setup().upload(screen.getByLabelText("Archivo CSV"), csv());
    await screen.findByText(/Listo para enviar/);
    rerender(
      <FileDrop label="Archivo CSV" kind={CSV_FILE} onFiles={onFiles} resetKey={1} disabled />,
    );
    expect(screen.queryByText(/Listo para enviar/)).not.toBeInTheDocument();
    expect(zone()).toBeDisabled();
    expect(onFiles).toHaveBeenLastCalledWith([]);
    fireEvent.drop(zone(), { dataTransfer: { files: [csv()], items: [], types: ["Files"] } });
    expect(screen.queryByRole("progressbar")).not.toBeInTheDocument();
  });

  it("stops reading when it leaves the screen", async () => {
    const { unmount } = setup();
    const big = new File([new Uint8Array(CHUNK_BYTES * 4)], "grande.csv", { type: "text/csv" });
    await userEvent.setup().upload(screen.getByLabelText("Archivo CSV"), big);
    expect(() => {
      unmount();
    }).not.toThrow();
  });
});
