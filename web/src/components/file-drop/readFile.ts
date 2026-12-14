/** How much of the file is read at a time. A small file is one step; a large one reports as it goes. */
export const CHUNK_BYTES = 64 * 1024;

export interface FileReading {
  /** Resolves `true` when every byte was read, `false` when it was cancelled; rejects if the browser cannot read it. */
  readonly done: Promise<boolean>;
  readonly cancel: () => void;
}

/**
 * Reads a file in the browser, part by part, and reports the bytes read so far: a real progress
 * (design roadmap 2.4), never a made-up animation. The bytes are read and dropped; the caller
 * keeps the `File` itself, which the upload sends unchanged later.
 */
export function readInBrowser(file: File, onProgress: (loaded: number) => void): FileReading {
  let cancelled = false;
  let current: FileReader | null = null;

  const readSlice = (start: number): Promise<void> =>
    new Promise((resolve, reject) => {
      const reader = new FileReader();
      current = reader;
      reader.addEventListener("load", () => {
        resolve();
      });
      // A cancelled read ends here; `next` sees the flag and stops.
      reader.addEventListener("abort", () => {
        resolve();
      });
      reader.addEventListener("error", () => {
        reject(reader.error ?? new Error("The file could not be read"));
      });
      reader.readAsArrayBuffer(file.slice(start, start + CHUNK_BYTES));
    });

  // Each part waits for the one before: a read is a sequence, not a batch.
  const next = async (start: number): Promise<boolean> => {
    if (start >= file.size) {
      return !cancelled;
    }
    await readSlice(start);
    if (cancelled) {
      return false;
    }
    const loaded = Math.min(start + CHUNK_BYTES, file.size);
    onProgress(loaded);
    return next(loaded);
  };

  onProgress(0);
  return {
    done: next(0),
    cancel: () => {
      cancelled = true;
      current?.abort();
    },
  };
}
